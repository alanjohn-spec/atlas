# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Owners of the loaded pipelines, from GEM's Global Energy Ownership Tracker (CC BY 4.0).

For every pipeline already loaded (`atlas seed pipelines`), the tracker's "Oil & NGL Pipeline
Ownership" and "Gas Pipeline Ownership" sheets list the ultimate parents and their effective
share through the chain. Each parent with at least MIN_SHARE percent becomes a `company` entity
(headquarters country, listed or not, from the "All Entities" sheet) linked to the pipeline by an
`owns` row with the share and the chain. A parent that owns several segments of one pipeline
gets one link per segment."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import UUID

import openpyxl
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.gem_pipelines import GEM_SOURCE

MIN_SHARE = 1.0  # percent: smaller stakes (index funds and the like) are left out
# GEM placeholders ("small shareholder(s)", "natural person(s)") are not owners to show.
SKIP_TYPES = {"unknown entity", "person"}


def _rows(path: Path, sheet: str) -> list[dict[str, Any]]:
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = book[sheet].iter_rows(values_only=True)
    header = [str(h) for h in next(rows)]
    return [dict(zip(header, r, strict=False)) for r in rows]


async def load_ownership(db: AsyncSession, path: Path) -> dict[str, int]:
    pipelines = {
        r.value: r.entity_id
        for r in (
            await db.execute(
                text(
                    "SELECT value, entity_id FROM entity_external_ids WHERE scheme = 'gem_project'"
                )
            )
        ).all()
    }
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
    entities = {r["Entity ID"]: r for r in _rows(path, "All Entities")}
    links: dict[tuple[str, str], tuple[float | None, str]] = {}
    sheets = ("Oil & NGL Pipeline Ownership", "Gas Pipeline Ownership")
    for r in (r for sheet in sheets for r in _rows(path, sheet)):
        project, parent = r.get("ProjectID"), r.get("Parent GEM Entity ID")
        try:
            share: float | None = float(r.get("Share"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            share = None  # GEM records the owner but not the share ("unknown")
        if project not in pipelines or not parent or (share is not None and share < MIN_SHARE):
            continue
        if entities.get(parent, {}).get("Entity Type") in SKIP_TYPES:
            continue
        key = (str(parent), str(project))
        prior = links.get(key)
        if prior is None or (share or 0) > (prior[0] or 0):
            links[key] = (share, str(r.get("Ownership Path") or ""))
    company_ids: dict[str, UUID] = {}
    for parent in sorted({p for p, _ in links}):
        info = entities.get(parent, {})
        hq = str(info.get("Headquarters Country") or "").strip().lower()
        country = countries.get(hq)
        company_ids[parent] = await upsert_entity(
            db,
            EntityWrite(
                source_id=GEM_SOURCE,
                natural_key=f"gem:{parent}",
                type_id="company",
                name=str(info.get("Name") or info.get("Full Name") or parent),
                country_id=country,
                parent_id=country,  # shown as the company's place: its headquarters country
                metadata={
                    "full_name": info.get("Full Name"),
                    "gem_entity_type": info.get("Entity Type"),
                    "listed": info.get("PubliclyListed"),
                    "home_page": info.get("Home Page"),
                    "headquarters": info.get("Headquarters Country"),
                },
                external_ids=[("gem_entity", parent)],
            ),
        )
    await db.execute(text("DELETE FROM entity_links WHERE source_id = :s"), {"s": GEM_SOURCE})
    await db.execute(
        text(
            "DELETE FROM entities WHERE source_id = :s AND type_id = 'company' "
            "AND NOT (id = ANY(CAST(:keep AS uuid[])))"
        ),
        {"s": GEM_SOURCE, "keep": [str(i) for i in company_ids.values()]},
    )
    for (parent, project), (share, chain) in links.items():
        await db.execute(
            text(
                "INSERT INTO entity_links (subject_id, object_id, relation, share, path, "
                "source_id) VALUES (:a, :b, 'owns', :s, :p, :src)"
            ),
            {
                "a": company_ids[parent],
                "b": pipelines[project],
                "s": None if share is None else min(share, 100.0),
                "p": chain,
                "src": GEM_SOURCE,
            },
        )
    return {"companies": len(company_ids), "ownership_links": len(links)}
