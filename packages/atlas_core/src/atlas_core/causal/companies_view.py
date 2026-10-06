# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Companies hit by a crude move (causation-map plan, F19): the fuel-heavy transport companies
that report their fuel bill to the SEC, ranked by what the scenario's price range adds to it.

A fuel's price is not all crude: refining, transport and margins sit on top. So a crude move
reaches a fuel bill through crude's share of that fuel's price, measured from EIA spot prices
(Brent against US Gulf Coast jet fuel and ultra-low-sulfur diesel) over CRUDE_SHARE_YEARS, as the
10th-90th percentile of the monthly ratios. Derived by ATLAS from public data, and labelled so.
Marine fuel has no free price series, so shipping and cruise lines are listed with their bill
but their extra cost is not sized. Hedging and surcharges are not modelled: this is the gross
extra bill, before what customers or hedges absorb."""

from __future__ import annotations

from uuid import UUID

import numpy as np
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

BARREL_GALLONS = 42
CRUDE_SHARE_YEARS = (2024, 2025)
FUEL_SERIES = {
    "jet_fuel": "PET.EER_EPJK_PF4_RGC_DPG.D",
    "diesel": "PET.EER_EPD2DXL0_PF4_RGC_DPG.D",
}
TOP = 15


class CompanyHit(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    role: str
    fuel: str  # jet_fuel, diesel, jet_fuel_and_diesel, marine_fuel
    year: int
    fuel_cost_usd_m: float  # that year's fuel bill
    fuel_share_of_revenue: float | None
    extra_usd_m_month: list[float] | None  # [low, high]; None when the fuel is not priced
    extra_share_of_revenue: list[float] | None  # the same, as a share of a month's revenue


class CompaniesView(BaseModel):
    model_config = ConfigDict(frozen=True)
    companies: list[CompanyHit]
    crude_share: dict[str, list[float]]  # fuel -> [p10, p90] of crude's share of its price
    note: str


NOTE = (
    "Transport companies' own fuel bills from their SEC filings (us-gaap FuelCosts, latest "
    "calendar year). Extra cost = a month's fuel bill x the scenario's Brent range x crude's "
    "share of the fuel's price ({shares}; EIA Gulf Coast spot prices, monthly, {years}: derived by "
    "ATLAS). Gross, before hedges and fuel surcharges pass part of it on. Marine fuel has no free "
    "price series, so shipping and cruise lines are not sized."
)


async def crude_shares(db: AsyncSession) -> dict[str, tuple[float, float]]:
    """fuel -> (p10, p90) of Brent's share of the fuel's spot price, monthly averages."""
    rows = (
        await db.execute(
            text(
                """
                SELECT x.source_key, date_trunc('month', o.period_start)::date AS m,
                       avg(o.value) AS v
                  FROM series x JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.dataset_id = 'eia_spot_prices_daily'
                   AND x.source_key = ANY(:keys)
                   AND extract(year FROM o.period_start) BETWEEN :y0 AND :y1
                 GROUP BY 1, 2
                """
            ),
            {
                "keys": ["PET.RBRTE.D", *FUEL_SERIES.values()],
                "y0": CRUDE_SHARE_YEARS[0],
                "y1": CRUDE_SHARE_YEARS[1],
            },
        )
    ).all()
    by: dict[str, dict[object, float]] = {}
    for r in rows:
        by.setdefault(r.source_key, {})[r.m] = float(r.v)
    brent = by.get("PET.RBRTE.D", {})
    out: dict[str, tuple[float, float]] = {}
    for fuel, key in FUEL_SERIES.items():
        ratios = [
            brent[m] / BARREL_GALLONS / v for m, v in by.get(key, {}).items() if m in brent and v
        ]
        if len(ratios) >= 6:
            out[fuel] = (
                round(float(np.percentile(ratios, 10)), 2),
                round(float(np.percentile(ratios, 90)), 2),
            )
    if "jet_fuel" in out and "diesel" in out:
        both = (out["jet_fuel"], out["diesel"])
        out["jet_fuel_and_diesel"] = (min(b[0] for b in both), max(b[1] for b in both))
    return out


def extra_bill(
    fuel_usd_m_year: float, rise: tuple[float, float], share: tuple[float, float]
) -> list[float]:
    """[low, high] extra fuel bill a month, $m: a month's bill x the Brent move (%) x crude's
    share of the fuel price; low pairs the low move with the low share, high with the high."""
    monthly = fuel_usd_m_year / 12
    return [
        round(monthly * rise[0] / 100 * share[0], 1),
        round(monthly * rise[1] / 100 * share[1], 1),
    ]


async def companies(db: AsyncSession, rise: tuple[float, float]) -> CompaniesView | None:
    """`rise`: the scenario's Brent move, % (10th and 90th percentiles). None without SEC data."""
    rows = (
        await db.execute(
            text(
                """
                SELECT DISTINCT ON (e.id) e.id, e.name, e.metadata->>'role' AS role,
                       e.metadata->>'note' AS note, extract(year FROM f.period_start)::int AS year,
                       f.value AS fuel, r.value AS revenue
                  FROM series fs
                  JOIN datasets_visible d ON d.id = fs.dataset_id
                  JOIN entities e ON e.id = fs.entity_id
                  JOIN observations_current f ON f.series_id = fs.id
                  LEFT JOIN series rs ON rs.entity_id = e.id AND rs.metric_id = 'company_revenue'
                  LEFT JOIN observations_current r ON r.series_id = rs.id
                       AND r.period_start = f.period_start
                 WHERE fs.metric_id = 'company_fuel_cost'
                 ORDER BY e.id, f.period_start DESC
                """
            )
        )
    ).all()
    if not rows:
        return None
    shares = await crude_shares(db)
    hits: list[CompanyHit] = []
    for r in rows:
        fuel = (r.note or "").split(";", 1)[0] or "diesel"
        share = shares.get(fuel)
        extra = extra_bill(float(r.fuel), rise, share) if share else None
        # A "revenue" below the fuel bill is some other line filed under the tag (BNSF), so
        # the share is left out rather than guessed.
        revenue = float(r.revenue) if r.revenue and float(r.revenue) > float(r.fuel) else None
        hits.append(
            CompanyHit(
                id=r.id,
                name=r.name,
                role=r.role or "",
                fuel=fuel,
                year=r.year,
                fuel_cost_usd_m=round(float(r.fuel), 0),
                fuel_share_of_revenue=round(float(r.fuel) / revenue, 3) if revenue else None,
                extra_usd_m_month=extra,
                extra_share_of_revenue=(
                    [round(x / (revenue / 12), 4) for x in extra] if extra and revenue else None
                ),
            )
        )
    hits.sort(key=lambda h: -(h.extra_usd_m_month[1] if h.extra_usd_m_month else -1))
    return CompaniesView(
        companies=hits[:TOP],
        crude_share={k: list(v) for k, v in shares.items()},
        note=NOTE.format(
            shares="; ".join(
                f"{k.replace('_', ' ')} {v[0]:.0%}-{v[1]:.0%}"
                for k, v in shares.items()
                if k != "jet_fuel_and_diesel"
            )
            or "not loaded",
            years=f"{CRUDE_SHARE_YEARS[0]}-{CRUDE_SHARE_YEARS[1]}",
        ),
    )
