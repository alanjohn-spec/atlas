# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Run the chokepoint-closure engine on the published rule set and the latest Brent price.

Parameters come only from published edges (with evidence, in force today), so the engine can
never use a magnitude the product could not show the citation for."""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.companies_view import CompaniesView
from atlas_core.causal.companies_view import companies as companies_hit
from atlas_core.causal.energy_view import (
    EnergyView,
    StoppedField,
    StoppedRefinery,
    energy_view,
)
from atlas_core.causal.exposure_shares import BLOCKING, KEYS, NODES, exposure
from atlas_core.causal.fertiliser_bill import bills as fertiliser_bills
from atlas_core.causal.freight import freight_step
from atlas_core.causal.gas_price import (
    StoppedTerminal,
    fertiliser_step,
    gas_price_step,
    ttf_checks,
    urea_checks,
)
from atlas_core.causal.place_view import PlaceImpact, PlaceOption, place_impact
from atlas_core.causal.place_view import options as place_options
from atlas_core.causal.scenario import (
    Edges,
    Param,
    ProductShock,
    Range,
    Reserves,
    ScenarioResult,
    Shock,
    Step,
    Stocks,
    Transit,
    run,
)
from atlas_core.causal.scoring import Ranking, ranking
from atlas_core.causal.stocks import StockFit, fit
from atlas_core.causal.substitutes import substitute_steps
from atlas_core.errors import InvalidInputError, NotFoundError
from atlas_core.ontology.export_bans import past_bans
from atlas_core.ontology.ppac_refineries import BARRELS_PER_TONNE


class EvidenceRef(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: str
    title: str
    publisher: str
    url: str
    last_check_ok: bool | None


class CountryHit(BaseModel):
    """One country in an Event -> everywhere list."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    share: float  # of its routed crude imports or exports, 0-1
    crude_mbd: float  # its routed crude imports or exports, million b/d (crude only)
    mt_year: float = 0.0  # its routed imports or exports, million tonnes a year
    usd_m_month: list[float] | None = None  # [p10, p90] US$ million a month


class Everywhere(BaseModel):
    """Event -> everywhere: who is hit and who gains, ranked, from the routed Comtrade flows."""

    model_config = ConfigDict(frozen=True)
    cut_off_importers: list[CountryHit]  # crude that cannot arrive (no sea route)
    delayed_importers: list[CountryHit]  # crude that must detour
    import_bill: list[CountryHit]  # extra cost of all crude imports at the scenario price
    stranded_exporters: list[CountryHit]  # crude that cannot leave
    gaining_exporters: list[CountryHit]  # exports that still sail, at the higher price
    note: str


class Observed(BaseModel):
    """A fact from loaded data shown beside the model, not produced by it."""

    model_config = ConfigDict(frozen=True)
    label: str
    value: str
    source: str


class LngView(BaseModel):
    """LNG in the scenario: physical exposure from routed Comtrade flows, and what was observed.
    The gas price it moves is a step of its own (gas_price.py)."""

    model_config = ConfigDict(frozen=True)
    trapped_mt_year: float  # routed LNG that cannot leave, million tonnes a year
    routed_mt_year: float  # all routed LNG (the importers ATLAS routes)
    cut_off_importers: list[CountryHit]
    delayed_importers: list[CountryHit]
    stranded_exporters: list[CountryHit]
    observed: list[Observed]
    note: str


class ShockTarget(BaseModel):
    """Something a shock can hit, with the size it starts from."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    mbd: float  # its production or capacity, million b/d
    as_of: str  # the month of the production figure, or "capacity (GEM)"


class ScenarioOut(BaseModel):
    model_config = ConfigDict(frozen=True)
    result: ScenarioResult
    base_brent_date: date | None  # None: the caller gave the starting price
    evidence: list[EvidenceRef]
    everywhere: Everywhere | None = None  # None when no routed flows are visible
    lng: LngView | None = None
    companies: CompaniesView | None = None  # fuel-heavy companies' extra fuel bill
    energy: EnergyView | None = None  # refiners' lost margin, producers' extra crude revenue
    place: PlaceImpact | None = None  # Event -> one place, when a place was asked for
    places: list[PlaceOption] = []  # what can be asked for
    producers: list[ShockTarget] = []  # countries a production outage can hit
    pipelines: list[ShockTarget] = []  # the largest oil pipelines an outage can hit
    refineries: list[ShockTarget] = []  # refineries with a capacity (US: EIA, India: PPAC)
    fields: list[ShockTarget] = []  # the largest operating oil fields an outage can hit (GEM)
    lng_terminals: list[ShockTarget] = []  # operating LNG export terminals (GEM), Mt a year
    hurricanes: list[str] = []  # regions a hurricane can hit, by name
    exporters: list[ShockTarget] = []  # countries whose fuel exports a ban can stop
    ranking: Ranking | None = None  # the scoring stage: everyone reached, ranked


PIPELINE_FLOW_SHARE = (0.5, 1.0)  # GEM gives capacity, not flow: an assumption, stated
OPEC_DELIVERED = (0.5, 1.0)  # members do not always adhere (EIA): an assumption, stated


async def producers(db: AsyncSession) -> list[ShockTarget]:
    """Every producing country's latest monthly crude production, million b/d: EIA's rate where
    it has one, otherwise JODI's tonnes at BARRELS_PER_TONNE (as the country map does)."""
    rows = (
        await db.execute(
            text(
                """
                SELECT DISTINCT ON (e.id, x.metric_id) e.id, e.name, x.metric_id,
                       o.period_start, o.value
                  FROM series x JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN entities e ON e.id = x.entity_id AND e.type_id = 'country'
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id IN ('crude_production_monthly_rate', 'crude_production_volume')
                   AND o.value IS NOT NULL
                 ORDER BY e.id, x.metric_id, o.period_start DESC
                """
            )
        )
    ).all()
    found: dict[UUID, ShockTarget] = {}
    for r in rows:
        if r.metric_id == "crude_production_monthly_rate":
            mbd = float(r.value) / 1000
        elif r.id in found:
            continue  # EIA's rate wins
        else:
            days = calendar.monthrange(r.period_start.year, r.period_start.month)[1]
            mbd = float(r.value) * BARRELS_PER_TONNE / days / 1000
        if mbd >= 0.01:
            found[r.id] = ShockTarget(
                id=r.id, name=r.name, mbd=round(mbd, 3), as_of=r.period_start.strftime("%b %Y")
            )
    return sorted(found.values(), key=lambda t: -t.mbd)


MIN_PRODUCER_MBD = 0.25


async def _stopped_terminal(db: AsyncSession, terminal: UUID | None) -> StoppedTerminal | None:
    if terminal is None:
        return None
    hit = next((t for t in await lng_terminals(db, limit=10_000) if t.id == terminal), None)
    if hit is None:
        raise InvalidInputError("ATLAS has no operating export capacity for that terminal.")
    return StoppedTerminal(name=hit.name, capacity_mt=hit.mbd)


async def _stopped_field(db: AsyncSession, field: UUID | None) -> StoppedField | None:
    if field is None:
        return None
    hit = next((t for t in await oil_fields(db, limit=100_000) if t.id == field), None)
    return StoppedField(id=hit.id, name=hit.name, bpd=hit.mbd * 1e6) if hit else None


FIELDS_OFFERED = 100  # the largest operating oil fields by output, for the shock picker


async def oil_fields(db: AsyncSession, limit: int = FIELDS_OFFERED) -> list[ShockTarget]:
    """The largest operating oil fields by their latest liquids output (GEM extraction
    tracker), million b/d, with the year GEM's figure is for."""
    rows = (
        await db.execute(
            text(
                """
                SELECT e.id, e.name, (e.metadata->>'liquids_bpd')::float AS bpd,
                       e.metadata->>'production_year' AS year
                  FROM entities e JOIN sources_visible s ON s.id = e.source_id
                 WHERE e.type_id = 'oil_gas_field' AND e.metadata->>'status' = 'operating'
                   AND (e.metadata->>'liquids_bpd')::float > 0
                 ORDER BY bpd DESC LIMIT :n
                """
            ),
            {"n": limit},
        )
    ).all()
    return [
        ShockTarget(
            id=r.id,
            name=r.name,
            mbd=round(r.bpd / 1e6, 3),
            as_of=f"{int(float(r.year))} output (GEM)" if r.year else "output (GEM)",
        )
        for r in rows
    ]


async def lng_terminals(db: AsyncSession, limit: int = 40) -> list[ShockTarget]:
    """The largest operating LNG export terminals by operating capacity (GEM). `mbd` here is
    million tonnes a year, as `as_of` says."""
    rows = (
        await db.execute(
            text(
                """
                SELECT e.id, e.name, k.name AS country,
                       (e.metadata->>'capacity_mtpa_operating')::float AS mt
                  FROM entities e JOIN sources_visible s ON s.id = e.source_id
                  LEFT JOIN entities k ON k.id = e.country_id
                 WHERE e.type_id = 'lng_terminal' AND e.metadata->>'facility_type' = 'export'
                   AND e.metadata->>'status' = 'operating'
                   AND (e.metadata->>'capacity_mtpa_operating')::float > 0
                 ORDER BY mt DESC LIMIT :n
                """
            ),
            {"n": limit},
        )
    ).all()
    return [
        ShockTarget(
            id=r.id,
            name=f"{r.name}, {r.country}" if r.country else r.name,
            mbd=round(r.mt, 2),
            as_of="Mt a year of capacity (GEM)",
        )
        for r in rows
    ]


async def oil_pipelines(db: AsyncSession, limit: int = 60) -> list[ShockTarget]:
    """The largest operating oil pipelines that start in a producing country (at least
    MIN_PRODUCER_MBD of crude): their outage strands a producer's oil. Pipelines that move
    imported crude inside a consuming country (Rotterdam-Rhine) are left out: their outage
    does not take oil off the world market."""
    producing = {t.id for t in await producers(db) if t.mbd >= MIN_PRODUCER_MBD}
    rows = (
        await db.execute(
            text(
                """
                SELECT e.id, e.name, e.country_id, (e.metadata->>'capacity_bpd')::float AS bpd
                  FROM entities e JOIN sources_visible s ON s.id = e.source_id
                 WHERE e.type_id = 'pipeline' AND NOT s.is_demo
                   AND e.metadata->>'carries' IN ('crude oil', 'NGL')
                   AND e.metadata->>'status' = 'operating'
                   AND (e.metadata->>'capacity_bpd')::float > 0
                 ORDER BY bpd DESC
                """
            )
        )
    ).all()
    return [
        ShockTarget(id=r.id, name=r.name, mbd=round(r.bpd / 1e6, 3), as_of="capacity (GEM)")
        for r in rows
        if r.country_id in producing
    ][:limit]


# Hurricane regions: a point and a radius; every refinery with a capacity inside is stopped.
# The storms named are where each region was hit, for orientation; nothing is fitted to them.
HURRICANES: dict[str, tuple[float, float, float]] = {
    "Houston and Galveston Bay (as Harvey, 2017)": (29.70, -95.10, 90),
    "Port Arthur, Beaumont and Lake Charles (as Rita, 2005)": (30.05, -93.70, 90),
    "Baton Rouge to New Orleans (as Ida, 2021)": (30.15, -90.70, 90),
    "Corpus Christi": (27.80, -97.40, 60),
}


async def refineries(db: AsyncSession) -> list[ShockTarget]:
    rows = (
        await db.execute(
            text(
                """
                SELECT e.id, e.name, c.name AS country,
                       (e.metadata->>'capacity_bpd')::float AS bpd
                  FROM entities e JOIN sources_visible s ON s.id = e.source_id
                  JOIN entities c ON c.id = e.country_id
                 WHERE e.type_id = 'refinery' AND NOT s.is_demo
                   AND e.metadata ? 'capacity_source'
                   AND (e.metadata->>'capacity_bpd')::float > 0
                 ORDER BY bpd DESC
                """
            )
        )
    ).all()
    return [
        ShockTarget(
            id=r.id, name=f"{r.name}, {r.country}", mbd=round(r.bpd / 1e6, 3), as_of="capacity"
        )
        for r in rows
    ]


async def _latest_value(db: AsyncSession, metric: str, entity: UUID | None = None) -> float | None:
    found = await db.scalar(
        text(
            """
            SELECT o.value FROM series x
              JOIN datasets_visible d ON d.id = x.dataset_id
              JOIN data_sources s ON s.id = d.source_id AND NOT s.is_demo
              JOIN observations_current o ON o.series_id = x.id
             WHERE x.metric_id = :m AND o.value IS NOT NULL
               AND (CAST(:e AS uuid) IS NULL OR x.entity_id = CAST(:e AS uuid))
             ORDER BY o.period_start DESC LIMIT 1
            """
        ),
        {"m": metric, "e": entity},
    )
    return float(found) if found is not None else None


async def _utilisation(db: AsyncSession, iso2: str) -> tuple[float, str]:
    """How full a country's refineries run: the US from EIA's weekly utilisation, India from
    PPAC's crude processed against installed capacity (both the latest figure)."""
    if iso2 == "US":
        got = await _latest_value(db, "refinery_utilization")
        if got:
            return got / 100, "EIA weekly utilisation"
    if iso2 == "IN":
        kt = await _latest_value(db, "refinery_crude_processed_volume")
        cap = await db.scalar(
            text(
                "SELECT sum((metadata->>'capacity_kt_y')::float) FROM entities "
                "WHERE type_id = 'refinery' AND metadata ? 'capacity_kt_y'"
            )
        )
        if kt and cap:
            return min(kt * 12 / float(cap), 1.0), "PPAC crude processed / installed capacity"
    raise InvalidInputError("ATLAS has no refinery utilisation for that country.")


async def _product_stocks_days(
    db: AsyncSession, country: UUID, products_mbd: float
) -> float | None:
    """Days the country's product stocks (JODI, latest) would cover `products_mbd` lost."""
    kt = await _latest_value(db, "oil_products_stocks_closing", country)
    if not kt or products_mbd <= 0:
        return None
    return kt * BARRELS_PER_TONNE / 1000 / products_mbd


async def exporters(db: AsyncSession) -> list[ShockTarget]:
    rows = (
        await db.execute(
            text(
                """
                SELECT DISTINCT ON (e.id) e.id, e.name, o.period_start, o.value
                  FROM series x JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN entities e ON e.id = x.entity_id AND e.type_id = 'country'
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = 'oil_products_exports_volume' AND o.value IS NOT NULL
                 ORDER BY e.id, o.period_start DESC
                """
            )
        )
    ).all()
    out = []
    for r in rows:
        days = calendar.monthrange(r.period_start.year, r.period_start.month)[1]
        mbd = float(r.value) * BARRELS_PER_TONNE / days / 1000
        if mbd >= 0.05:
            out.append(
                ShockTarget(
                    id=r.id, name=r.name, mbd=round(mbd, 3), as_of=r.period_start.strftime("%b %Y")
                )
            )
    # Countries JODI has no export figure for, with a cited yearly one (export_bans.yaml).
    have = {t.id for t in out}
    cited = (
        await db.execute(
            text(
                """
                SELECT e.id, e.name, e.metadata->'cited_product_exports' AS x FROM entities e
                 WHERE e.type_id = 'country' AND e.metadata ? 'cited_product_exports'
                """
            )
        )
    ).all()
    for r in cited:
        if r.id in have:
            continue
        mbd = float(r.x["mt"]) * 1e6 * BARRELS_PER_TONNE / 365 / 1e6
        out.append(
            ShockTarget(id=r.id, name=r.name, mbd=round(mbd, 3), as_of=f"{r.x['year']} (cited)")
        )
    return sorted(out, key=lambda t: -t.mbd)


async def _refinery_shock(
    db: AsyncSession, label: str, rows: list[Any], where: str, stopped: list[StoppedRefinery]
) -> ProductShock:
    """Stopped refineries (rows: id, name, iso2, country_id, bpd): products and crude runs lost.
    Each one is added to `stopped`, with how full it ran, for its owner's lost margin."""
    if not rows:
        raise InvalidInputError(f"No refinery with a known capacity in {where}.")
    util, util_source = await _utilisation(db, rows[0].iso2)
    stopped += [StoppedRefinery(id=r.id, name=r.name, bpd=r.bpd, utilisation=util) for r in rows]
    cap = sum(r.bpd for r in rows) / 1e6
    runs = cap * util
    days = await _product_stocks_days(db, rows[0].country_id, runs)
    more = f" and {len(rows) - 4} more" if len(rows) > 4 else ""
    names = ", ".join(r.name for r in rows[:4]) + more
    return ProductShock(
        kind="refinery",
        label=label,
        products_mbd=(runs, runs),
        crude_runs_mbd=(runs, runs),
        sized=(
            f"{len(rows)} refiner{'ies' if len(rows) != 1 else 'y'} ({names}): {cap:.2f} million "
            f"b/d of capacity running {util:.0%} full ({util_source}), so {runs:.2f} million b/d "
            "of crude not run and about as much product not made (a barrel of crude taken as a "
            "barrel of products), for the whole closure: restarts take time."
        ),
        stock_days=days,
    )


REFINERY_SELECT = (
    "SELECT e.id, e.name, (e.metadata->>'capacity_bpd')::float AS bpd, e.country_id, "
    "k.value AS iso2 "
    "FROM entities e JOIN sources_visible s ON s.id = e.source_id "
    "JOIN entity_external_ids k ON k.entity_id = e.country_id AND k.scheme = 'iso3166_1_alpha2' "
    "WHERE e.type_id = 'refinery' AND NOT s.is_demo AND e.metadata ? 'capacity_source' "
    "AND (e.metadata->>'capacity_bpd')::float > 0 "
)


async def _product_shocks(
    db: AsyncSession,
    refinery: UUID | None,
    hurricane: str | None,
    export_ban: UUID | None,
    stopped: list[StoppedRefinery],
) -> list[ProductShock]:
    """The product shocks asked for; the refineries they stop are added to `stopped`."""
    found: list[ProductShock] = []
    if refinery is not None:
        rows = (await db.execute(text(REFINERY_SELECT + "AND e.id = :id"), {"id": refinery})).all()
        name = rows[0].name if rows else "That refinery"
        found.append(
            await _refinery_shock(db, f"{name} outage", list(rows), "that refinery", stopped)
        )
    if hurricane is not None:
        if hurricane not in HURRICANES:
            raise InvalidInputError(f"No hurricane region called {hurricane!r}.")
        lat, lon, km = HURRICANES[hurricane]
        rows = (
            await db.execute(
                text(
                    REFINERY_SELECT + "AND ST_DWithin(e.geom::geography, "
                    "ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :m) ORDER BY bpd DESC"
                ),
                {"lat": lat, "lon": lon, "m": km * 1000},
            )
        ).all()
        found.append(
            await _refinery_shock(
                db,
                f"Hurricane: {hurricane.split(' (')[0]}",
                list(rows),
                f"{km:.0f} km of there",
                stopped,
            )
        )
    if export_ban is not None:
        hit = next((t for t in await exporters(db) if t.id == export_ban), None)
        if hit is None:
            raise InvalidInputError("ATLAS has no fuel export figure for that country.")
        found.append(
            ProductShock(
                kind="export_ban",
                label=f"{hit.name} fuel export ban",
                products_mbd=(hit.mbd, hit.mbd),
                crude_runs_mbd=(0.0, 0.0),
                sized=(
                    f"{hit.name}'s refined product exports, {hit.mbd:.2f} million b/d in "
                    + (
                        f"{hit.as_of.split(',')[0]} (a cited yearly total; JODI has none for it)"
                        if hit.as_of.endswith("cited")
                        else f"{hit.as_of} (JODI)"
                    )
                    + f", at {BARRELS_PER_TONNE} barrels a tonne, kept at "
                    "home. Its refineries keep running, so crude is not affected."
                    + (
                        f" Past bans recorded: {'; '.join(past)}."
                        if (past := await past_bans(db, hit.id))
                        else ""
                    )
                ),
            )
        )
    return found


async def _shocks(
    db: AsyncSession,
    outage: UUID | None,
    outage_share: float,
    pipeline: UUID | None,
    opec_cut_mbd: float | None,
    field: UUID | None = None,
) -> list[Shock]:
    shocks: list[Shock] = []
    if field is not None:
        hit = next((t for t in await oil_fields(db, limit=100_000) if t.id == field), None)
        if hit is None:
            raise InvalidInputError("ATLAS has no output figure for that field.")
        shocks.append(
            Shock(
                kind="outage",
                label=f"{hit.name} outage",
                low_mbd=hit.mbd,
                high_mbd=hit.mbd,
                sized=(
                    f"The field's liquids output, {hit.mbd:.2f} million b/d ({hit.as_of}: oil and "
                    "condensate, Global Energy Monitor). GEM's year differs by field, so this is "
                    "its latest reported output, not this month's."
                ),
            )
        )
    if outage is not None:
        hit = next((t for t in await producers(db) if t.id == outage), None)
        if hit is None:
            raise InvalidInputError("ATLAS has no crude production figure for that country.")
        mbd = hit.mbd * outage_share
        shocks.append(
            Shock(
                kind="outage",
                label=f"{hit.name} production outage ({outage_share:.0%})",
                low_mbd=mbd,
                high_mbd=mbd,
                sized=(
                    f"{outage_share:.0%} of {hit.name}'s crude production, {hit.mbd:.2f} million "
                    f"b/d in {hit.as_of} (EIA international, or JODI tonnes at "
                    f"{BARRELS_PER_TONNE} barrels a tonne)."
                ),
            )
        )
    if pipeline is not None:
        row = (
            await db.execute(
                text(
                    "SELECT e.name, e.metadata->>'carries' AS carries, "
                    "(e.metadata->>'capacity_bpd')::float AS bpd FROM entities e "
                    "JOIN sources_visible s ON s.id = e.source_id "
                    "WHERE e.id = :id AND e.type_id = 'pipeline'"
                ),
                {"id": pipeline},
            )
        ).first()
        if row is None or not row.bpd or row.carries not in ("crude oil", "NGL"):
            raise InvalidInputError(
                "That pipeline has no oil capacity ATLAS can size (gas pipelines wait for a gas "
                "price model)."
            )
        cap = row.bpd / 1e6
        low, high = PIPELINE_FLOW_SHARE
        shocks.append(
            Shock(
                kind="pipeline",
                label=f"{row.name} outage",
                low_mbd=cap * low,
                high_mbd=cap * high,
                sized=(
                    f"Capacity {cap:.2f} million b/d (GEM). Its flow is not published, so ATLAS "
                    f"takes {low:.0%} to {high:.0%} of capacity, and counts all of it as lost: no "
                    "storage or other route is assumed. An upper bound, and an assumption; it "
                    "overstates for lines that also carry imports (LOOP) or have a parallel route."
                ),
            )
        )
    if opec_cut_mbd:
        low, high = OPEC_DELIVERED
        shocks.append(
            Shock(
                kind="opec_cut",
                label=f"OPEC+ cut of {opec_cut_mbd:g} million b/d",
                low_mbd=opec_cut_mbd * low,
                high_mbd=opec_cut_mbd * high,
                sized=(
                    f"The announced cut, delivered {low:.0%} to {high:.0%}: members do not always "
                    "adhere to targets (EIA), and no compliance rate is cited. Spare capacity "
                    "does not replace it: the cut is held back by choice."
                ),
            )
        )
    return shocks


async def _edges(db: AsyncSession) -> Edges:
    rows = (
        await db.execute(
            text(
                "SELECT e.id, e.params, array_agg(x.evidence_id ORDER BY x.evidence_id) AS ev "
                "FROM causal_edges_published e JOIN causal_edge_evidence x ON x.edge_id = e.id "
                "GROUP BY e.id, e.params"
            )
        )
    ).all()
    params: dict[str, dict[str, Param]] = {}
    for r in rows:
        raw: dict[str, Any] = r.params or {}
        params[r.id] = {k: Param.model_validate(v) for k, v in raw.items()}
    return Edges(params=params, evidence={r.id: list(r.ev) for r in rows})


# Chokepoint key (data/routes/chokepoints.yaml) -> causal node id.
TOP = 10
MIN_KT = 500.0  # flows under 0.5 Mt a year are too small for a headline share
EVERYWHERE_NOTE = (
    "From UN Comtrade crude flows routed between each side's busiest tanker ports (the 12 months "
    "before the 2026 Hormuz closure), for the {n} importers ATLAS routes; exporters are seen "
    "only through those importers. Shares are of routed crude; a country's other supply, "
    "products and LNG are not included. Money is crude volume times the scenario's price rise "
    "(10th-90th percentile), before any change in what is bought."
)
BBL_PER_T = 7.33  # crude oil, approximate (units.yaml)


def _mbd(kt_a_year: float) -> float:
    return kt_a_year * 1000 * BBL_PER_T / 365 / 1e6


async def _transit(db: AsyncSession) -> dict[str, Transit]:
    """Closure effects for the transit chokepoints, from route_closures (visible only)."""
    rows = (
        await db.execute(
            text(
                "SELECT r.* FROM route_closures r JOIN sources_visible s ON s.id = r.source_id "
                "WHERE r.passage = ANY(:p) AND r.commodity = 'crude'"
            ),
            {"p": list(NODES)},
        )
    ).all()
    return {
        NODES[r.passage]: Transit(
            flow_mbd=_mbd(r.crude_kt),
            rerouted_mbd=_mbd(r.rerouted_kt),
            blocked_mbd=_mbd(r.blocked_kt),
            added_days=float(r.added_days),
            importers=int(r.importers),
        )
        for r in rows
    }


async def _everywhere(
    db: AsyncSession,
    closed: list[str],
    base: float,
    rise: tuple[float, float],
    share: float,
    commodity: str = "crude",
) -> Everywhere | None:
    ex = await exposure(db, closed, share, commodity)
    if ex is None:
        return None
    names, total, cut, delayed, importers = ex.names, ex.total, ex.cut, ex.delayed, ex.importers

    def mbd(kt: float) -> float:
        return _mbd(kt)

    def usd(kt: float) -> list[float]:
        barrels_month = kt * 1000 * BBL_PER_T / 12
        return [
            round(barrels_month * base * rise[0] / 100 / 1e6, 1),
            round(barrels_month * base * rise[1] / 100 / 1e6, 1),
        ]

    def hits(
        side: str, values: dict[tuple[UUID, str], float], money: bool = False
    ) -> list[CountryHit]:
        out = [
            CountryHit(
                id=k[0],
                name=names[k],
                share=round(v, 3),
                crude_mbd=round(mbd(total.get(k, 0.0)), 2),
                mt_year=round(total.get(k, 0.0) / 1000, 1),
                usd_m_month=usd(total.get(k, 0.0) * v) if money else None,
            )
            for k, v in values.items()
            if k[1] == side and v > 0.005 and total.get(k, 0.0) >= MIN_KT
        ]
        return sorted(out, key=lambda h: -(h.share * h.crude_mbd))[:TOP]

    bill = sorted(
        (
            CountryHit(
                id=k[0],
                name=names[k],
                share=1.0,
                crude_mbd=round(mbd(t), 2),
                mt_year=round(t / 1000, 1),
                usd_m_month=usd(t),
            )
            for k, t in total.items()
            if k[1] == "import"
        ),
        key=lambda h: -h.crude_mbd,
    )[:TOP]
    gaining = {
        k: 1.0 - cut.get(k, 0.0) for k in total if k[1] == "export" and cut.get(k, 0.0) < 0.995
    }
    return Everywhere(
        cut_off_importers=hits("import", cut),
        delayed_importers=hits("import", delayed),
        import_bill=bill,
        stranded_exporters=hits("export", cut),
        gaining_exporters=hits("export", gaining, money=True),
        note=EVERYWHERE_NOTE.format(n=importers),
    )


LNG_NOTE = (
    "LNG flows from UN Comtrade (HS 271111), routed for an LNG carrier between each side's "
    "busiest tanker ports, for the {n} importers ATLAS routes. The gas price it moves is a step "
    "beside the crude price (TTF and JKM, operator only: the market is Energy Institute data). "
    "What happened in 2026 is shown beside it."
)


async def _observed_gas(db: AsyncSession) -> list[Observed]:
    """Europe's gas price and storage in the 2026 closure, from loaded series (operator-only)."""
    out: list[Observed] = []
    ttf = (
        await db.execute(
            text(
                """
                SELECT avg(o.value) FILTER (WHERE o.period_start BETWEEN '2026-02-01'
                         AND '2026-02-28') AS feb,
                       avg(o.value) FILTER (WHERE o.period_start BETWEEN '2026-04-01'
                         AND '2026-04-30') AS apr
                  FROM series x JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = 'european_gas_futures_price'
                """
            )
        )
    ).first()
    if ttf is not None and ttf.feb and ttf.apr:
        out.append(
            Observed(
                label="Europe's gas price (TTF), February to April 2026",
                value=(
                    f"€{ttf.feb:.0f} to €{ttf.apr:.0f}/MWh ({(ttf.apr / ttf.feb - 1) * 100:+.0f}%)"
                ),
                source="Dutch TTF front-month futures (Yahoo Finance, personal use)",
            )
        )
    storage = (
        await db.execute(
            text(
                """
                WITH eu AS (
                  SELECT o.period_start AS d, o.value FROM series x
                    JOIN datasets_visible ds ON ds.id = x.dataset_id
                    JOIN observations_current o ON o.series_id = x.id
                   WHERE x.source_key = 'EU.full' AND x.metric_id = 'gas_storage_full'
                )
                SELECT now_.d, now_.value AS now_v, ago.value AS ago_v
                  FROM eu now_ JOIN eu ago ON ago.d = (now_.d - interval '1 year')::date
                 ORDER BY now_.d DESC LIMIT 1
                """
            )
        )
    ).first()
    if storage is not None:
        out.append(
            Observed(
                label=f"EU gas storage on {storage.d:%d %b %Y}",
                value=f"{storage.now_v:.1f}% full, against {storage.ago_v:.1f}% a year earlier",
                source="GIE AGSI+ (personal use)",
            )
        )
    return out


async def _lng(db: AsyncSession, closed: list[str], share: float) -> LngView | None:
    view = await _everywhere(db, closed, 0.0, (0.0, 0.0), share, commodity="lng")
    if view is None:
        return None
    blocking = [KEYS[c] for c in closed if c in BLOCKING]
    row = (
        await db.execute(
            text(
                """
                SELECT coalesce(sum(r.crude_kt) FILTER (WHERE r.passage = 'total'
                         AND r.side = 'export'), 0) AS routed,
                       coalesce(sum(r.crude_kt) FILTER (WHERE r.passage = ANY(:b)
                         AND r.side = 'export'), 0) AS trapped,
                       count(DISTINCT r.country_id) FILTER (WHERE r.side = 'import') AS importers
                  FROM route_exposure r JOIN sources_visible s ON s.id = r.source_id
                 WHERE r.commodity = 'lng'
                """
            ),
            {"b": blocking},
        )
    ).one()
    return LngView(
        trapped_mt_year=round(float(row.trapped) * share / 1000, 1),
        routed_mt_year=round(float(row.routed) / 1000, 1),
        cut_off_importers=view.cut_off_importers,
        delayed_importers=view.delayed_importers,
        stranded_exporters=view.stranded_exporters,
        observed=await _observed_gas(db),
        note=LNG_NOTE.format(n=row.importers),
    )


async def _month_brent(db: AsyncSession, month: date) -> float:
    value = await db.scalar(
        text(
            """
            SELECT avg(o.value) FROM series x
              JOIN datasets_visible d ON d.id = x.dataset_id
              JOIN data_sources s ON s.id = d.source_id AND NOT s.is_demo
              JOIN entity_external_ids k ON k.entity_id = x.entity_id
                   AND k.scheme = 'atlas_commodity' AND k.value = 'brent'
              JOIN observations_current o ON o.series_id = x.id
             WHERE x.metric_id = 'crude_spot_price'
               AND date_trunc('month', o.period_start) = date_trunc('month', CAST(:m AS date))
            """
        ),
        {"m": month},
    )
    if value is None:
        raise NotFoundError(f"No Brent price is loaded for {month:%B %Y}.")
    return float(value)


async def stock_history(
    db: AsyncSession,
) -> tuple[dict[date, float], dict[date, float], dict[date, float]]:
    """(OECD commercial stocks, monthly mean Brent, world net withdrawals), all loaded history."""
    rows = (
        await db.execute(
            text(
                """
                SELECT x.metric_id, o.period_start AS p, o.value AS v FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN data_sources s ON s.id = d.source_id AND NOT s.is_demo
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.dataset_id = 'eia_steo_oil_stocks' AND o.value IS NOT NULL
                UNION ALL
                SELECT 'brent', date_trunc('month', o.period_start)::date, avg(o.value)
                  FROM series x JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN data_sources s ON s.id = d.source_id AND NOT s.is_demo
                  JOIN entity_external_ids k ON k.entity_id = x.entity_id
                       AND k.scheme = 'atlas_commodity' AND k.value = 'brent'
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = 'crude_spot_price' AND o.value IS NOT NULL
                 GROUP BY 2
                """
            )
        )
    ).all()
    out: dict[str, dict[date, float]] = {
        "oil_stocks_commercial": {},
        "brent": {},
        "oil_stock_withdrawals": {},
    }
    for r in rows:
        out.setdefault(r.metric_id, {})[r.p] = float(r.v)
    return out["oil_stocks_commercial"], out["brent"], out["oil_stock_withdrawals"]


_FITS: dict[tuple[int, int, float], StockFit | None] = {}


def fit_stocks(
    oecd: dict[date, float], brent: dict[date, float], withdrawals: dict[date, float]
) -> StockFit | None:
    """The stock fit, computed once per loaded history (the bootstrap takes a moment)."""
    key = (len(oecd), len(brent), round(sum(oecd.values()) + sum(brent.values()), 3))
    if key not in _FITS:
        _FITS[key] = fit(oecd, brent, withdrawals)
    return _FITS[key]


def stocks_for(found: StockFit | None, observed_oecd_draw_mb: float | None = None) -> Stocks | None:
    if found is None:
        return None
    return Stocks(
        beta=(found.beta[0], found.beta[2]),
        oecd_share=found.oecd_share,
        fit_note=(
            f"Brent {found.beta[0] * 100:.0f}-{found.beta[2] * 100:.0f}% higher per 100 million "
            f"barrels below normal (six-month changes, {found.period}, n {found.n}, r {found.r}); "
            f"{found.oecd_share[0]:.0%}-{found.oecd_share[1]:.0%} of a world draw shows in OECD "
            "commercial stocks"
        ),
        observed_oecd_draw_mb=observed_oecd_draw_mb,
    )


EXPORT_DUTY = (
    "India has charged a duty on diesel exports since 27 March 2026, reviewed every fortnight "
    "against world prices, so that refiners keep diesel at home (Rs {first:.1f} a litre at the "
    "start, Rs {peak:.1f} at the peak on {peak_on:%d %b}). A world shortage pulls Indian diesel "
    "abroad less while it lasts: a gate on India's product exports, not a price ATLAS models."
)


OMC_STEP = (
    "{names} sell most of India's petrol and diesel. While the pump price is held, the crude "
    "rise on what they sell stays with them: their own sales x the rise a tonne x the share not "
    "passed on (0 to 70%, from the pass-through above). The low end assumes the rise is passed "
    "on; the high end that it is held as in 2020-22. Before any tax cut, which moves part of it "
    "to the budget, and before their own refining gain. The range ends are paired, not "
    "percentiles: the middle is their midpoint."
)


async def export_duty_step(db: AsyncSession) -> Step | None:
    """India's diesel export duty in force (PPAC), as a gate step; None without the data."""
    rows = (
        await db.execute(
            text(
                """
                SELECT o.period_start AS d, o.value AS v FROM series x
                  JOIN datasets_visible ds ON ds.id = x.dataset_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.dataset_id = 'ppac_export_duty' AND x.source_key = 'diesel'
                   AND o.period_start >= DATE '2026-03-27'
                 ORDER BY o.period_start
                """
            )
        )
    ).all()
    if not rows:
        return None
    latest = rows[-1]
    peak = max(rows, key=lambda r: r.v)
    v = float(latest.v)
    if v <= 0:
        return None  # no duty in force: no export gate
    return Step(
        stage="exposure",
        place="India and Kerala",
        node="india_fuel_export_duty",
        label=f"India's duty on diesel exports, in force since {latest.d:%d %b %Y}",
        value=Range(p10=v, p50=v, p90=v, unit="rupees per litre"),
        direction="up",
        edges=["crude-to-india-export-duty", "india-export-duty-to-product-exports"],
        evidence=["air-export-duty-2026-03", "ppac-export-duty"],
        explanation=EXPORT_DUTY.format(first=float(rows[0].v), peak=float(peak.v), peak_on=peak.d),
    )


async def _latest_spare_month(db: AsyncSession) -> date | None:
    found: date | None = await db.scalar(
        text(
            "SELECT max(o.period_start) FROM series x "
            "JOIN datasets_visible d ON d.id = x.dataset_id "
            "JOIN observations_current o ON o.series_id = x.id "
            "WHERE x.metric_id = 'opec_spare_capacity'"
        )
    )
    return found


async def _latest_brent(db: AsyncSession) -> tuple[float, date | None]:
    """The latest real Brent spot price (never DEMO: a scenario must start from real data)."""
    row = (
        await db.execute(
            text(
                """
                SELECT o.value, o.period_start FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN data_sources s ON s.id = d.source_id AND NOT s.is_demo
                  JOIN entities c ON c.id = x.entity_id
                  JOIN entity_external_ids k ON k.entity_id = c.id
                       AND k.scheme = 'atlas_commodity' AND k.value = 'brent'
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = 'crude_spot_price' AND o.value IS NOT NULL
                 ORDER BY o.period_start DESC LIMIT 1
                """
            )
        )
    ).first()
    if row is None:
        raise NotFoundError("No Brent price is loaded, so there is nothing to start from.")
    return float(row.value), row.period_start


async def _spr_level(db: AsyncSession) -> float:
    """The US SPR's latest weekly stock, million barrels (EIA)."""
    found = await db.scalar(
        text(
            "SELECT o.value FROM series x JOIN datasets_visible d ON d.id = x.dataset_id "
            "JOIN observations_current o ON o.series_id = x.id "
            "WHERE x.metric_id = 'crude_stocks_spr' AND o.value IS NOT NULL "
            "ORDER BY o.period_start DESC LIMIT 1"
        )
    )
    if found is None:
        raise InvalidInputError("No US SPR stock is loaded, so it cannot be released.")
    return float(found) / 1000  # thousand barrels -> million


async def scenario(
    db: AsyncSession,
    *,
    closed: list[str],
    closure_share: float,
    base_brent_usd: float | None,
    observed_loss_mbd: float | None,
    months: float = 1.0,
    start_month: date | None = None,
    place: UUID | None = None,
    release: list[str] | None = None,
    outage: UUID | None = None,
    outage_share: float = 1.0,
    pipeline: UUID | None = None,
    field: UUID | None = None,
    lng_terminal: UUID | None = None,
    opec_cut_mbd: float | None = None,
    refinery: UUID | None = None,
    hurricane: str | None = None,
    export_ban: UUID | None = None,
    group: str | None = None,
) -> ScenarioOut:
    """`start_month`: start from that month's Brent average and OPEC spare capacity (e.g.
    February 2026, before the Hormuz closure); otherwise the latest of each, or `base_brent_usd`."""
    from atlas_core.causal.replays import spare_in  # replays imports this module

    edges = await _edges(db)
    if start_month is not None:
        brent, as_of = await _month_brent(db, start_month), start_month
        spare_month = start_month
    elif base_brent_usd:
        brent, as_of, spare_month = base_brent_usd, None, None
    else:
        brent, as_of = await _latest_brent(db)
        spare_month = await _latest_spare_month(db)
    spare = await spare_in(db, spare_month) if spare_month else (0.0, 0.0)
    oecd, monthly_brent, withdrawals = await stock_history(db)
    if lng_terminal is not None and not (
        closed or outage or pipeline or field or opec_cut_mbd or refinery or hurricane or export_ban
    ):
        # An LNG terminal moves no crude: run the crude engine on a measured loss of zero, so its
        # steps say so, and let the gas and fertiliser steps carry the shock.
        observed_loss_mbd = observed_loss_mbd if observed_loss_mbd is not None else 0.0
    stopped: list[StoppedRefinery] = []
    products = await _product_shocks(db, refinery, hurricane, export_ban, stopped)
    try:
        result = run(
            edges,
            closed=closed,
            closure_share=closure_share,
            base_brent_usd=brent,
            observed_loss_mbd=observed_loss_mbd,
            months=months,
            transit=await _transit(db),
            spare_mbd=spare[0],
            spare_behind_hormuz_mbd=spare[1],
            stocks=stocks_for(fit_stocks(oecd, monthly_brent, withdrawals)),
            shocks=await _shocks(db, outage, outage_share, pipeline, opec_cut_mbd, field),
            products=products,
            reserves=Reserves(
                us_spr_mb=await _spr_level(db) if "us_spr" in (release or []) else None,
                india="india_spr" in (release or []),
            ),
        )
    except ValueError as exc:
        raise InvalidInputError(str(exc)) from exc
    duty = await export_duty_step(db)
    if duty is not None:
        # After India's diesel price: the export gate sits beside the pump-price gate.
        at = next(
            (i + 1 for i, st in enumerate(result.steps) if st.node == "india_diesel_price"),
            len(result.steps),
        )
        result = result.model_copy(update={"steps": [*result.steps[:at], duty, *result.steps[at:]]})

    price = next(st.value for st in result.steps if st.node == "crude_benchmarks")
    everywhere = (
        await _everywhere(db, closed, brent, (price.p10, price.p90), closure_share)
        if price is not None
        else None
    )
    companies_out = await companies_hit(db, (price.p10, price.p90)) if price is not None else None
    passed = edges.get("crude-to-india-diesel", "pass_through")
    energy = await energy_view(
        db,
        stopped,
        brent,
        (price.p10, price.p90) if price is not None else None,
        (passed.low, passed.high),
        await _stopped_field(db, field),
    )
    lng_view = await _lng(db, closed, closure_share)
    found_gas = (
        await gas_price_step(
            db,
            edges,
            lng_view.trapped_mt_year if lng_view else 0.0,
            lng_view.routed_mt_year if lng_view else 0.0,
            await _stopped_terminal(db, lng_terminal),
        )
        if lng_view is not None or lng_terminal is not None
        else None
    )
    if found_gas is not None:
        gas, gas_draws = found_gas
        fert = fertiliser_step(edges, gas_draws)
        if lng_view is not None and closed == ["hormuz"] and closure_share == 1:
            ttf = "Engine range against Dutch TTF front-month futures (Yahoo Finance, personal use)"
            urea = "Engine range against the World Bank Pink Sheet urea price"
            checks = [Observed(label=a, value=b, source=ttf) for a, b in await ttf_checks(db, gas)]
            checks += [
                Observed(label=a, value=b, source=urea) for a, b in await urea_checks(db, fert)
            ]
            lng_view = lng_view.model_copy(update={"observed": [*lng_view.observed, *checks]})
        at = next(  # beside the crude price, in the world steps
            (i + 1 for i, st in enumerate(result.steps) if st.node == "crude_benchmarks"),
            len(result.steps),
        )
        result = result.model_copy(
            update={"steps": [*result.steps[:at], gas, fert, *result.steps[at:]]}
        )
    crude_step = next((s for s in result.steps if s.node == "crude_benchmarks"), None)
    gas_step = next((s for s in result.steps if s.node == "lng_gas_price"), None)
    subs = substitute_steps(
        edges, crude_step.value.p50 if crude_step and crude_step.value else None, gas_step
    )
    if subs:  # after the world's market steps
        at = max(
            (i + 1 for i, st in enumerate(result.steps) if st.place == "World"),
            default=len(result.steps),
        )
        result = result.model_copy(
            update={"steps": [*result.steps[:at], *subs, *result.steps[at:]]}
        )
    tankers = await freight_step(db, edges, closed, closure_share)
    if tankers is not None:  # the last physical world step, before the crude price
        at = next(
            (i for i, st in enumerate(result.steps) if st.node == "crude_benchmarks"),
            len(result.steps),
        )
        result = result.model_copy(
            update={"steps": [*result.steps[:at], tankers, *result.steps[at:]]}
        )
    omcs = [h for h in (energy.hits if energy else []) if h.edge == "india-gate-to-omcs"]
    if omcs and all(h.usd_m_month and h.usd_m_month[1] > 0 for h in omcs):
        lo = sum(h.usd_m_month[0] for h in omcs if h.usd_m_month)
        hi = sum(h.usd_m_month[1] for h in omcs if h.usd_m_month)
        at = max(
            (
                i + 1
                for i, st in enumerate(result.steps)
                if st.place == "India and Kerala" and st.stage == "exposure"
            ),
            default=len(result.steps),
        )
        step = Step(
            stage="exposure",
            place="India and Kerala",
            node="india_omcs",
            label="India's oil marketing companies: crude rise held off the pump",
            value=Range(
                p10=round(lo, 1),
                p50=round((lo + hi) / 2, 1),
                p90=round(hi, 1),
                unit="US$ million a month",
            ),
            direction="up",
            edges=["india-gate-to-omcs"],
            evidence=sorted(
                {e for h in omcs if h.evidence for e in [h.evidence]} | {"bpcl-ar-2025-26"}
            ),
            explanation=OMC_STEP.format(
                names=", ".join(h.name.split(" Corporation")[0] for h in omcs)
            ),
        )
        result = result.model_copy(update={"steps": [*result.steps[:at], step, *result.steps[at:]]})
    crude = await exposure(db, closed, closure_share, "crude")
    stranded_share = (
        {k[0]: v for k, v in crude.cut.items() if k[1] == "export" and v > 0.005}
        if crude is not None
        else {}
    )
    fert_step = next((s for s in result.steps if s.node == "nitrogen_fertiliser_price"), None)
    fert_bills = (
        await fertiliser_bills(db, as_of, (fert_step.value.p10, fert_step.value.p90))
        if fert_step is not None and fert_step.value is not None
        else []
    )
    ranked = None
    if price is not None:
        cut_off = (
            {k[0]: v for k, v in crude.cut.items() if k[1] == "import"} if crude is not None else {}
        )
        gainers = [
            (h.id, h.name, h.usd_m_month)
            for h in (everywhere.gaining_exporters if everywhere else [])
            if h.usd_m_month
        ]
        ranked = await ranking(
            db,
            base_brent=brent,
            rise_pct=(price.p10, price.p90),
            cut_off=cut_off,
            gainers=gainers,
            stranded=[
                (k[0], crude.names[k], v, crude.total.get(k, 0.0))
                for k, v in crude.cut.items()
                if k[1] == "export" and v > 0.005
            ]
            if crude is not None
            else [],
            companies=companies_out,
            energy=energy,
            fertiliser=fert_bills,
        )
    cited = sorted(
        {e for s in result.steps for e in s.evidence}
        | {h.evidence for h in (energy.hits if energy else []) if h.evidence}
    )
    rows = (
        await db.execute(
            text(
                "SELECT id, title, publisher, url, last_check_ok FROM causal_evidence "
                "WHERE id = ANY(:ids) ORDER BY id"
            ),
            {"ids": cited},
        )
    ).all()
    return ScenarioOut(
        result=result,
        ranking=ranked,
        everywhere=everywhere,
        lng=lng_view,
        companies=companies_out,
        energy=energy,
        place=(
            await place_impact(
                db,
                place,
                closed=closed,
                share=closure_share,
                result=result,
                companies=companies_out,
                stranded=stranded_share,
                group=group,
                energy=energy,
                fertiliser=fert_bills,
            )
            if place
            else None
        ),
        places=await place_options(db, companies_out),
        producers=await producers(db),
        pipelines=await oil_pipelines(db),
        fields=await oil_fields(db),
        lng_terminals=await lng_terminals(db),
        refineries=await refineries(db),
        hurricanes=list(HURRICANES),
        exporters=await exporters(db),
        base_brent_date=as_of,
        evidence=[
            EvidenceRef(
                id=r.id,
                title=r.title,
                publisher=r.publisher,
                url=r.url,
                last_check_ok=r.last_check_ok,
            )
            for r in rows
        ],
    )
