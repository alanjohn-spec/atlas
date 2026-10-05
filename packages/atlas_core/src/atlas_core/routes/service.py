# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Sea route between two places on the map, with or without chokepoints closed.

Endpoints are entities with a point location (ports, refineries, terminals) and closures are
chokepoint entities, all read through `sources_visible`, so whoever cannot see the IMF PortWatch
ports and chokepoints cannot route between them either."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.errors import InvalidInputError, NotFoundError
from atlas_core.provenance import DataMeta, Envelope, SourceRef
from atlas_core.routes.sea import VESSELS, SeaRoute, VesselClass, closable, closure_effect

NOTE = (
    "Shortest sea route on a global shipping network (searoute, after Eurostat's SeaRoute). "
    "Days are at sea only, at the vessel's assumed service speed; loading, unloading and "
    "waiting add more. A VLCC cannot use the Panama Canal or, laden, the Suez Canal."
)


class Place(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    type: str


class Leg(BaseModel):
    model_config = ConfigDict(frozen=True)
    distance_nm: float
    days: float
    passages: list[Place]
    path: list[list[float]]  # [lon, lat] points


class SeaRouteOut(BaseModel):
    model_config = ConfigDict(frozen=True)
    origin: Place
    destination: Place
    vessel: VesselClass
    vessel_name: str
    knots: float
    closed: list[Place]
    normal: Leg | None
    rerouted: Leg | None  # None with closures: no sea route avoids them
    affected: bool  # the normal route passes a closed chokepoint
    added_nm: float | None
    added_days: float | None
    note: str


_VISIBLE = text(
    """
    SELECT e.id, e.name, e.type_id, e.natural_key, ST_X(e.label_point) AS lon,
           ST_Y(e.label_point) AS lat
      FROM entities e JOIN sources_visible s ON s.id = e.source_id
     WHERE e.id = ANY(CAST(:ids AS uuid[]))
    """
)


async def sea_route(
    db: AsyncSession,
    origin: UUID,
    destination: UUID,
    *,
    closed: list[UUID],
    vessel: VesselClass = "vlcc",
) -> Envelope[SeaRouteOut]:
    if origin == destination:
        raise InvalidInputError("Pick two different places.")
    ids = [origin, destination, *closed]
    rows = {r.id: r for r in (await db.execute(_VISIBLE, {"ids": [str(i) for i in ids]})).all()}
    for i in (origin, destination):
        if i not in rows or rows[i].lon is None:
            raise NotFoundError("There is no place with a location for that id.")
    for i in closed:
        if i not in rows or rows[i].type_id != "chokepoint":
            raise InvalidInputError("Only chokepoints can be closed.")
        if rows[i].natural_key not in closable():
            raise InvalidInputError(f"The router cannot close {rows[i].name}.")
    by_key = {
        r.natural_key: r
        for r in (
            await db.execute(
                text(
                    "SELECT e.id, e.name, e.type_id, e.natural_key FROM entities e "
                    "JOIN sources_visible s ON s.id = e.source_id WHERE e.type_id = 'chokepoint'"
                )
            )
        ).all()
    }

    def place(r: object) -> Place:
        return Place(id=r.id, name=r.name, type=r.type_id)  # type: ignore[attr-defined]

    def leg(route: SeaRoute | None) -> Leg | None:
        if route is None:
            return None
        return Leg(
            distance_nm=route.distance_nm,
            days=route.days,
            passages=[place(by_key[k]) for k in route.passages if k in by_key],
            path=[[x, y] for x, y in route.path],
        )

    o, d = rows[origin], rows[destination]
    effect = closure_effect(
        (o.lon, o.lat), (d.lon, d.lat), [rows[i].natural_key for i in closed], vessel=vessel
    )
    out = SeaRouteOut(
        origin=place(o),
        destination=place(d),
        vessel=vessel,
        vessel_name=VESSELS[vessel].name,
        knots=VESSELS[vessel].knots,
        closed=[place(rows[i]) for i in closed],
        normal=leg(effect.normal),
        rerouted=leg(effect.rerouted),
        affected=effect.affected,
        added_nm=effect.added_nm,
        added_days=effect.added_days,
        note=NOTE,
    )
    refs = await _refs(db, await _source_ids(db, ids))
    return Envelope(data=out, meta=DataMeta.of(refs, None))


async def _refs(db: AsyncSession, source_ids: list[str]) -> list[SourceRef]:
    rows = await db.execute(
        text(
            "SELECT s.id, s.name, s.publisher, coalesce(l.attribution, s.name) AS attribution, "
            "l.url, l.tier, s.is_demo FROM sources_visible s "
            "LEFT JOIN licence_records l ON l.id = s.licence_id WHERE s.id = ANY(:ids)"
        ),
        {"ids": source_ids},
    )
    return [
        SourceRef(
            id=r.id,
            name=r.name,
            publisher=r.publisher,
            attribution=r.attribution,
            licence_url=r.url,
            tier=r.tier,
            is_demo=r.is_demo,
        )
        for r in rows
    ]


async def _source_ids(db: AsyncSession, ids: list[UUID]) -> list[str]:
    rows = await db.execute(
        text("SELECT DISTINCT source_id FROM entities WHERE id = ANY(CAST(:ids AS uuid[]))"),
        {"ids": [str(i) for i in ids]},
    )
    return [r.source_id for r in rows]


class ClosableChokepoint(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    kind: str
    lon: float
    lat: float


async def closable_chokepoints(db: AsyncSession) -> Envelope[list[ClosableChokepoint]]:
    """The visible chokepoints the router can close, west to east."""
    rows = (
        await db.execute(
            text(
                "SELECT e.id, e.name, e.natural_key, e.metadata->>'kind' AS kind, "
                "ST_X(e.label_point) AS lon, ST_Y(e.label_point) AS lat FROM entities e "
                "JOIN sources_visible s ON s.id = e.source_id WHERE e.type_id = 'chokepoint'"
            )
        )
    ).all()
    keys = set(closable())
    found = sorted(
        (
            ClosableChokepoint(id=r.id, name=r.name, kind=r.kind or "strait", lon=r.lon, lat=r.lat)
            for r in rows
            if r.natural_key in keys
        ),
        key=lambda c: c.lon,
    )
    refs = await _refs(db, await _source_ids(db, [c.id for c in found]))
    return Envelope(data=found, meta=DataMeta.of(refs, None))
