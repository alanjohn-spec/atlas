# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""World model endpoints: search, entities, radius and containment, map layers and tiles,
commodities, metrics and unit conversion. Read-only; every data response is enveloped."""

from __future__ import annotations

import hashlib
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from atlas_api.deps import DB, requires
from atlas_core import country_measures
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.ontology import service
from atlas_core.ontology.service import EntityDetail, EntityHit, MapLayer, NearbyHit
from atlas_core.ontology.units import registry
from atlas_core.provenance import Envelope
from atlas_core.routes import service as routes
from atlas_core.routes.sea import VesselClass

router = APIRouter(tags=["world"])
DataRead = Annotated[Principal, Depends(requires(Permission.DATA_READ))]
Types = Annotated[list[str] | None, Query(alias="type", description="Filter by entity type")]
MVT = "application/vnd.mapbox-vector-tile"


class CommodityOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    key: str
    name: str
    commodity_class: str
    canonical_unit: str
    parent_key: str | None


class MetricOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    description: str
    domain: str
    kind: str
    unit: str
    frequency: str
    aggregation: str
    methodology: str
    importance: int
    commodity_key: str | None


class ConversionOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: float
    from_unit: str
    to_unit: str
    factor: float
    approximate: bool
    citations: list[str]


@router.get("/search")
async def search(
    db: DB,
    _: DataRead,
    q: Annotated[str, Query(min_length=1, max_length=100)],
    types: Types = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 12,
) -> Envelope[list[EntityHit]]:
    return await service.search(db, q, types=types, limit=limit)


@router.get("/entities/{entity_id}")
async def get_entity(db: DB, _: DataRead, entity_id: UUID) -> Envelope[EntityDetail]:
    return await service.get_entity(db, entity_id)


@router.get("/entities/{entity_id}/ownership")
async def entity_ownership(db: DB, _: DataRead, entity_id: UUID) -> Envelope[service.Ownership]:
    """Who owns this asset, and what this owner owns (GEM ownership tracker, effective shares)."""
    return await service.ownership(db, entity_id)


@router.get("/entities/{entity_id}/nearby")
async def nearby(
    db: DB,
    _: DataRead,
    entity_id: UUID,
    radius_km: Annotated[float, Query(gt=0, le=service.MAX_RADIUS_KM)] = 100,
    types: Types = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Envelope[list[NearbyHit]]:
    return await service.nearby(db, entity_id, radius_km=radius_km, types=types, limit=limit)


@router.get("/entities/{entity_id}/within")
async def within(
    db: DB,
    _: DataRead,
    entity_id: UUID,
    types: Types = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> Envelope[list[EntityHit]]:
    return await service.within(db, entity_id, types=types, limit=limit)


@router.get("/map/countries")
async def map_countries(
    db: DB,
    _: DataRead,
    measure: country_measures.Measure = "data_series",
    years: Annotated[int, Query(description="Span for changes: 1, 3, 5, 10, 20 or 40")] = 10,
    year: Annotated[
        int | None, Query(ge=1960, le=2100, description="End year; each country's latest if unset")
    ] = None,
) -> Envelope[country_measures.CountryMeasure]:
    """A country data layer: one value per country for a measure, year and span."""
    return await country_measures.country_measure(db, measure, years=years, year=year)


@router.get("/routes/sea")
async def sea_route(
    db: DB,
    _: DataRead,
    origin: Annotated[UUID, Query(alias="from", description="Port or other place entity id")],
    destination: Annotated[UUID, Query(alias="to", description="Port or other place entity id")],
    closed: Annotated[
        list[UUID] | None, Query(description="Chokepoint entity ids to close", max_length=6)
    ] = None,
    vessel: VesselClass = "vlcc",
) -> Envelope[routes.SeaRouteOut]:
    """The sea route between two places, the chokepoints it passes, and, with chokepoints
    closed, the detour (added distance and days) or that no sea route avoids them."""
    return await routes.sea_route(db, origin, destination, closed=closed or [], vessel=vessel)


@router.get("/routes/chokepoints")
async def route_chokepoints(db: DB, _: DataRead) -> Envelope[list[routes.ClosableChokepoint]]:
    """The chokepoints /routes/sea can close (empty for anyone who cannot see them)."""
    return await routes.closable_chokepoints(db)


@router.get("/map/layers")
async def map_layers(db: DB, _: DataRead) -> Envelope[list[MapLayer]]:
    return await service.map_layers(db)


@router.get(
    "/map/tiles/{layer}/{z}/{x}/{y}.mvt",
    response_class=Response,
    responses={200: {"content": {MVT: {}}}},
)
async def map_tile(
    request: Request, db: DB, _: DataRead, layer: str, z: int, x: int, y: int
) -> Response:
    version = await service.data_version(db)
    etag = '"' + hashlib.sha256(f"{version}:{layer}:{z}:{x}:{y}".encode()).hexdigest()[:20] + '"'
    headers = {"ETag": etag, "Cache-Control": "private, max-age=300"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    body = await service.tile(db, layer, z, x, y)
    return Response(content=body, media_type=MVT, headers=headers)


@router.get("/commodities")
async def commodities(db: DB, _: DataRead) -> list[CommodityOut]:
    rows = (
        await db.execute(
            text(
                """
                SELECT e.id, e.metadata->>'key' AS key, e.name, c.class, c.canonical_unit,
                       p.metadata->>'key' AS parent_key
                  FROM commodity_taxonomy c JOIN entities e ON e.id = c.entity_id
                  LEFT JOIN entities p ON p.id = c.parent_commodity_id
                 ORDER BY c.class, p.name NULLS FIRST, e.name
                """
            )
        )
    ).all()
    return [
        CommodityOut(
            id=r.id,
            key=r.key,
            name=r.name,
            commodity_class=r._mapping["class"],
            canonical_unit=r.canonical_unit,
            parent_key=r.parent_key,
        )
        for r in rows
    ]


@router.get("/metrics")
async def metrics(db: DB, _: DataRead) -> list[MetricOut]:
    rows = (
        await db.execute(
            text(
                """
                SELECT m.*, c.metadata->>'key' AS commodity_key FROM metrics m
                  LEFT JOIN entities c ON c.id = m.commodity_id
                 ORDER BY m.importance DESC, m.name
                """
            )
        )
    ).all()
    return [
        MetricOut(
            id=r.id,
            name=r.name,
            description=r.description,
            domain=r.domain,
            kind=r.kind,
            unit=r.unit_id,
            frequency=r.frequency,
            aggregation=r.aggregation,
            methodology=r.methodology,
            importance=r.importance,
            commodity_key=r.commodity_key,
        )
        for r in rows
    ]


@router.get("/units/convert")
async def convert(
    _: DataRead,
    value: float,
    from_unit: Annotated[str, Query(alias="from")],
    to_unit: Annotated[str, Query(alias="to")],
    commodity: str | None = None,
) -> ConversionOut:
    result = registry().convert(value, from_unit, to_unit, commodity=commodity)
    return ConversionOut(
        value=result.value,
        from_unit=result.from_unit,
        to_unit=result.to_unit,
        factor=result.factor,
        approximate=result.approximate,
        citations=list(result.citations),
    )
