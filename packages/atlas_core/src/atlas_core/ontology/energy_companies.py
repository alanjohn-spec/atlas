# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Refiners and producers (completion plan, phase D) from data/companies/energy_companies.yaml.

Each company's operating figures (refinery throughput and margin per barrel, crude production)
are copied from its 10-K, and each figure must appear, as printed, in a quote of the evidence
item it names in the curated rule set: a figure that is not in its quote is a load error, so a
typo cannot reach a scenario. `atlas causal verify` re-reads those quotes from the filings.

Ownership (plan D10d, the EIA part): a company owns the map refineries whose parent corporation
in EIA's Refinery Capacity Report it lists in `eia_corporations`. The share is the company's
EIA capacity at that map refinery over the refinery's total, so a plant with sites under two
parents is split by capacity. Links carry the EIA source, so they show wherever EIA does."""

from __future__ import annotations

import calendar
import re
from collections import defaultdict
from pathlib import Path
from typing import Literal
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.rules import RuleSet
from atlas_core.ontology.companies import COMPANY_SOURCE, SEC_CIK_SCHEME, TICKER_SCHEME
from atlas_core.ontology.eia_refineries import EIA_SOURCE, EiaRefineriesFile
from atlas_core.ontology.entities_write import EntityWrite, entity_id_by_external, upsert_entity
from atlas_core.ontology.osm_refineries import OSM_SOURCE


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RefiningYear(_Strict):
    year: int = Field(ge=2000, le=2100)
    throughput: float = Field(gt=0)
    margin: float  # can be negative in a bad year


class Refining(_Strict):
    evidence: str
    throughput_unit: Literal["kbd", "bpd"]
    margin_unit: Literal["usd_per_bbl", "usd_m"]
    margin_name: str
    years: list[RefiningYear] = Field(min_length=1)

    def throughput_bpd(self, y: RefiningYear) -> float:
        return y.throughput * 1000 if self.throughput_unit == "kbd" else y.throughput

    def margin_per_bbl(self, y: RefiningYear) -> float:
        """$ a barrel: as filed, or the year's margin over the barrels run that year."""
        if self.margin_unit == "usd_per_bbl":
            return y.margin
        days = 366 if calendar.isleap(y.year) else 365
        return y.margin * 1e6 / (self.throughput_bpd(y) * days)

    def margin_range(self) -> tuple[float, float]:
        per = [self.margin_per_bbl(y) for y in self.years]
        return round(min(per), 2), round(max(per), 2)

    def latest(self) -> RefiningYear:
        return max(self.years, key=lambda y: y.year)


class ProductionYear(_Strict):
    year: int = Field(ge=2000, le=2100)
    crude_kbd: list[float] = Field(min_length=1)  # parts as filed (e.g. US and international)

    @property
    def total_kbd(self) -> float:
        return sum(self.crude_kbd)


class Production(_Strict):
    evidence: str
    basis: str
    years: list[ProductionYear] = Field(min_length=1)

    def latest(self) -> ProductionYear:
        return max(self.years, key=lambda y: y.year)


class EnergyCompany(_Strict):
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    name: str
    country: str = Field(pattern=r"^[A-Z]{2}$")
    ticker: str | None = None
    exchange: str | None = None
    sec_cik: str | None = Field(default=None, pattern=r"^\d{10}$")
    role: Literal["refiner", "producer", "integrated", "oil_marketing"]
    eia_corporations: list[str] = Field(default_factory=list)
    refining: Refining | None = None
    production: Production | None = None

    @model_validator(mode="after")
    def _has_figures(self) -> EnergyCompany:
        if self.refining is None and self.production is None:
            raise ValueError(f"{self.key}: a company needs refining or production figures")
        for part in (self.refining, self.production):
            if part is not None and len({y.year for y in part.years}) != len(part.years):
                raise ValueError(f"{self.key}: a year is listed twice")
        return self


class EnergyCompaniesFile(_Strict):
    companies: list[EnergyCompany]


def printed(value: float) -> set[str]:
    """The ways a filing prints a number: 2989 -> 2,989; 832.9 -> 832.9; 16.0 -> 16.00."""
    out = {f"{value:,.2f}", f"{value:,.1f}"}
    if float(value).is_integer():
        out.add(f"{int(value):,}")
    return out


def _in_quotes(value: float, quotes: list[str]) -> bool:
    body = " ".join(quotes)
    return any(re.search(rf"(?<![\d,.]){re.escape(p)}(?![\d])", body) for p in printed(value))


def read_energy_companies(path: Path, rules: RuleSet) -> EnergyCompaniesFile:
    parsed = EnergyCompaniesFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    for field in ("key", "ticker", "sec_cik"):
        values = [v for c in parsed.companies if (v := getattr(c, field)) is not None]
        if len(values) != len(set(values)):
            raise ValueError(f"energy company {field}s must be unique")
    corps = [n for c in parsed.companies for n in c.eia_corporations]
    if len(corps) != len(set(corps)):
        raise ValueError("an EIA corporation is listed under two companies")
    evidence = {e.id: e for e in rules.evidence}
    for c in parsed.companies:
        if c.refining is not None:
            ev = evidence.get(c.refining.evidence)
            if ev is None:
                raise ValueError(f"{c.key}: unknown evidence {c.refining.evidence}")
            for y in c.refining.years:
                for v in (y.throughput, y.margin):
                    if not _in_quotes(v, ev.quotes):
                        raise ValueError(f"{c.key} {y.year}: {v} is not in {ev.id}'s quotes")
        if c.production is not None:
            ev = evidence.get(c.production.evidence)
            if ev is None:
                raise ValueError(f"{c.key}: unknown evidence {c.production.evidence}")
            for p in c.production.years:
                for v in p.crude_kbd:
                    if not _in_quotes(v, ev.quotes):
                        raise ValueError(f"{c.key} {p.year}: {v} is not in {ev.id}'s quotes")
    return parsed


def owned_refineries(
    companies: EnergyCompaniesFile, eia: EiaRefineriesFile
) -> dict[str, dict[tuple[str, str], float]]:
    """company key -> {(source, natural key) of a map refinery: share of its EIA capacity, %}."""
    by_corp = {n: c.key for c in companies.companies for n in c.eia_corporations}
    total: dict[tuple[str, str], float] = defaultdict(float)
    owned: dict[str, dict[tuple[str, str], float]] = defaultdict(lambda: defaultdict(float))
    for r in eia.refineries:
        where = (OSM_SOURCE, r.match) if r.match else (EIA_SOURCE, r.key)
        total[where] += r.capacity_bpcd
        if r.corporation in by_corp:
            owned[by_corp[r.corporation]][where] += r.capacity_bpcd
    return {
        key: {w: round(cap / total[w] * 100, 1) if total[w] else 100.0 for w, cap in sites.items()}
        for key, sites in owned.items()
    }


def _metadata(c: EnergyCompany) -> dict[str, object]:
    meta: dict[str, object] = {
        "sec_cik": c.sec_cik,
        "ticker": c.ticker,
        "exchange": c.exchange,
        "role": c.role,
    }
    if c.refining is not None:
        r = c.refining
        last = r.latest()
        meta["refining"] = {
            "evidence": r.evidence,
            "margin_name": r.margin_name,
            "year": last.year,
            "throughput_bpd": round(r.throughput_bpd(last)),
            "margin_usd_bbl": [round(x, 2) for x in r.margin_range()],
            "margin_years": sorted(y.year for y in r.years),
        }
    if c.production is not None:
        p = c.production
        last_p = p.latest()
        meta["production"] = {
            "evidence": p.evidence,
            "basis": p.basis,
            "year": last_p.year,
            "crude_bpd": round(last_p.total_kbd * 1000),
        }
    return meta


async def load_energy_companies(
    db: AsyncSession, data: EnergyCompaniesFile, eia: EiaRefineriesFile
) -> dict[str, int]:
    countries: dict[str, UUID] = {}
    for code in {c.country for c in data.companies}:
        country = await entity_id_by_external(db, "iso3166_1_alpha2", code)
        if country is None:
            raise RuntimeError(f"Country {code} is not loaded; run 'atlas seed geography' first.")
        countries[code] = country
    ids: dict[str, UUID] = {}
    for c in data.companies:
        ids[c.key] = await upsert_entity(
            db,
            EntityWrite(
                source_id=COMPANY_SOURCE,
                natural_key=f"company:{c.key}",
                type_id="company",
                name=c.name,
                country_id=countries[c.country],
                metadata=_metadata(c),
                aliases=[(c.ticker, "code")] if c.ticker else [],
                external_ids=[
                    *([(TICKER_SCHEME, c.ticker)] if c.ticker else []),
                    *([(SEC_CIK_SCHEME, c.sec_cik)] if c.sec_cik else []),
                ],
            ),
        )
    await db.execute(
        text(
            "DELETE FROM entity_links WHERE source_id = :s AND relation = 'owns' "
            "AND subject_id = ANY(CAST(:c AS uuid[]))"
        ),
        {"s": EIA_SOURCE, "c": [str(i) for i in ids.values()]},
    )
    links = missing = 0
    for key, sites in owned_refineries(data, eia).items():
        for (source, natural_key), share in sites.items():
            refinery = await db.scalar(
                text(
                    "SELECT id FROM entities WHERE source_id = :s AND natural_key = :k "
                    "AND type_id = 'refinery'"
                ),
                {"s": source, "k": natural_key},
            )
            if refinery is None:
                missing += 1  # not on the map here (e.g. outside every country polygon)
                continue
            await db.execute(
                text(
                    "INSERT INTO entity_links (subject_id, object_id, relation, share, path, "
                    "source_id) VALUES (:a, :b, 'owns', :share, :path, :src)"
                ),
                {
                    "a": ids[key],
                    "b": refinery,
                    "share": share,
                    "path": "EIA Refinery Capacity Report: parent corporation",
                    "src": EIA_SOURCE,
                },
            )
            links += 1
    return {"energy_companies": len(ids), "refinery_links": links, "refineries_not_on_map": missing}
