# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Refiners and producers (completion plan, phase D) from data/companies/energy_companies.yaml.

Each company's operating figures (refinery throughput and margin per barrel, crude production)
are copied from its 10-K, and each figure must appear, as printed, in a quote of the evidence
item it names in the curated rule set: a figure that is not in its quote is a load error, so a
typo cannot reach a scenario. `atlas causal verify` re-reads those quotes from the filings.

India's oil marketing companies (plan D10c) carry their petrol and diesel sales and their
revenue in rupees crore, from their own reports, checked against the quotes the same way;
Indian reports group digits in lakhs and crores (8,86,224), so both groupings are matched.

Ownership (plan D10d): a company owns the map refineries whose parent corporation in EIA's
Refinery Capacity Report it lists in `eia_corporations` (the share is its EIA capacity at that
map refinery over the refinery's total, so a plant with sites under two parents is split), and
the Indian refineries whose PPAC name starts with one of its `ppac_operators` ("IOC, Panipat").
Links carry the EIA or PPAC source, so they show wherever that source does. Pipelines: the
company takes the holdings of the Global Energy Monitor owners listed in `gem_entities` (the
same share and ownership path, under GEM's source), so its place lists its pipelines and the
GEM duplicate is not offered beside it. `atlas seed owners` rebuilds GEM's links, so it puts
these back at the end."""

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
from atlas_core.ontology.gem_pipelines import GEM_SOURCE
from atlas_core.ontology.osm_refineries import OSM_SOURCE
from atlas_core.ontology.ppac_refineries import PpacCapacityFile

PPAC_SOURCE = "ppac"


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


class Marketing(_Strict):
    """Petrol and diesel sold at home in a financial year, million tonnes: each, or combined
    when the report gives only the total."""

    evidence: str
    fy: str = Field(pattern=r"^\d{4}-\d{2}$")  # Indian financial year, e.g. 2025-26
    petrol_mmt: float | None = Field(default=None, gt=0)
    diesel_mmt: float | None = Field(default=None, gt=0)
    petrol_diesel_mmt: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _one_way(self) -> Marketing:
        parts = [self.petrol_mmt is not None, self.diesel_mmt is not None]
        combined = self.petrol_diesel_mmt is not None
        if not (all(parts) and not combined) and not (not any(parts) and combined):
            raise ValueError("give petrol_mmt and diesel_mmt, or petrol_diesel_mmt alone")
        return self

    @property
    def total_mmt(self) -> float:
        if self.petrol_diesel_mmt is not None:
            return self.petrol_diesel_mmt
        return (self.petrol_mmt or 0.0) + (self.diesel_mmt or 0.0)

    def figures(self) -> list[float]:
        return [v for v in (self.petrol_mmt, self.diesel_mmt, self.petrol_diesel_mmt) if v]


class Revenue(_Strict):
    """Revenue from operations in a local currency, for a company that files no XBRL."""

    evidence: str
    fy: str = Field(pattern=r"^\d{4}-\d{2}$")
    inr_crore: float = Field(gt=0)


class EnergyCompany(_Strict):
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    name: str
    country: str = Field(pattern=r"^[A-Z]{2}$")
    ticker: str | None = None
    exchange: str | None = None
    sec_cik: str | None = Field(default=None, pattern=r"^\d{10}$")
    role: Literal["refiner", "producer", "integrated", "oil_marketing"]
    eia_corporations: list[str] = Field(default_factory=list)
    ppac_operators: list[str] = Field(default_factory=list)
    gem_entities: list[str] = Field(default_factory=list, max_length=5)
    refining: Refining | None = None
    production: Production | None = None
    marketing: Marketing | None = None
    revenue: Revenue | None = None

    @model_validator(mode="after")
    def _has_figures(self) -> EnergyCompany:
        if self.refining is None and self.production is None and self.marketing is None:
            raise ValueError(f"{self.key}: a company needs refining, production or sales figures")
        for part in (self.refining, self.production):
            if part is not None and len({y.year for y in part.years}) != len(part.years):
                raise ValueError(f"{self.key}: a year is listed twice")
        return self


class EnergyCompaniesFile(_Strict):
    companies: list[EnergyCompany]


def _lakh(n: int) -> str:
    """Indian digit grouping: 886224 -> 8,86,224 (thousands, then pairs)."""
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    pairs: list[str] = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([head, *pairs, tail])


def printed(value: float) -> set[str]:
    """The ways a filing prints a number: 2989 -> 2,989; 832.9 -> 832.9; 16.0 -> 16.00;
    886224 -> 8,86,224 (an Indian report)."""
    out = {f"{value:,.2f}", f"{value:,.1f}"}
    if float(value).is_integer():
        out |= {f"{int(value):,}", _lakh(int(value))}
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
    for field in ("eia_corporations", "ppac_operators", "gem_entities"):
        names = [n for c in parsed.companies for n in getattr(c, field)]
        if len(names) != len(set(names)):
            raise ValueError(f"a name in {field} is listed under two companies")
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
        checks: list[tuple[str, str, list[float]]] = []
        if c.marketing is not None:
            checks.append(("sales", c.marketing.evidence, c.marketing.figures()))
        if c.revenue is not None:
            checks.append(("revenue", c.revenue.evidence, [c.revenue.inr_crore]))
        for label, ev_id, values in checks:
            ev = evidence.get(ev_id)
            if ev is None:
                raise ValueError(f"{c.key}: unknown evidence {ev_id}")
            for v in values:
                if not _in_quotes(v, ev.quotes):
                    raise ValueError(f"{c.key} {label}: {v} is not in {ev.id}'s quotes")
    return parsed


def owned_refineries(
    companies: EnergyCompaniesFile, eia: EiaRefineriesFile
) -> dict[str, dict[tuple[str, str], float]]:
    """company key -> {(entity source, natural key) of a map refinery: share of its EIA
    capacity, %}."""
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


def ppac_owned(
    companies: EnergyCompaniesFile, ppac: PpacCapacityFile
) -> dict[str, list[tuple[str, str]]]:
    """company key -> (entity source, natural key) of the Indian refineries (PPAC) it operates,
    by the operator prefix of PPAC's name; refineries with no capacity yet are left out."""
    by_prefix = {n: c.key for c in companies.companies for n in c.ppac_operators}
    found: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for r in ppac.refineries:
        prefix = r.ppac_name.split(",", 1)[0].strip()
        if prefix in by_prefix and r.capacity_kt_y > 0:
            found[by_prefix[prefix]].append((r.source, r.key))
    return dict(found)


def _metadata(c: EnergyCompany) -> dict[str, object]:
    meta: dict[str, object] = {
        "sec_cik": c.sec_cik,
        "ticker": c.ticker,
        "exchange": c.exchange,
        "role": c.role,
        "gem_entities": c.gem_entities,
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
    if c.marketing is not None:
        m = c.marketing
        meta["marketing"] = {
            "evidence": m.evidence,
            "fy": m.fy,
            "petrol_diesel_mt": round(m.total_mmt * 1e6),
            "split": m.petrol_diesel_mmt is None,
        }
    if c.revenue is not None:
        meta["revenue"] = {
            "evidence": c.revenue.evidence,
            "fy": c.revenue.fy,
            "inr_crore": c.revenue.inr_crore,
        }
    return meta


async def load_energy_companies(
    db: AsyncSession,
    data: EnergyCompaniesFile,
    eia: EiaRefineriesFile,
    ppac: PpacCapacityFile | None = None,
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
            "DELETE FROM entity_links WHERE source_id = ANY(:s) AND relation = 'owns' "
            "AND subject_id = ANY(CAST(:c AS uuid[]))"
        ),
        {"s": [EIA_SOURCE, PPAC_SOURCE], "c": [str(i) for i in ids.values()]},
    )
    sites_by: list[tuple[str, tuple[str, str], float, str]] = [
        (key, where, share, EIA_SOURCE)
        for key, sites in owned_refineries(data, eia).items()
        for where, share in sites.items()
    ]
    for key, wheres in (ppac_owned(data, ppac) if ppac is not None else {}).items():
        sites_by += [(key, where, 100.0, PPAC_SOURCE) for where in wheres]
    links = missing = 0
    for key, (source, natural_key), share, link_source in sites_by:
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
                "path": "PPAC installed refinery capacity: operator"
                if link_source == PPAC_SOURCE
                else "EIA Refinery Capacity Report: parent corporation",
                "src": link_source,
            },
        )
        links += 1
    pipes = await _copy_gem_holdings(db, data, ids)
    return {
        "energy_companies": len(ids),
        "refinery_links": links,
        "refineries_not_on_map": missing,
        "pipeline_links_from_gem": pipes,
    }


async def _copy_gem_holdings(
    db: AsyncSession, data: EnergyCompaniesFile, ids: dict[str, UUID]
) -> int:
    """Give each company the pipeline holdings of its GEM owner ids (largest share wins when two
    of its ids hold the same pipeline)."""
    await db.execute(
        text(
            "DELETE FROM entity_links WHERE source_id = :s AND subject_id = ANY(CAST(:c AS uuid[]))"
        ),
        {"s": GEM_SOURCE, "c": [str(i) for i in ids.values()]},
    )
    copied = 0
    for c in data.companies:
        if not c.gem_entities:
            continue
        row = await db.execute(
            text(
                """
                INSERT INTO entity_links (subject_id, object_id, relation, share, path, source_id)
                SELECT DISTINCT ON (l.object_id) :me, l.object_id, 'owns', l.share,
                       'GEM ownership (as ' || g.name || '): ' || coalesce(l.path, ''), l.source_id
                  FROM entity_links l
                  JOIN entities g ON g.id = l.subject_id
                  JOIN entity_external_ids x ON x.entity_id = g.id AND x.scheme = 'gem_entity'
                 WHERE x.value = ANY(:gem) AND l.relation = 'owns' AND l.source_id = :s
                 ORDER BY l.object_id, l.share DESC NULLS LAST
                """
            ),
            {"me": ids[c.key], "gem": c.gem_entities, "s": GEM_SOURCE},
        )
        copied += row.rowcount or 0  # type: ignore[attr-defined]
    return copied
