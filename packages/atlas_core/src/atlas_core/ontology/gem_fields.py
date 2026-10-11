# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Oil and gas fields from GEM's Global Oil and Gas Extraction Tracker (CC BY 4.0), completion
plan D11, so an outage at a field has a place, an output and an owner.

One `oil_gas_field` entity per field unit with coordinates ("Field-level main data"): status,
fuel, operator, basin, onshore or offshore. Output from "Field-level production data": the
latest year GEM has for the unit, liquids (oil, condensate, oil and condensate, gas
condensate; NGLs left out, as for producers) in barrels a day, and gas in million cubic metres a
year. Years differ by field (GEM reports what each government or company published), so each
field carries its own year.

Owners come from the unit's "Parent(s)" ("Equinor ASA [60.0%]; DNO ASA [20.0%]"). A parent
is linked only when its name matches, exactly and ignoring case, an entity in GEM's Global
Energy Ownership Tracker ("All Entities": Name or Full Name); it then becomes, or is, the same
GEM company the pipelines use (natural key gem:<entity id>), with the share GEM gives, or none.
A parent with no exact match stays in the field's own text, unlinked: no fuzzy matching.
Run after `atlas seed owners` (which rebuilds GEM's companies and links)."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import openpyxl
from shapely.geometry import Point
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.gem_pipelines import GEM_SOURCE
from atlas_core.ontology.osm_refineries import _country_for

MAIN = "Field-level main data"
PRODUCTION = "Field-level production data"
LIQUIDS = {"oil", "condensate", "oil and condensate", "gas condensate", "crude oil"}
GAS = {"gas", "associated gas", "dry gas", "natural gas"}
PARENT = re.compile(r"^(?P<name>.+?)\s*(?:\[(?P<share>[\d.]+)%\])?$")
KEY = "gem-field:"


@dataclass(frozen=True)
class Field:
    unit_id: str
    name: str
    country: str
    status: str
    fuel: str
    lat: float
    lon: float
    operator: str
    parents: tuple[tuple[str, float | None], ...]
    basin: str
    onshore: str
    liquids_bpd: float | None
    gas_mcm_y: float | None
    production_year: int | None
    wiki: str


def parse_parents(raw: str) -> tuple[tuple[str, float | None], ...]:
    """'Aker BP ASA [50.0%]; DNO ASA' -> (('Aker BP ASA', 50.0), ('DNO ASA', None))."""
    out: list[tuple[str, float | None]] = []
    for part in (p.strip() for p in (raw or "").split(";")):
        m = PARENT.match(part)
        if part and m:
            share = m.group("share")
            out.append((m.group("name").strip(), float(share) if share else None))
    return tuple(out)


def _rows(book: Any, sheet: str) -> list[dict[str, Any]]:
    rows = book[sheet].iter_rows(values_only=True)
    header = [str(h) for h in next(rows)]
    return [dict(zip(header, r, strict=False)) for r in rows if r and r[0]]


def _number(v: Any) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


@dataclass
class _Year:
    liquids_bpd: float = 0.0
    gas_mcm_y: float = 0.0
    has_liquids: bool = False
    has_gas: bool = False


def production(rows: list[dict[str, Any]]) -> dict[str, tuple[int, float | None, float | None]]:
    """unit id -> (latest year, liquids b/d, gas million m³ a year) from the production sheet."""
    by: dict[str, dict[int, _Year]] = defaultdict(lambda: defaultdict(_Year))
    for r in rows:
        year, qty = _number(r.get("Data Year")), _number(r.get("Quantity (converted)"))
        fuel, unit = str(r.get("Fuel description") or "").strip(), str(r.get("Units (converted)"))
        if year is None or qty is None:
            continue
        cell = by[str(r["Unit ID"])][int(year)]
        if fuel in LIQUIDS and unit == "million bbl/y":
            cell.liquids_bpd += qty * 1e6 / 365
            cell.has_liquids = True
        elif fuel in GAS and unit == "million m³/y":
            cell.gas_mcm_y += qty
            cell.has_gas = True
    out: dict[str, tuple[int, float | None, float | None]] = {}
    for unit_id, years in by.items():
        year = max(years)
        y = years[year]
        out[unit_id] = (
            year,
            round(y.liquids_bpd) if y.has_liquids else None,
            round(y.gas_mcm_y, 1) if y.has_gas else None,
        )
    return out


def read_fields(path: Path) -> list[Field]:
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    output = production(_rows(book, PRODUCTION))
    found: list[Field] = []
    for r in _rows(book, MAIN):
        lat, lon = _number(r.get("Latitude")), _number(r.get("Longitude"))
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue  # no location, no place on the map (GEM gives some only at project level)
        unit_id = str(r["Unit ID"])
        year, liquids, gas = output.get(unit_id, (None, None, None))
        found.append(
            Field(
                unit_id=unit_id,
                name=str(r.get("Unit Name") or unit_id),
                country=str(r.get("Country/Area") or ""),
                status=str(r.get("Status") or "unknown") or "unknown",
                fuel=str(r.get("Fuel type") or ""),
                lat=lat,
                lon=lon,
                operator=str(r.get("Operator") or ""),
                parents=parse_parents(str(r.get("Parent(s)") or "")),
                basin=str(r.get("Basin") or ""),
                onshore=str(r.get("Onshore/Offshore") or ""),
                liquids_bpd=liquids,
                gas_mcm_y=gas,
                production_year=year,
                wiki=str(r.get("Wiki URL (field)") or ""),
            )
        )
    ids = [f.unit_id for f in found]
    if len(ids) != len(set(ids)):
        raise ValueError("GEM field unit ids must be unique")
    return found


def gem_entities(path: Path) -> dict[str, tuple[str, str]]:
    """lower(name or full name) -> (GEM entity id, display name) from the ownership tracker."""
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out: dict[str, tuple[str, str]] = {}
    for r in _rows(book, "All Entities"):
        if str(r.get("Entity Type") or "") in {"unknown entity", "person"}:
            continue
        name = str(r.get("Name") or "").strip()
        for label in (name, str(r.get("Full Name") or "").strip()):
            if label:
                out.setdefault(label.lower(), (str(r["Entity ID"]), name or label))
    return out


async def load_fields(
    db: AsyncSession, fields: list[Field], entities: dict[str, tuple[str, str]]
) -> dict[str, int]:
    countries = {
        r.n: r.id
        for r in (
            await db.execute(
                text(
                    "SELECT e.id, lower(e.name) AS n FROM entities e WHERE e.type_id = 'country' "
                    "UNION SELECT a.entity_id, lower(a.alias) FROM entity_aliases a "
                    "JOIN entities e ON e.id = a.entity_id AND e.type_id = 'country'"
                )
            )
        ).all()
    }
    companies = {
        r.value: r.entity_id
        for r in (
            await db.execute(
                text(
                    "SELECT x.value, x.entity_id FROM entity_external_ids x "
                    "JOIN entities e ON e.id = x.entity_id AND e.type_id = 'company' "
                    "WHERE x.scheme = 'gem_entity'"
                )
            )
        ).all()
    }
    ids: dict[str, UUID] = {}
    links: dict[tuple[UUID, UUID], tuple[float | None, str]] = {}
    unmatched = 0
    for f in fields:
        country = countries.get(f.country.lower()) or await _country_for(db, f.lon, f.lat)
        ids[f.unit_id] = await upsert_entity(
            db,
            EntityWrite(
                source_id=GEM_SOURCE,
                natural_key=f"{KEY}{f.unit_id}",
                type_id="oil_gas_field",
                name=f.name,
                geometry=Point(f.lon, f.lat),
                country_id=country,
                parent_id=country,
                metadata={
                    "status": f.status,
                    "fuel": f.fuel,
                    "operator": f.operator,
                    "owners": "; ".join(
                        n + (f" [{s:g}%]" if s is not None else "") for n, s in f.parents
                    ),
                    "basin": f.basin,
                    "onshore": f.onshore,
                    "liquids_bpd": f.liquids_bpd,
                    "gas_mcm_y": f.gas_mcm_y,
                    "production_year": f.production_year,
                    "wiki": f.wiki,
                },
                external_ids=[("gem_field", f.unit_id)],
            ),
        )
        for name, share in f.parents:
            hit = entities.get(name.lower())
            if hit is None:
                unmatched += 1
                continue
            gem_id, label = hit
            if gem_id not in companies:
                companies[gem_id] = await upsert_entity(
                    db,
                    EntityWrite(
                        source_id=GEM_SOURCE,
                        natural_key=f"gem:{gem_id}",
                        type_id="company",
                        name=label,
                        external_ids=[("gem_entity", gem_id)],
                    ),
                )
            key = (companies[gem_id], ids[f.unit_id])
            prior = links.get(key)
            if prior is None or (share or 0) > (prior[0] or 0):
                links[key] = (
                    share,
                    f"GEM extraction tracker: {name}" + (f" [{share:g}%]" if share else ""),
                )
    await db.execute(
        text(
            "DELETE FROM entities WHERE source_id = :s AND type_id = 'oil_gas_field' "
            "AND NOT (natural_key = ANY(:k))"
        ),
        {"s": GEM_SOURCE, "k": [f"{KEY}{u}" for u in ids]},
    )
    await db.execute(
        text(
            "DELETE FROM entity_links l USING entities o WHERE o.id = l.object_id "
            "AND o.type_id = 'oil_gas_field' AND l.source_id = :s"
        ),
        {"s": GEM_SOURCE},
    )
    for (company, field), (share, path) in links.items():
        await db.execute(
            text(
                "INSERT INTO entity_links (subject_id, object_id, relation, share, path, "
                "source_id) VALUES (:a, :b, 'owns', :s, :p, :src) ON CONFLICT DO NOTHING"
            ),
            {"a": company, "b": field, "s": None if share is None else min(share, 100.0),
             "p": path, "src": GEM_SOURCE},
        )  # fmt: skip
    return {
        "fields": len(ids),
        "with_liquids": sum(1 for f in fields if f.liquids_bpd),
        "owner_links": len(links),
        "parents_unmatched": unmatched,
    }
