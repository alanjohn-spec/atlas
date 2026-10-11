# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The scoring stage (completion plan C8): one ranked list of every endpoint a scenario reaches,
so the question "who is hit most?" has a single answer that can be filtered.

Endpoints and what sizes them, all at the scenario's 10th-90th percentile price range:
- Countries: the crude cost inside their oil use a month (the consumer template's total, UN
  data); routed crude cut off is shown beside it. Yardstick: a month of GDP (World Bank).
- Consumer groups: each template row of a country (households, road freight...). Yardstick: a
  month of the country's GDP, so groups compare with countries.
- US and Indian states: the crude cost of the state's fuel use (state_fuel.py). Yardstick: a US
  state's GDP (BEA, bea_state_gdp) when loaded; Indian states have none yet (MOSPI not loaded).
- Companies: the extra fuel bill (companies view); refiners' margin lost in a refinery outage and
  producers' extra crude revenue (energy_view.py). Yardstick: a month of revenue.
- Exporters that gain: the higher price on routed crude exports that still sail (Event ->
  everywhere); a gain, never mixed into a loss. Yardstick: a month of GDP.
- Exporters that lose: routed crude exports that cannot leave, valued at Brent at the
  scenario's price (sales lost, not a price effect). Yardstick: a month of GDP.

Burden is the extra cost as a share of the yardstick: it compares a small country with a large
one. Lag and confidence come from the curated edge the price channel runs through (world supply
to crude) and, for companies, through the fuel-price edges; they are the same for most rows
because most rows are reached through the world price."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.companies_view import CompaniesView
from atlas_core.causal.consumer_template import every_country_bill
from atlas_core.causal.energy_view import EnergyView
from atlas_core.causal.fertiliser_bill import FertiliserBill
from atlas_core.causal.state_fuel import fuel_bill
from atlas_core.ontology.ppac_refineries import BARRELS_PER_TONNE

MIN_USD_M = 1.0  # rows under $1 million a month (the middle of the range) are left out
NOT_A_GROUP = "Diesel the country does not split by sector"


class ScoreRow(BaseModel):
    model_config = ConfigDict(frozen=True)
    kind: Literal["country", "group", "state", "company"]
    id: UUID | None
    name: str
    where: str | None  # the country of a group or state
    region: str | None = None  # World Bank region of the country (or the group's, state's)
    side: Literal["loses", "gains"]
    usd_m_month: list[float]  # [p10, p90]
    yardstick: str | None  # "GDP", "revenue" or None
    burden_pct: list[float] | None  # [p10, p90] of a month of the yardstick
    channel: str
    physical: str | None = None  # a physical cut-off, when there is one
    lag_days: list[int]
    confidence: str


class Ranking(BaseModel):
    model_config = ConfigDict(frozen=True)
    rows: list[ScoreRow]
    note: str


async def _gdp(db: AsyncSession, metric: str = "gdp_current_usd") -> dict[UUID, float]:
    """Country -> its latest GDP, US$ million a year (World Bank); with `metric`
    state_gdp_current_usd, a US state's (BEA)."""
    rows = (
        await db.execute(
            text(
                """
                SELECT DISTINCT ON (x.entity_id) x.entity_id, o.value FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = :metric AND o.value IS NOT NULL
                 ORDER BY x.entity_id, o.period_start DESC
                """
            ),
            {"metric": metric},
        )
    ).all()
    return {r.entity_id: float(r.value) for r in rows}


async def _edge(db: AsyncSession, edge: str) -> tuple[list[int], str]:
    row = (
        await db.execute(
            text("SELECT lag_days_min, lag_days_max, confidence FROM causal_edges WHERE id = :id"),
            {"id": edge},
        )
    ).first()
    if row is None:
        return [0, 30], "medium"
    return [int(row.lag_days_min), int(row.lag_days_max)], str(row.confidence)


async def _regions(db: AsyncSession) -> dict[UUID, str]:
    """Country -> its World Bank region (Natural Earth's REGION_WB, kept on the entity)."""
    rows = (
        await db.execute(
            text(
                "SELECT id, metadata->>'region_wb' AS region FROM entities "
                "WHERE type_id = 'country' AND metadata ? 'region_wb'"
            )
        )
    ).all()
    return {r.id: r.region for r in rows if r.region}


async def _company_regions(db: AsyncSession, ids: list[UUID]) -> dict[UUID, str]:
    """Company -> the World Bank region of its headquarters country."""
    if not ids:
        return {}
    rows = (
        await db.execute(
            text(
                "SELECT e.id, c.metadata->>'region_wb' AS region FROM entities e "
                "JOIN entities c ON c.id = e.country_id WHERE e.id = ANY(CAST(:ids AS uuid[]))"
            ),
            {"ids": [str(i) for i in ids]},
        )
    ).all()
    return {r.id: r.region for r in rows if r.region}


def burden(usd: list[float], yardstick_m_year: float | None) -> list[float] | None:
    """A month's extra cost as % of a month of the yardstick (US$ million a year)."""
    if not yardstick_m_year:
        return None
    month = yardstick_m_year / 12
    return [round(u / month * 100, 3) for u in usd]


async def ranking(
    db: AsyncSession,
    *,
    base_brent: float,
    rise_pct: tuple[float, float],
    cut_off: dict[UUID, float],
    gainers: list[tuple[UUID, str, list[float]]],
    stranded: list[tuple[UUID, str, float, float]],
    companies: CompaniesView | None,
    energy: EnergyView | None = None,
    fertiliser: list[FertiliserBill] | None = None,
) -> Ranking:
    """`cut_off`: country -> share of its routed crude imports with no sea route left.
    `gainers`: exporters whose routed exports still sail, with their extra revenue a month.
    `stranded`: exporters with routed crude that cannot leave: (id, name, share, kt a year)."""
    gdp = await _gdp(db)
    state_gdp = await _gdp(db, "state_gdp_current_usd")
    regions = await _regions(db)
    price_lag, price_conf = await _edge(db, "world-supply-to-crude")
    rows: list[ScoreRow] = []
    bills = await every_country_bill(db, base_brent, rise_pct)
    for eid, (name, bill) in bills.items():
        share = cut_off.get(eid, 0.0)
        rows.append(
            ScoreRow(
                kind="country",
                id=eid,
                name=name,
                where=None,
                region=regions.get(eid),
                side="loses",
                usd_m_month=bill.extra_usd_m_month,
                yardstick="GDP" if eid in gdp else None,
                burden_pct=burden(bill.extra_usd_m_month, gdp.get(eid)),
                channel=f"Crude cost of its oil use ({bill.period}, UN)",
                physical=f"{share:.0%} of its routed crude imports cut off" if share else None,
                lag_days=price_lag,
                confidence=price_conf,
            )
        )
        for use in bill.rows:
            if use.label == NOT_A_GROUP:
                continue
            rows.append(
                ScoreRow(
                    kind="group",
                    id=eid,
                    name=use.label,
                    where=name,
                    region=regions.get(eid),
                    side="loses",
                    usd_m_month=use.extra_usd_m_month,
                    yardstick="GDP" if eid in gdp else None,
                    burden_pct=burden(use.extra_usd_m_month, gdp.get(eid)),
                    channel=f"Crude cost of the group's oil use ({bill.period}, UN)",
                    lag_days=price_lag,
                    confidence=price_conf,
                )
            )
    states = (
        await db.execute(
            text(
                """
                SELECT DISTINCT e.id, e.name, c.name AS country, c.id AS country_id FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN entities e ON e.id = x.entity_id AND e.type_id = 'state'
                  JOIN entities c ON c.id = e.country_id
                 WHERE x.metric_id IN ('state_petroleum_use_total', 'state_products_sales')
                """
            )
        )
    ).all()
    for st in states:
        sb = await fuel_bill(db, st.id, base_brent, rise_pct)
        if sb is None:
            continue
        rows.append(
            ScoreRow(
                kind="state",
                id=st.id,
                name=st.name,
                where=st.country,
                region=regions.get(st.country_id),
                side="loses",
                usd_m_month=sb.extra_usd_m_month,
                yardstick="GDP" if st.id in state_gdp else None,
                burden_pct=burden(sb.extra_usd_m_month, state_gdp.get(st.id)),
                channel=f"Crude cost of the state's fuel use ({sb.period}, {sb.source})",
                lag_days=price_lag,
                confidence=price_conf,
            )
        )
    if companies is not None:
        fuel_lag, fuel_conf = await _edge(db, "crude-to-us-jet")
        for c in companies.companies:
            if not c.extra_usd_m_month:
                continue
            rows.append(
                ScoreRow(
                    kind="company",
                    id=c.id,
                    name=c.name,
                    where=None,
                    side="loses",
                    usd_m_month=c.extra_usd_m_month,
                    yardstick="revenue" if c.extra_share_of_revenue else None,
                    burden_pct=[round(x * 100, 3) for x in c.extra_share_of_revenue]
                    if c.extra_share_of_revenue
                    else None,
                    channel=f"Extra fuel bill ({c.fuel.replace('_', ' ')}, SEC {c.year})",
                    lag_days=[price_lag[0] + fuel_lag[0], price_lag[1] + fuel_lag[1]],
                    confidence=min(price_conf, fuel_conf, key=_rank),
                )
            )
    fert_lag, fert_conf = await _edge(db, "gas-to-fertiliser")
    for b in fertiliser or []:
        rows.append(
            ScoreRow(
                kind="group",
                id=b.country_id,
                name="Farmers: nitrogen fertiliser",
                where=b.name,
                region=regions.get(b.country_id),
                side="loses",
                usd_m_month=b.extra_usd_m_month,
                yardstick="GDP" if b.country_id in gdp else None,
                burden_pct=burden(b.extra_usd_m_month, gdp.get(b.country_id)),
                channel=f"Fertiliser price rise on the nitrogen farmers use ({b.year}, FAO)",
                lag_days=fert_lag,
                confidence=fert_conf,
            )
        )
    for h in energy.hits if energy is not None else []:
        if not h.usd_m_month:
            continue
        lag, conf = await _edge(db, h.edge)
        if h.edge in ("crude-to-us-producers", "india-gate-to-omcs"):  # through the world price
            lag = [price_lag[0] + lag[0], price_lag[1] + lag[1]]
            conf = min(price_conf, conf, key=_rank)
        rows.append(
            ScoreRow(
                kind="company",
                id=h.id,
                name=h.name,
                where=None,
                side=h.side,
                usd_m_month=h.usd_m_month,
                yardstick="revenue" if h.share_of_revenue else None,
                burden_pct=[round(x * 100, 3) for x in h.share_of_revenue]
                if h.share_of_revenue
                else None,
                channel=h.channel,
                lag_days=lag,
                confidence=conf,
            )
        )
    for eid, name, usd in gainers:
        rows.append(
            ScoreRow(
                kind="country",
                id=eid,
                name=name,
                where=None,
                region=regions.get(eid),
                side="gains",
                usd_m_month=usd,
                yardstick="GDP" if eid in gdp else None,
                burden_pct=burden(usd, gdp.get(eid)),
                channel="Higher price on routed crude exports that still sail",
                lag_days=price_lag,
                confidence=price_conf,
            )
        )
    for eid, name, share, kt_year in stranded:
        barrels_month = kt_year * 1000 * BARRELS_PER_TONNE / 12 * share
        usd = [
            round(barrels_month * base_brent * (1 + rise_pct[0] / 100) / 1e6, 1),
            round(barrels_month * base_brent * (1 + rise_pct[1] / 100) / 1e6, 1),
        ]
        rows.append(
            ScoreRow(
                kind="country",
                id=eid,
                name=name,
                where=None,
                region=regions.get(eid),
                side="loses",
                usd_m_month=usd,
                yardstick="GDP" if eid in gdp else None,
                burden_pct=burden(usd, gdp.get(eid)),
                channel=f"Crude exports that cannot leave ({share:.0%} of its routed exports), "
                "valued at Brent at the scenario price",
                physical=f"{share:.0%} of its routed crude exports stranded",
                lag_days=price_lag,
                confidence=price_conf,
            )
        )
    companies_at = await _company_regions(db, [r.id for r in rows if r.kind == "company" and r.id])
    rows = [
        r.model_copy(update={"region": companies_at.get(r.id)})
        if r.kind == "company" and r.id
        else r
        for r in rows
    ]
    kept = [r for r in rows if abs(sum(r.usd_m_month)) / 2 >= MIN_USD_M]
    kept.sort(key=lambda r: -abs(sum(r.usd_m_month)))
    return Ranking(
        rows=kept,
        note=(
            "Everyone the scenario reaches, by the extra cost a month (gains kept apart). Burden "
            "is that cost as a share of a month of GDP (countries, groups, exporters) or revenue "
            "(companies); US states use their GDP (BEA) once loaded. All crude cost, before "
            f"refining margins, taxes and currency; rows under ${MIN_USD_M:.0f} million a month "
            "are left out."
        ),
    )


def _rank(confidence: str) -> int:
    return {"low": 0, "medium": 1, "high": 2}.get(confidence, 1)
