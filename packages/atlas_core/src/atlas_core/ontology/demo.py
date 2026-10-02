# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Load the labelled DEMO facilities (data/demo/facilities.yaml) under the atlas_demo source.

Parents are resolved with PostGIS: the state polygon that contains the point, or failing
that (a coastal terminal drawn just offshore) the nearest state within 60 km.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field
from shapely.geometry import LineString, Point
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.entities_write import EntityWrite, entity_id_by_external, upsert_entity

DEMO_SOURCE = "atlas_demo"
NEAREST_STATE_KM = 60


class _Point(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str
    type: str
    name: str
    country: str
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)
    aliases: list[str] = Field(default_factory=list)
    metadata: dict[str, object] = Field(default_factory=dict)


class _Line(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str
    type: str
    name: str
    country: str
    carries: str
    coordinates: list[tuple[float, float]] = Field(min_length=2)


class DemoFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    points: list[_Point]
    lines: list[_Line]


async def _state_for(db: AsyncSession, country: UUID, lon: float, lat: float) -> UUID | None:
    found: UUID | None = await db.scalar(
        text(
            """
            SELECT id FROM entities
             WHERE type_id = 'state' AND country_id = :c
               AND ST_DWithin(geom::geography,
                              ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :m)
             ORDER BY ST_Distance(geom::geography,
                                  ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography)
             LIMIT 1
            """
        ),
        {"c": country, "lon": lon, "lat": lat, "m": NEAREST_STATE_KM * 1000},
    )
    return found


def read_demo(path: Path) -> DemoFile:
    return DemoFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


async def load_demo(db: AsyncSession, demo: DemoFile) -> dict[str, int]:
    countries: dict[str, UUID] = {}
    for code in {p.country for p in demo.points} | {line.country for line in demo.lines}:
        country = await entity_id_by_external(db, "iso3166_1_alpha2", code)
        if country is None:
            raise RuntimeError(f"Country {code} is not loaded; run 'atlas seed geography' first.")
        countries[code] = country

    unplaced: list[str] = []
    for p in demo.points:
        country = countries[p.country]
        state = await _state_for(db, country, p.lon, p.lat)
        if state is None:
            unplaced.append(p.key)
        await upsert_entity(
            db,
            EntityWrite(
                source_id=DEMO_SOURCE,
                natural_key=p.key,
                type_id=p.type,
                name=p.name,
                geometry=Point(p.lon, p.lat),
                country_id=country,
                parent_id=state or country,
                metadata={**p.metadata, "location_precision": "approximate"},
                aliases=[(a, "name") for a in p.aliases],
            ),
        )
    for line in demo.lines:
        await upsert_entity(
            db,
            EntityWrite(
                source_id=DEMO_SOURCE,
                natural_key=line.key,
                type_id=line.type,
                name=line.name,
                geometry=LineString(line.coordinates),
                country_id=countries[line.country],
                parent_id=countries[line.country],
                metadata={"carries": line.carries, "location_precision": "schematic"},
            ),
        )
    if unplaced:
        raise RuntimeError(f"No state within {NEAREST_STATE_KM} km for: {unplaced}")
    # DEMO entities dropped from the file (replaced by real facilities) are removed once no
    # series or event points at them; the next seed after the DEMO pipelines re-run finishes.
    kept = [p.key for p in demo.points] + [line.key for line in demo.lines]
    removed = await db.execute(
        text(
            """
            DELETE FROM entities e
             WHERE e.source_id = :s AND NOT (e.natural_key = ANY(:kept))
               AND e.type_id NOT IN ('country', 'state')
               AND NOT EXISTS (SELECT 1 FROM series x WHERE x.entity_id = e.id)
               AND NOT EXISTS (SELECT 1 FROM events v WHERE e.id = ANY(v.entity_ids))
            """
        ),
        {"s": DEMO_SOURCE, "kept": kept},
    )
    return {
        "points": len(demo.points),
        "lines": len(demo.lines),
        "removed": removed.rowcount,  # type: ignore[attr-defined]
    }


class _Event(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str
    type: str
    title: str
    summary: str
    starts_on: date
    ends_on: date | None = None
    entities: list[str] = Field(default_factory=list)
    confidence: str = "low"


class EventsFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    events: list[_Event]


def read_events(path: Path) -> EventsFile:
    return EventsFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


async def load_demo_events(db: AsyncSession, events: EventsFile) -> dict[str, int]:
    for e in events.events:
        ids = [
            await db.scalar(
                # DEMO events may be about real facilities (Henry Hub) as well as DEMO ones.
                text(
                    "SELECT id FROM entities WHERE source_id = ANY(:s) AND natural_key = :k "
                    "ORDER BY source_id = 'wikidata' DESC LIMIT 1"
                ),
                {"s": [DEMO_SOURCE, "wikidata"], "k": key},
            )
            for key in e.entities
        ]
        if None in ids:
            raise RuntimeError(f"event {e.key} names an unknown demo entity")
        await db.execute(
            text(
                """
                INSERT INTO events (event_type, title, summary, starts_on, ends_on, entity_ids,
                  source_id, confidence, natural_key)
                VALUES (:t, :title, :summary, :a, :b, CAST(:ids AS uuid[]), :src, :c, :k)
                ON CONFLICT (source_id, natural_key) DO UPDATE SET
                  event_type = EXCLUDED.event_type,
                  title = EXCLUDED.title, summary = EXCLUDED.summary,
                  starts_on = EXCLUDED.starts_on,
                  ends_on = EXCLUDED.ends_on, entity_ids = EXCLUDED.entity_ids,
                  confidence = EXCLUDED.confidence
                """
            ),
            {
                "t": e.type,
                "title": e.title,
                "summary": e.summary,
                "a": e.starts_on,
                "b": e.ends_on,
                "ids": ids,
                "src": DEMO_SOURCE,
                "c": e.confidence,
                "k": e.key,
            },
        )
    return {"events": len(events.events)}
