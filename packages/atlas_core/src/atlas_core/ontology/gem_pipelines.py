# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Load pipelines from Global Energy Monitor: oil and NGL from the Global Oil Infrastructure
Tracker, natural gas from the Global Gas Infrastructure Tracker (both CC BY 4.0).

Reads each tracker's GeoJSON (downloaded by the owner through GEM's form; kept in .data/gem, not
in git) and loads every operating or under-construction segment that has a route, as a
`pipeline` entity under the GEM source, with `carries` set to crude oil, NGL or natural gas.
Routes are simplified to about 1 km (0.01 degrees) for storage; only the line parts of a route
are kept (some gas routes are geometry collections). Each keeps its owner and parent text, GEM's
owner entity ids (for the ownership tracker), capacity (barrels a day for oil, billion cubic
metres a year for gas, as GEM gives them), status and start/end countries. A segment is keyed by
GEM's ProjectID (oil and gas ids do not overlap), so a re-load updates in place; segments of the
same fuel that GEM no longer lists are removed, and loading one fuel never removes the other."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import UUID

from shapely.geometry import LineString, MultiLineString, shape
from shapely.geometry.base import BaseGeometry
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.entities_write import EntityWrite, upsert_entity

GEM_SOURCE = "global_energy_monitor"
KEEP_STATUS = {"operating", "construction"}
OIL_FUELS = {"Oil", "NGL"}
GAS_FUELS = {"Gas"}
CARRIES = {"Oil": "crude oil", "NGL": "NGL", "Gas": "natural gas"}
SIMPLIFY_DEG = 0.01


def _number(v: Any) -> float | None:
    try:
        return float(str(v).replace(",", "")) if v not in (None, "", "--") else None
    except ValueError:
        return None


def read_pipelines(path: Path, fuels: set[str] = OIL_FUELS) -> list[dict[str, Any]]:
    features = json.loads(path.read_text(encoding="utf-8"))["features"]
    return [
        f
        for f in features
        if f.get("geometry")
        and f["properties"].get("Status") in KEEP_STATUS
        and f["properties"].get("Fuel") in fuels
    ]


def route(geometry: dict[str, Any]) -> BaseGeometry | None:
    """The line parts of a GEM route, simplified; None when it has no line at all."""
    lines: list[LineString] = []
    stack = [shape(geometry)]
    while stack:
        g = stack.pop()
        if isinstance(g, LineString):
            lines.append(g)
        elif hasattr(g, "geoms"):
            stack.extend(g.geoms)
    lines = [ln for ln in lines if ln.length > 0]
    if not lines:
        return None
    merged = lines[0] if len(lines) == 1 else MultiLineString(lines)
    return merged.simplify(SIMPLIFY_DEG, preserve_topology=False)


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


async def load_pipelines(
    db: AsyncSession, features: list[dict[str, Any]], fuels: set[str] = OIL_FUELS
) -> dict[str, int]:
    countries = await _countries(db)
    keys: list[str] = []
    unplaced = no_route = 0
    for f in features:
        p = f["properties"]
        geometry = route(f["geometry"])
        if geometry is None:
            no_route += 1
            continue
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
                geometry=geometry,
                country_id=country,
                parent_id=country,
                metadata={
                    "carries": CARRIES[str(p.get("Fuel"))],
                    "status": p.get("Status"),
                    **(
                        {"capacity_bcm_y": _number(p.get("CapacityBcm/y"))}
                        if p.get("Fuel") == "Gas"
                        else {"capacity_bpd": _number(p.get("CapacityBOEd"))}
                    ),
                    "owner": p.get("Owner"),
                    "parent": p.get("Parent"),
                    "gem_owner_ids": p.get("OwnerEntityIDs") or p.get("ParentEntityIDs"),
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
                    "AND metadata->>'carries' = ANY(:c) AND NOT (natural_key = ANY(:k)) "
                    "RETURNING id"
                ),
                {"s": GEM_SOURCE, "c": [CARRIES[f] for f in fuels], "k": keys},
            )
        ).all()
    )
    return {
        "pipelines": len(keys),
        "without_route": no_route,
        "without_country": unplaced,
        "removed": removed,
    }
