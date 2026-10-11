# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Event -> one place for a company (completion plan C9): its extra fuel bill, when it reports
one to the SEC, the oil pipelines it owns in countries whose routed crude exports the
scenario strands (GEM ownership, effective share through the ownership chain), and for a
refiner or producer (phase D) its refineries and what the scenario does to its margin or its
crude revenue (energy_view.py).

A pipeline in a stranded country is exposed, not necessarily idle: the share stranded is the
country's routed crude exports with no sea route left, not the pipeline's own flow. Bypass
pipelines (BYPASSES, the ones EIA names for each chokepoint) are the opposite: they carry oil
around the closure, so they are marked as such and never counted as stranded."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.companies_view import CompaniesView, CompanyHit
from atlas_core.causal.energy_view import EnergyHit, EnergyView

TOP_OWNERS = 40  # GEM owners offered as places: the largest by owned oil pipeline capacity
TOP_ASSETS = 10
TOP_FIELDS = 10
# Pipelines that carry oil around a closed chokepoint, by the start of their GEM name (EIA, World
# Oil Transit Chokepoints: the Saudi East-West and UAE Habshan-Fujairah lines for Hormuz, SUMED
# for Suez).
BYPASSES = {
    "hormuz": ("East-West Crude Oil Pipeline", "Bab-Habshan–Fujairah Oil Pipeline"),  # noqa: RUF001 - GEM spells it with an en dash
    "suez": ("Sumed Oil Pipeline",),
}


class OwnedAsset(BaseModel):
    model_config = ConfigDict(frozen=True)
    name: str
    country: str
    capacity_mbd: float | None
    owner_share: float | None  # effective share, 0-1; None when GEM does not know it
    stranded_share: float  # of the country's routed crude exports, 0-1 (0 for a bypass)
    bypass: bool = False  # carries oil around the closure


class OwnedRefinery(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    country: str | None
    capacity_mbd: float | None
    owner_share: float | None  # of the refinery's EIA capacity, 0-1
    stopped: bool  # the scenario stops it


class OwnedField(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    country: str | None
    status: str
    liquids_mbd: float | None  # the field's latest liquids output (GEM), million b/d
    year: int | None  # the year of that output
    owner_share: float | None  # GEM's share for this owner, 0-1


class CompanyPlace(BaseModel):
    model_config = ConfigDict(frozen=True)
    fuel: CompanyHit | None
    energy: EnergyHit | None = None  # a refiner's lost margin or a producer's extra revenue
    refineries: list[OwnedRefinery] = []  # the map refineries it owns (EIA parent)
    fields: list[OwnedField] = []  # its largest oil and gas fields (GEM parents), top TOP_FIELDS
    fields_total: int = 0
    assets: list[OwnedAsset]
    assets_total: int  # owned pipelines in stranded countries, before the top-N cut
    note: str


async def company_options(
    db: AsyncSession, companies: CompaniesView | None
) -> list[tuple[UUID, str]]:
    """Companies a closure can be asked about: the SEC fuel users, the refiners and producers
    (phase D) and the largest GEM owners of oil pipelines."""
    found = {c.id: c.name for c in (companies.companies if companies else [])}
    energy = (
        await db.execute(
            text(
                "SELECT e.id, e.name FROM entities e JOIN sources_visible s ON s.id = e.source_id "
                "WHERE e.type_id = 'company' "
                "AND (e.metadata ? 'refining' OR e.metadata ? 'production' "
                "OR e.metadata ? 'marketing')"
            )
        )
    ).all()
    found.update({r.id: r.name for r in energy})
    merged = list(
        (
            await db.execute(
                text(
                    "SELECT jsonb_array_elements_text(metadata->'gem_entities') FROM entities "
                    "WHERE type_id = 'company' AND jsonb_typeof(metadata->'gem_entities') = 'array'"
                )
            )
        ).scalars()
    )
    rows = (
        await db.execute(
            text(
                """
                SELECT c.id, c.name,
                       sum((p.metadata->>'capacity_bpd')::float * coalesce(l.share, 100) / 100)
                         AS owned
                  FROM entity_links l
                  JOIN entities c ON c.id = l.subject_id AND c.type_id = 'company'
                  JOIN entities p ON p.id = l.object_id AND p.type_id = 'pipeline'
                  JOIN sources_visible s ON s.id = p.source_id
                 WHERE l.relation = 'owns' AND p.metadata->>'carries' IN ('crude oil', 'NGL')
                   -- a GEM owner that one of ATLAS's companies stands for is offered as that
                   -- company, not twice
                   AND NOT EXISTS (
                     SELECT 1 FROM entity_external_ids x
                      WHERE x.entity_id = c.id AND x.scheme = 'gem_entity'
                        AND x.value = ANY(CAST(:merged AS text[])))
                 GROUP BY c.id, c.name
                 ORDER BY owned DESC NULLS LAST
                 LIMIT :n
                """
            ),
            {"n": TOP_OWNERS, "merged": merged},
        )
    ).all()
    for r in rows:
        found.setdefault(r.id, r.name)
    return sorted(found.items(), key=lambda kv: kv[1])


async def company_place(
    db: AsyncSession,
    company: UUID,
    companies: CompaniesView | None,
    stranded: dict[UUID, float],
    closed: list[str],
    energy: EnergyView | None = None,
) -> CompanyPlace:
    fuel = next((c for c in (companies.companies if companies else []) if c.id == company), None)
    hit = next((h for h in (energy.hits if energy else []) if h.id == company), None)
    owned = (
        await db.execute(
            text(
                """
                SELECT r.id, r.name, k.name AS country, l.share,
                       (r.metadata->>'capacity_bpd')::float AS bpd
                  FROM entity_links l
                  JOIN sources_visible ls ON ls.id = l.source_id
                  JOIN entities r ON r.id = l.object_id AND r.type_id = 'refinery'
                  JOIN sources_visible s ON s.id = r.source_id
                  LEFT JOIN entities k ON k.id = r.country_id
                 WHERE l.relation = 'owns' AND l.subject_id = :c
                 ORDER BY bpd DESC NULLS LAST
                """
            ),
            {"c": company},
        )
    ).all()
    field_rows = (
        await db.execute(
            text(
                """
                SELECT f.id, f.name, k.name AS country, f.metadata->>'status' AS status,
                       (f.metadata->>'liquids_bpd')::float AS bpd,
                       f.metadata->>'production_year' AS year, l.share
                  FROM entity_links l
                  JOIN sources_visible ls ON ls.id = l.source_id
                  JOIN entities f ON f.id = l.object_id AND f.type_id = 'oil_gas_field'
                  LEFT JOIN entities k ON k.id = f.country_id
                 WHERE l.relation = 'owns' AND l.subject_id = :c
                 ORDER BY (f.metadata->>'liquids_bpd')::float * coalesce(l.share, 100) DESC
                          NULLS LAST
                """
            ),
            {"c": company},
        )
    ).all()
    fields = [
        OwnedField(
            id=r.id,
            name=r.name,
            country=r.country,
            status=r.status or "unknown",
            liquids_mbd=round(r.bpd / 1e6, 3) if r.bpd else None,
            year=int(float(r.year)) if r.year else None,
            owner_share=round(float(r.share) / 100, 3) if r.share is not None else None,
        )
        for r in field_rows
    ]
    stopped_names = set(hit.refineries) if hit else set()
    refineries = [
        OwnedRefinery(
            id=r.id,
            name=r.name,
            country=r.country,
            capacity_mbd=round(r.bpd / 1e6, 3) if r.bpd else None,
            owner_share=round(float(r.share) / 100, 3) if r.share is not None else None,
            stopped=r.name in stopped_names,
        )
        for r in owned
    ]
    rows = (
        await db.execute(
            text(
                """
                SELECT p.name, k.name AS country, p.country_id, l.share,
                       (p.metadata->>'capacity_bpd')::float AS bpd
                  FROM entity_links l
                  JOIN entities p ON p.id = l.object_id AND p.type_id = 'pipeline'
                  JOIN sources_visible s ON s.id = p.source_id
                  JOIN entities k ON k.id = p.country_id
                 WHERE l.relation = 'owns' AND l.subject_id = :c
                   AND p.metadata->>'carries' IN ('crude oil', 'NGL')
                   AND p.country_id = ANY(CAST(:countries AS uuid[]))
                """
            ),
            {"c": company, "countries": [str(k) for k in stranded]},
        )
    ).all()
    around = tuple(name for c in closed for name in BYPASSES.get(c, ()))
    assets = sorted(
        (
            OwnedAsset(
                name=r.name,
                country=r.country,
                capacity_mbd=round(r.bpd / 1e6, 3) if r.bpd else None,
                owner_share=round(float(r.share) / 100, 3) if r.share is not None else None,
                stranded_share=0.0
                if r.name.startswith(around)
                else round(stranded[r.country_id], 3),
                bypass=r.name.startswith(around),
            )
            for r in rows
        ),
        key=lambda a: (
            not a.bypass,
            -((a.capacity_mbd or 0) * (a.owner_share or 1) * a.stranded_share),
        ),
    )
    return CompanyPlace(
        fuel=fuel,
        energy=hit,
        refineries=refineries,
        fields=fields[:TOP_FIELDS],
        fields_total=len(fields),
        assets=assets[:TOP_ASSETS],
        assets_total=len(assets),
        note=(
            "Fuel bill: SEC filings, crude's share of the fuel price, gross of hedges and "
            "surcharges. Refining margin, crude production, petrol and diesel sales: its 10-K or "
            "annual report, each figure quoted. Fields: GEM's extraction tracker, its parents "
            "and their shares. Refineries: the map refineries whose parent in "
            "EIA's Refinery Capacity Report, or whose operator in PPAC's capacity list, is this "
            "company. Assets: oil pipelines it owns (GEM, effective share through the "
            "ownership chain) in countries whose routed crude exports cannot leave; the share "
            "stranded is the country's, not the pipeline's own."
        ),
    )
