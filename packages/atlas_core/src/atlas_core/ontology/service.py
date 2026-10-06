# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Read side of the world model: search, entity detail, radius and containment queries,
map layers and vector tiles. Only rows from visible sources are ever returned
(licence-complete, or demo with its badge)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.errors import InvalidInputError, NotFoundError
from atlas_core.provenance import (
    SOURCE_COLUMNS,
    SOURCE_JOIN,
    DataMeta,
    Envelope,
    SourceRef,
    source_ref,
)

MAX_RADIUS_KM = 1000
T = TypeVar("T")


class _Out(BaseModel):
    model_config = ConfigDict(frozen=True)


class EntityRef(_Out):
    id: UUID
    name: str
    type: str


class EntityHit(_Out):
    id: UUID
    name: str
    type: str
    type_name: str
    context: str | None  # e.g. "Gujarat, India"
    matched_alias: str | None
    is_demo: bool


class NearbyHit(EntityHit):
    distance_km: float


class ChildSummary(_Out):
    type: str
    type_plural: str
    count: int


class CommodityInfo(_Out):
    commodity_class: str
    canonical_unit: str
    parent: EntityRef | None
    variants: list[EntityRef]


class EntityDetail(_Out):
    id: UUID
    name: str
    type: str
    type_name: str
    geometry_kind: Literal["point", "line", "polygon", "none"]
    aliases: list[str]
    external_ids: dict[str, str]
    ancestors: list[EntityRef]  # nearest first
    location: list[float] | None = Field(min_length=2, max_length=2)  # [lon, lat] label point
    bbox: list[float] | None = Field(min_length=4, max_length=4)  # [west, south, east, north]
    metadata: dict[str, Any]
    children: list[ChildSummary]
    commodity: CommodityInfo | None
    is_demo: bool


class MapLayer(_Out):
    id: str
    name: str
    geometry_kind: str
    count: int
    is_demo: bool  # the layer includes DEMO places
    demo_count: int  # how many of `count` are DEMO


def _hit(row: Any) -> EntityHit:
    return EntityHit(
        id=row.id,
        name=row.name,
        type=row.type_id,
        type_name=row.type_name,
        context=row.context,
        matched_alias=row.matched_alias,
        is_demo=row.source_is_demo,
    )


_CONTEXT = """
    (SELECT string_agg(a.name, ', ' ORDER BY h.depth)
       FROM entity_hierarchy h JOIN entities a ON a.id = h.ancestor_id
      WHERE h.descendant_id = e.id AND h.depth > 0 AND a.type_id IN ('state', 'country'))
"""


async def search(
    db: AsyncSession, q: str, *, types: list[str] | None, limit: int
) -> Envelope[list[EntityHit]]:
    term = q.strip()
    if len(term) < 2:
        raise InvalidInputError("Type at least two characters to search.")
    rows = (
        await db.execute(
            text(
                f"""
                WITH matches AS (
                  SELECT e.id, NULL::text AS alias,
                         similarity(e.name, :q)
                           + CASE WHEN e.name ILIKE :prefix THEN 1 ELSE 0 END AS score
                    FROM entities e WHERE e.name % :q OR e.name ILIKE :contains
                  UNION ALL
                  SELECT a.entity_id, a.alias::text,
                         similarity(a.alias::text, :q)
                           + CASE WHEN a.alias ILIKE :prefix THEN 0.9 ELSE 0 END
                    FROM entity_aliases a WHERE a.alias::text % :q OR a.alias ILIKE :contains
                ), best AS (
                  SELECT DISTINCT ON (id) id, alias, score FROM matches ORDER BY id, score DESC
                )
                SELECT e.id, e.name, e.type_id, t.name AS type_name, b.alias AS matched_alias,
                       {_CONTEXT} AS context, e.updated_at, {SOURCE_COLUMNS}
                  FROM best b JOIN entities e ON e.id = b.id
                  JOIN entity_types t ON t.id = e.type_id
                  {SOURCE_JOIN}
                 WHERE (CAST(:types AS text[]) IS NULL OR e.type_id = ANY(CAST(:types AS text[])))
                 ORDER BY b.score DESC, t.sort_order, e.name
                 LIMIT :limit
                """  # noqa: S608 - only module constants interpolated; values are bound
            ),
            {
                "q": term,
                "prefix": f"{term}%",
                "contains": f"%{term}%",
                "types": types,
                "limit": limit,
            },
        )
    ).all()
    return _envelope([_hit(r) for r in rows], rows)


def _envelope(data: T, rows: Any) -> Envelope[T]:
    sources: list[SourceRef] = [source_ref(r._mapping) for r in rows]
    as_of: datetime | None = max((r.updated_at for r in rows), default=None)
    return Envelope(data=data, meta=DataMeta.of(sources, as_of))


async def get_entity(db: AsyncSession, entity_id: UUID) -> Envelope[EntityDetail]:
    row = (
        await db.execute(
            text(
                f"""
                SELECT e.id, e.name, e.type_id, t.name AS type_name, t.geometry_kind, e.metadata,
                       e.updated_at, ST_X(e.label_point) AS lon, ST_Y(e.label_point) AS lat,
                       ST_XMin(e.geom) AS xmin, ST_YMin(e.geom) AS ymin,
                       ST_XMax(e.geom) AS xmax, ST_YMax(e.geom) AS ymax, {SOURCE_COLUMNS}
                  FROM entities e JOIN entity_types t ON t.id = e.type_id {SOURCE_JOIN}
                 WHERE e.id = :id
                """  # noqa: S608 - only module constants interpolated; values are bound
            ),
            {"id": entity_id},
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError("We could not find that place or item.")
    aliases = (
        await db.scalars(
            text("SELECT alias::text FROM entity_aliases WHERE entity_id = :id ORDER BY alias"),
            {"id": entity_id},
        )
    ).all()
    external = (
        await db.execute(
            text(
                "SELECT scheme, value FROM entity_external_ids "
                "WHERE entity_id = :id ORDER BY scheme"
            ),
            {"id": entity_id},
        )
    ).all()
    ancestors = (
        await db.execute(
            text(
                """
                SELECT a.id, a.name, a.type_id FROM entity_hierarchy h
                  JOIN entities a ON a.id = h.ancestor_id
                  JOIN sources_visible s ON s.id = a.source_id
                 WHERE h.descendant_id = :id AND h.depth > 0 ORDER BY h.depth
                """
            ),
            {"id": entity_id},
        )
    ).all()
    children = (
        await db.execute(
            text(
                """
                SELECT t.id, t.plural, count(*) AS n FROM entity_hierarchy h
                  JOIN entities c ON c.id = h.descendant_id
                  JOIN entity_types t ON t.id = c.type_id
                  JOIN sources_visible s ON s.id = c.source_id
                 WHERE h.ancestor_id = :id AND h.depth > 0
                 GROUP BY t.id, t.plural, t.sort_order ORDER BY t.sort_order
                """
            ),
            {"id": entity_id},
        )
    ).all()
    has_geom = row.xmin is not None
    detail = EntityDetail(
        id=row.id,
        name=row.name,
        type=row.type_id,
        type_name=row.type_name,
        geometry_kind=row.geometry_kind,
        aliases=list(aliases),
        external_ids=dict(external),
        ancestors=[EntityRef(id=a.id, name=a.name, type=a.type_id) for a in ancestors],
        location=[row.lon, row.lat] if row.lon is not None else None,
        bbox=[row.xmin, row.ymin, row.xmax, row.ymax] if has_geom else None,
        metadata=row.metadata,
        children=[ChildSummary(type=c.id, type_plural=c.plural, count=c.n) for c in children],
        commodity=await _commodity(db, entity_id) if row.type_id == "commodity" else None,
        is_demo=row.source_is_demo,
    )
    return _envelope(detail, [row])


async def _commodity(db: AsyncSession, entity_id: UUID) -> CommodityInfo | None:
    row = (
        await db.execute(
            text(
                """
                SELECT c.class, c.canonical_unit, p.id AS pid, p.name AS pname
                  FROM commodity_taxonomy c LEFT JOIN entities p ON p.id = c.parent_commodity_id
                 WHERE c.entity_id = :id
                """
            ),
            {"id": entity_id},
        )
    ).one_or_none()
    if row is None:
        return None
    variants = (
        await db.execute(
            text(
                "SELECT e.id, e.name FROM commodity_taxonomy c "
                "JOIN entities e ON e.id = c.entity_id "
                "WHERE c.parent_commodity_id = :id ORDER BY e.name"
            ),
            {"id": entity_id},
        )
    ).all()
    return CommodityInfo(
        commodity_class=row._mapping["class"],
        canonical_unit=row.canonical_unit,
        parent=EntityRef(id=row.pid, name=row.pname, type="commodity") if row.pid else None,
        variants=[EntityRef(id=v.id, name=v.name, type="commodity") for v in variants],
    )


async def nearby(
    db: AsyncSession, entity_id: UUID, *, radius_km: float, types: list[str] | None, limit: int
) -> Envelope[list[NearbyHit]]:
    """Radius query on the geography type (metres on the spheroid, not degrees), measured to
    each item's real shape: a pipeline that passes through the origin is 0 km away."""
    if not 0 < radius_km <= MAX_RADIUS_KM:
        raise InvalidInputError(f"Radius must be between 0 and {MAX_RADIUS_KM} km.")
    origin = await db.scalar(
        text("SELECT label_point FROM entities WHERE id = :id AND label_point IS NOT NULL"),
        {"id": entity_id},
    )
    if origin is None:
        raise NotFoundError("That item has no location to search around.")
    rows = (
        await db.execute(
            text(
                f"""
                SELECT e.id, e.name, e.type_id, t.name AS type_name, NULL::text AS matched_alias,
                       {_CONTEXT} AS context, e.updated_at,
                       ST_Distance(e.geom::geography, o.label_point::geography) / 1000 AS km,
                       {SOURCE_COLUMNS}
                  FROM entities e JOIN entity_types t ON t.id = e.type_id {SOURCE_JOIN},
                       (SELECT label_point FROM entities WHERE id = :id) o
                 WHERE e.id <> :id AND NOT t.is_geography AND ST_Dimension(e.geom) < 2
                   AND ST_DWithin(e.geom::geography, o.label_point::geography, :m)
                   AND (CAST(:types AS text[]) IS NULL OR e.type_id = ANY(CAST(:types AS text[])))
                 ORDER BY km, e.name
                 LIMIT :limit
                """  # noqa: S608 - only module constants interpolated; values are bound
            ),
            {"id": entity_id, "m": radius_km * 1000, "types": types, "limit": limit},
        )
    ).all()
    hits = [NearbyHit(**_hit(r).model_dump(), distance_km=round(r.km, 1)) for r in rows]
    return _envelope(hits, rows)


async def within(
    db: AsyncSession, entity_id: UUID, *, types: list[str] | None, limit: int
) -> Envelope[list[EntityHit]]:
    """What is in this area: everything the hierarchy places in it (a terminal drawn just
    offshore still belongs to its state), plus points inside the polygon and lines crossing it."""
    kind = await db.scalar(
        text(
            "SELECT t.geometry_kind FROM entities e JOIN entity_types t ON t.id = e.type_id "
            "WHERE e.id = :id"
        ),
        {"id": entity_id},
    )
    if kind is None:
        raise NotFoundError("We could not find that place.")
    if kind != "polygon":
        raise InvalidInputError("Only areas (countries, states) can contain other items.")
    rows = (
        await db.execute(
            text(
                f"""
                SELECT e.id, e.name, e.type_id, t.name AS type_name, NULL::text AS matched_alias,
                       {_CONTEXT} AS context, e.updated_at, {SOURCE_COLUMNS}
                  FROM entities e JOIN entity_types t ON t.id = e.type_id {SOURCE_JOIN},
                       (SELECT geom FROM entities WHERE id = :id) area
                 WHERE e.id <> :id AND NOT t.is_geography
                   AND (EXISTS (SELECT 1 FROM entity_hierarchy h
                                 WHERE h.ancestor_id = :id AND h.descendant_id = e.id)
                        OR CASE WHEN ST_Dimension(e.geom) = 0 THEN ST_Contains(area.geom, e.geom)
                                ELSE ST_Intersects(area.geom, e.geom) END)
                   AND (CAST(:types AS text[]) IS NULL OR e.type_id = ANY(CAST(:types AS text[])))
                 ORDER BY t.sort_order, e.name
                 LIMIT :limit
                """  # noqa: S608 - only module constants interpolated; values are bound
            ),
            {"id": entity_id, "types": types, "limit": limit},
        )
    ).all()
    return _envelope([_hit(r) for r in rows], rows)


async def map_layers(db: AsyncSession) -> Envelope[list[MapLayer]]:
    rows = (
        await db.execute(
            text(
                f"""
                SELECT t.id, t.plural, t.geometry_kind, count(*) AS n,
                       bool_or(s.is_demo) AS any_demo,
                       max(e.updated_at) AS updated_at, {SOURCE_COLUMNS}
                  FROM entities e JOIN entity_types t ON t.id = e.type_id {SOURCE_JOIN}
                 WHERE t.map_layer
                 GROUP BY t.id, t.plural, t.geometry_kind, t.sort_order, s.id, s.name, s.publisher,
                          l.attribution, l.url, l.tier, s.is_demo
                 ORDER BY t.sort_order
                """  # noqa: S608 - only module constants interpolated; values are bound
            )
        )
    ).all()
    layers: dict[str, MapLayer] = {}
    for r in rows:
        prior = layers.get(r.id)
        layers[r.id] = MapLayer(
            id=r.id,
            name=r.plural,
            geometry_kind=r.geometry_kind,
            count=r.n + (prior.count if prior else 0),
            is_demo=r.any_demo or bool(prior and prior.is_demo),
            demo_count=(r.n if r.any_demo else 0) + (prior.demo_count if prior else 0),
        )
    return _envelope(list(layers.values()), rows)


BASEMAP_LAYERS = {"countries": "country", "states": "state"}


async def data_version(db: AsyncSession) -> str:
    stamp = await db.scalar(text("SELECT max(updated_at) FROM entities"))
    return stamp.isoformat() if stamp else "empty"


async def tile(db: AsyncSession, layer: str, z: int, x: int, y: int) -> bytes:
    """One Mapbox Vector Tile. Basemap layers draw country/state polygons (simplified at low
    zoom); every other layer is an entity type with map_layer = true."""
    if not (0 <= z <= 16 and 0 <= x < 2**z and 0 <= y < 2**z):
        raise InvalidInputError("Tile coordinates are out of range.")
    if layer in BASEMAP_LAYERS:
        types = [BASEMAP_LAYERS[layer]]
        column = "geom_low" if z <= 4 else "geom"
    else:
        is_layer = await db.scalar(
            text("SELECT map_layer FROM entity_types WHERE id = :t"), {"t": layer}
        )
        if not is_layer:
            raise NotFoundError(f"There is no map layer called {layer}.")
        types, column = [layer], "geom"
    data: bytes | None = await db.scalar(
        text(
            f"""
            WITH bounds AS (SELECT ST_TileEnvelope(:z, :x, :y) AS env),
            features AS (
              SELECT ST_AsMVTGeom(ST_Transform(e.{column}, 3857), bounds.env, 4096, 64, true)
                       AS geom,
                     e.id::text AS id, e.name, e.type_id AS type, s.is_demo,
                     e.metadata->>'carries' AS carries  -- colours pipelines: oil vs gas
                FROM entities e JOIN sources_visible s ON s.id = e.source_id, bounds
               WHERE e.type_id = ANY(CAST(:types AS text[]))
                 AND e.natural_key <> 'adm0:ATA'  -- Antarctica cannot be projected to 3857
                 AND e.{column} && ST_Transform(bounds.env, 4326)
            )
            SELECT ST_AsMVT(features, :layer, 4096, 'geom') FROM features WHERE geom IS NOT NULL
            """  # noqa: S608 - column picked from a fixed pair; values are bound
        ),
        {"z": z, "x": x, "y": y, "types": types, "layer": layer},
    )
    return bytes(data or b"")


class OwnershipLink(_Out):
    id: UUID  # the other entity
    name: str
    type: str
    share: float | None  # effective share through the chain, percent; None when unknown
    direct: bool  # owns it outright, not through another company
    path: str | None


class Ownership(_Out):
    owners: list[OwnershipLink]  # who owns this entity
    owns: list[OwnershipLink]  # what this entity owns


async def ownership(db: AsyncSession, entity_id: UUID) -> Envelope[Ownership]:
    """Owners of an asset and assets of an owner (GEM ownership tracker), largest share first.
    Both ends are read through sources_visible."""

    async def side(mine: str, other: str) -> list[OwnershipLink]:
        rows = (
            await db.execute(
                text(
                    f"""
                    SELECT o.id, o.name, o.type_id, l.share, l.path
                      FROM entity_links l
                      JOIN entities o ON o.id = l.{other}
                      JOIN sources_visible so ON so.id = o.source_id
                      JOIN sources_visible sl ON sl.id = l.source_id
                     WHERE l.{mine} = :id AND l.relation = 'owns'
                     ORDER BY l.share DESC NULLS LAST, o.name
                     LIMIT 200
                    """  # noqa: S608 - column names are fixed literals; values are bound
                ),
                {"id": entity_id},
            )
        ).all()
        return [
            OwnershipLink(
                id=r.id,
                name=r.name,
                type=r.type_id,
                share=r.share,
                direct=(r.path or "").count("->") == 1,
                path=r.path,
            )
            for r in rows
        ]

    visible = await db.scalar(
        text(
            "SELECT 1 FROM entities e JOIN sources_visible s ON s.id = e.source_id WHERE e.id = :id"
        ),
        {"id": entity_id},
    )
    data = (
        Ownership(
            owners=await side("object_id", "subject_id"), owns=await side("subject_id", "object_id")
        )
        if visible
        else Ownership(owners=[], owns=[])
    )
    refs = (
        await db.execute(
            text(
                "SELECT s.id, s.name, s.publisher, coalesce(l.attribution, s.name) AS attribution, "
                "l.url, l.tier, s.is_demo FROM sources_visible s "
                "LEFT JOIN licence_records l ON l.id = s.licence_id "
                "WHERE s.id = 'global_energy_monitor'"
            )
        )
    ).all()
    sources = [
        SourceRef(
            id=r.id,
            name=r.name,
            publisher=r.publisher,
            attribution=r.attribution,
            licence_url=r.url,
            tier=r.tier,
            is_demo=r.is_demo,
        )
        for r in refs
    ]
    return Envelope(data=data, meta=DataMeta.of(sources, None))
