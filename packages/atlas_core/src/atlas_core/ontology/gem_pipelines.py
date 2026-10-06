# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Load oil and NGL pipelines from Global Energy Monitor's Global Oil Infrastructure Tracker.

Reads the tracker's GeoJSON (downloaded by the owner through GEM's form; kept in .data/gem, not
in git) and loads every operating or under-construction oil or NGL segment that has a route, as
a `pipeline` entity under the GEM source (CC BY 4.0). Routes are simplified to about 1 km
(0.01 degrees) for storage. Each keeps its owner and parent text, GEM's owner entity ids (for the
ownership tracker), capacity in barrels a day, status and start/end countries. A segment is keyed
by GEM's ProjectID, so a re-load updates in place; pipelines GEM no longer lists are removed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import UUID

from shapely.geometry import shape
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.entities_write import EntityWrite, upsert_entity

GEM_SOURCE = "global_energy_monitor"
KEEP_STATUS = {"operating", "construction"}
KEEP_FUEL = {"Oil", "NGL"}
SIMPLIFY_DEG = 0.01


def _number(v: Any) -> float | None:
    try:
        return float(str(v).replace(",", "")) if v not in (None, "", "--") else None
    except ValueError:
        return None


def read_pipelines(path: Path) -> list[dict[str, Any]]:
    features = json.loads(path.read_text(encoding="utf-8"))["features"]
    return [
        f
        for f in features
        if f.get("geometry")
        and f["properties"].get("Status") in KEEP_STATUS
        and f["properties"].get("Fuel") in KEEP_FUEL
    ]


async def _countries(db: AsyncSession) -> dict[str, UUID]:
    """Country name or alias (lower case) -> entity id, to place a pipeline by its start."""
    rows = (
        await db.execute(
            text(
                "SELECT e.id, lower(e.name) AS n FROM entities e WHERE e.type_id = 'country' "
                "UNION SELECT a.entity_id, lower(a.alias) FROM entity_aliases a "
                "JOIN entities e ON e.id = a.entity_id AND e.type_id = 'country'"
            )
        )
    ).all()
    return {r.n: r.id for r in rows}


async def load_pipelines(db: AsyncSession, features: list[dict[str, Any]]) -> dict[str, int]:
    countries = await _countries(db)
    keys: list[str] = []
    unplaced = 0
    for f in features:
        p = f["properties"]
        key = f"gem:{p['ProjectID']}"
        keys.append(key)
        start = str(p.get("StartCountryOrArea") or "").strip().lower()
        country = countries.get(start)
        unplaced += country is None
        name = str(p.get("PipelineName") or "Pipeline")
        segment = str(p.get("SegmentName") or "").strip()
        await upsert_entity(
            db,
            EntityWrite(
                source_id=GEM_SOURCE,
                natural_key=key,
                type_id="pipeline",
                name=f"{name} ({segment})" if segment else name,
                geometry=shape(f["geometry"]).simplify(SIMPLIFY_DEG, preserve_topology=False),
                country_id=country,
                parent_id=country,
                metadata={
                    "carries": "NGL" if p.get("Fuel") == "NGL" else "crude oil",
                    "status": p.get("Status"),
                    "capacity_bpd": _number(p.get("CapacityBOEd")),
                    "owner": p.get("Owner"),
                    "parent": p.get("Parent"),
                    "gem_owner_ids": p.get("OwnerEntityIDs"),
                    "countries": p.get("CountriesOrAreas"),
                    "start": p.get("StartLocation"),
                    "end": p.get("EndLocation"),
                    "location_source": p.get("Wiki"),
                    "location_precision": "route",
                },
                aliases=[(name, "name")] if segment else [],
                external_ids=[("gem_project", str(p["ProjectID"]))],
            ),
        )
    removed = len(
        (
            await db.execute(
                text(
                    "DELETE FROM entities WHERE source_id = :s AND type_id = 'pipeline' "
                    "AND NOT (natural_key = ANY(:k)) RETURNING id"
                ),
                {"s": GEM_SOURCE, "k": keys},
            )
        ).all()
    )
    return {"pipelines": len(features), "without_country": unplaced, "removed": removed}
