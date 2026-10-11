# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Farmers' fertiliser bills (completion plan E12): what the scenario's nitrogen fertiliser
price move adds, a month, to the nitrogen a country's farmers use.

Nitrogen used: FAOSTAT's agricultural use of nitrogen, tonnes of N a year (fao_nitrogen_use),
the latest year. Priced as urea, the most traded nitrogen fertiliser: urea is 46% nitrogen
(CO(NH2)2, 28 of 60 by weight), at the World Bank's urea price in the scenario's starting month
(the latest month if it has none). The bill a month x the fertiliser step's range is the extra.
An estimate, labelled one: farmers buy other forms too (ammonium nitrate, UAN) and pay local,
often subsidised, prices (India's urea is administered); this is the world price's reach,
before any subsidy."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

UREA_N_SHARE = 28 / 60  # nitrogen's share of urea's weight, by its formula


class FertiliserBill(BaseModel):
    model_config = ConfigDict(frozen=True)
    country_id: UUID
    name: str
    year: int
    nitrogen_t_year: float
    urea_usd_t: float
    urea_month: date
    bill_usd_m_month: float
    extra_usd_m_month: list[float]  # [low, high]


NOTE = (
    "Nitrogen farmers used in {year} (FAOSTAT), priced as urea (46% nitrogen) at ${urea:.0f} a "
    "tonne (World Bank, {month}): about {bill} a month, times the fertiliser price move. The "
    "world price's reach, before subsidies: India, for one, administers its urea price."
)


def extra(
    nitrogen_t_year: float, urea_usd_t: float, rise_pct: tuple[float, float]
) -> tuple[float, list[float]]:
    """(bill a month, [low, high] extra a month), $ million."""
    bill = nitrogen_t_year / UREA_N_SHARE / 12 * urea_usd_t / 1e6
    return round(bill, 1), [round(bill * r / 100, 1) for r in sorted(rise_pct)]


async def urea_price(db: AsyncSession, month: date | None) -> tuple[float, date] | None:
    """The World Bank urea price in `month`, or the latest month (US$ a tonne)."""
    row = (
        await db.execute(
            text(
                """
                SELECT o.period_start AS m, o.value FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.dataset_id = 'world_bank_pink_sheet' AND x.source_key = 'Urea'
                   AND (CAST(:m AS date) IS NULL OR o.period_start <= CAST(:m AS date))
                 ORDER BY o.period_start DESC LIMIT 1
                """
            ),
            {"m": month},
        )
    ).first()
    return (float(row.value), row.m) if row is not None and row.value else None


async def bills(
    db: AsyncSession, month: date | None, rise_pct: tuple[float, float]
) -> list[FertiliserBill]:
    """Every country with FAOSTAT nitrogen use; empty without a urea price or the data."""
    urea = await urea_price(db, month)
    if urea is None:
        return []
    rows = (
        await db.execute(
            text(
                """
                SELECT DISTINCT ON (x.entity_id) x.entity_id, e.name, o.period_start, o.value
                  FROM series x JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN entities e ON e.id = x.entity_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.dataset_id = 'fao_nitrogen_use' AND o.value > 0
                 ORDER BY x.entity_id, o.period_start DESC
                """
            )
        )
    ).all()
    out = []
    for r in rows:
        bill, more = extra(float(r.value), urea[0], rise_pct)
        out.append(
            FertiliserBill(
                country_id=r.entity_id,
                name=r.name,
                year=r.period_start.year,
                nitrogen_t_year=float(r.value),
                urea_usd_t=urea[0],
                urea_month=urea[1],
                bill_usd_m_month=bill,
                extra_usd_m_month=more,
            )
        )
    return out


def note(b: FertiliserBill) -> str:
    big = b.bill_usd_m_month >= 1000
    bill = f"${b.bill_usd_m_month / 1000:.1f}bn" if big else f"${b.bill_usd_m_month:,.0f}m"
    return NOTE.format(year=b.year, urea=b.urea_usd_t, month=f"{b.urea_month:%b %Y}", bill=bill)
