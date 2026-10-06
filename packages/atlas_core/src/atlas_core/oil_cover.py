# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Days of oil cover per country: how many days the oil a country holds would last at its
current rate of use, from JODI (crude and products, thousand tonnes, monthly).

cover = (crude closing stocks + products closing stocks) / (products demand / days in the month)

All three from the same month and the same source, in tonnes, so no barrel conversion enters.
This is stocks against total use, not the IEA's days of net imports (that needs net imports and
the IEA's own stock definition, which is paid data). What a country's JODI stocks include
differs: most report everything held on national territory, government emergency stocks too;
some leave those out. A country missing any of the three for a month has no cover that month:
it is not filled from another source or month.

Two checks drop months that are reporting gaps rather than oil: products stocks of zero (a
country that uses oil holds some products; Kuwait, Iceland and Albania have reported 0), and
demand under MIN_DEMAND_SHARE of the country's median over the LOOKBACK months before (Chile's
July 2026 is 28 kt against about 1,400 in every other month: a partial first entry). The
latest month that passes is used instead, and the month is always shown."""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

METRICS = ("crude_stocks_closing", "oil_products_stocks_closing", "oil_products_demand_volume")
MIN_DEMAND_SHARE = 0.5
LOOKBACK = 12


class Cover(BaseModel):
    model_config = ConfigDict(frozen=True)
    entity_id: UUID
    name: str
    month: date
    crude_stocks_kt: float
    products_stocks_kt: float
    demand_kt_a_day: float
    days: float


def credible(products_kt: float, demand_kt: float, earlier_demand: Sequence[float]) -> bool:
    """False for a month that looks like a reporting gap (see the module docstring)."""
    if products_kt <= 0:
        return False
    recent = sorted(earlier_demand[-LOOKBACK:])
    if len(recent) < LOOKBACK // 2:
        return True  # too little history to judge
    middle = len(recent) // 2
    median = recent[middle] if len(recent) % 2 else (recent[middle - 1] + recent[middle]) / 2
    return demand_kt >= MIN_DEMAND_SHARE * median


def cover_days(crude_kt: float, products_kt: float, demand_kt: float, month: date) -> float | None:
    """Days of cover for one month; None when there was no demand to divide by."""
    per_day = demand_kt / calendar.monthrange(month.year, month.month)[1]
    return (crude_kt + products_kt) / per_day if per_day > 0 else None


async def monthly_cover(db: AsyncSession, *, latest_only: bool = True) -> list[Cover]:
    """Every country's cover in each month that has all three figures (only the latest such
    month per country when `latest_only`). JODI series only, read through datasets_visible."""
    rows = (
        await db.execute(
            text(
                """
                SELECT x.entity_id, e.name, x.metric_id, o.period_start, o.value
                  FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id AND d.source_id = 'jodi'
                  JOIN entities e ON e.id = x.entity_id AND e.type_id = 'country'
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = ANY(CAST(:metrics AS text[])) AND o.value IS NOT NULL
                """
            ),
            {"metrics": list(METRICS)},
        )
    ).all()
    names: dict[UUID, str] = {}
    by: dict[tuple[UUID, date], dict[str, float]] = {}
    for r in rows:
        names[r.entity_id] = r.name
        by.setdefault((r.entity_id, r.period_start), {})[r.metric_id] = float(r.value)
    found: dict[UUID, list[Cover]] = {}
    demand_seen: dict[UUID, list[float]] = {}
    for (eid, month), got in sorted(by.items(), key=lambda kv: kv[0][1]):
        if len(got) < len(METRICS):
            continue
        earlier = demand_seen.setdefault(eid, [])
        ok = credible(
            got["oil_products_stocks_closing"], got["oil_products_demand_volume"], earlier
        )
        earlier.append(got["oil_products_demand_volume"])
        if not ok:
            continue
        days = cover_days(
            got["crude_stocks_closing"],
            got["oil_products_stocks_closing"],
            got["oil_products_demand_volume"],
            month,
        )
        if days is None:
            continue
        found.setdefault(eid, []).append(
            Cover(
                entity_id=eid,
                name=names[eid],
                month=month,
                crude_stocks_kt=got["crude_stocks_closing"],
                products_stocks_kt=got["oil_products_stocks_closing"],
                demand_kt_a_day=got["oil_products_demand_volume"]
                / calendar.monthrange(month.year, month.month)[1],
                days=days,
            )
        )
    if latest_only:
        return [months[-1] for months in found.values()]
    return [c for months in found.values() for c in months]
