# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""LNG import and export terminals from Global Energy Monitor's Global Gas Infrastructure Tracker
(CC BY 4.0), downloaded by the owner into .data/gem (causation-map plan, A4).

The workbook lists units (a terminal's trains or phases); ATLAS keeps terminals with at least
one unit operating or under construction and adds up capacity by status, in million tonnes a
year (GEM's CapacityinMtpa). A terminal's position is its first unit's (GEM gives each unit the
terminal's coordinates). The country is resolved from the position, as for refineries, with
GEM's country name as the fallback for floating plants far offshore; owners are kept as GEM
writes them ("Name [share%]")."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any
from uuid import UUID

import openpyxl
from shapely.geometry import Point
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.demo import _state_for
from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.osm_refineries import _country_for

GEM_SOURCE = "global_energy_monitor"
SHEET = "LNG Terminals"
KEEP = {"operating", "construction"}


def read_lng_units(path: Path) -> list[dict[str, Any]]:
    wb = openpyxl.load_workbook(path, read_only=True)
    if SHEET not in wb.sheetnames:
        raise ValueError(f"{path.name}: no '{SHEET}' sheet (not a GGIT LNG workbook?)")
    rows = wb[SHEET].iter_rows(values_only=True)
    head = [str(h) for h in next(rows)]
    return [dict(zip(head, r, strict=False)) for r in rows if r and r[0]]


def terminals(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One record per terminal that has a unit operating or under construction."""
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for u in units:
        by[str(u["ProjectID"])].append(u)
    out: list[dict[str, Any]] = []
    for pid, group in sorted(by.items()):
        live = [u for u in group if u.get("Status") in KEEP]
        first = next((u for u in live if u.get("Latitude") is not None), None)
        if not live or first is None:
            continue
        mtpa: dict[str, float] = defaultdict(float)
        for u in live:
            mtpa[u["Status"]] += float(u.get("CapacityinMtpa") or 0)
        out.append(
            {
                "id": pid,
                "name": first["TerminalName"],
                "lat": float(first["Latitude"]),
                "lon": float(first["Longitude"]),
                "facility_type": first.get("FacilityType") or "unknown",
                "operating_mtpa": round(mtpa["operating"], 2),
                "construction_mtpa": round(mtpa["construction"], 2),
                "status": "operating"
                if mtpa["operating"] or any(u["Status"] == "operating" for u in live)
                else "construction",
                "owners": first.get("Parent") or first.get("Owner"),
                "floating": str(first.get("Floating") or "").lower() == "yes",
                "wiki": first.get("Wiki"),
                "country_name": first.get("Country/Area"),
            }
        )
    return out


async def _country_named(db: AsyncSession, name: str | None) -> UUID | None:
    if not name:
        return None
    found: UUID | None = await db.scalar(
        text("SELECT id FROM entities WHERE type_id = 'country' AND lower(name) = lower(:n)"),
        {"n": name},
    )
    return found


async def load_lng_terminals(db: AsyncSession, path: Path) -> dict[str, int]:
    kept = terminals(read_lng_units(path))
    loaded = skipped = 0
    for t in kept:
        # Floating and offshore plants (Prelude, Coral South) sit far from any coastline, so
        # fall back to the country GEM names.
        country = await _country_for(db, t["lon"], t["lat"]) or await _country_named(
            db, t["country_name"]
        )
        if country is None:
            skipped += 1
            continue
        state = await _state_for(db, country, t["lon"], t["lat"])
        metadata: dict[str, object] = {
            "location_precision": "site",
            "location_source": t["wiki"] or "https://globalenergymonitor.org/",
            "facility_type": t["facility_type"],
            "status": t["status"],
            "capacity_mtpa_operating": t["operating_mtpa"],
            "capacity_mtpa_construction": t["construction_mtpa"],
            "floating": t["floating"],
        }
        if t["owners"]:
            metadata["owners"] = t["owners"]
        await upsert_entity(
            db,
            EntityWrite(
                source_id=GEM_SOURCE,
                natural_key=f"gem-lng:{t['id']}",
                type_id="lng_terminal",
                name=t["name"],
                geometry=Point(t["lon"], t["lat"]),
                country_id=country,
                parent_id=state or country,
                metadata=metadata,
            ),
        )
        loaded += 1
    return {"lng_terminals": loaded, "skipped_no_country": skipped}
