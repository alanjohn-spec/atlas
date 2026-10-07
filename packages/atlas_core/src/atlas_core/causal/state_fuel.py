# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Who uses the fuel in a state, and what a crude price rise adds to their bill (completion plan
item 5: the Kerala/Tennessee pattern for every US and Indian state).

US states: EIA SEDS petroleum use by sector (transport, industry, commercial, households, power
plants) and transport's gasoline, diesel and jet fuel, thousand barrels in the latest year.
Indian states: PPAC sales of petrol, diesel and other products, thousand tonnes in the latest
financial year, converted to barrels of crude at BARRELS_PER_TONNE (a tonne of products comes
from about a tonne of crude).

The extra bill is the crude cost inside the fuel: barrels a month x Brent at the start x the
scenario's price rise, as a range from its 10th and 90th percentiles. It is before refining
margins, taxes, currency and, in India, the pump-price gate; what consumers pay is the
pass-through shown with the scenario. Sales are where fuel is sold (PPAC) or used (SEDS)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.ppac_refineries import BARRELS_PER_TONNE

# metric -> (label, parent label or None). Order is the order shown.
US = {
    "state_petroleum_use_transport": ("Transport", None),
    "state_gasoline_use_transport": ("Gasoline: cars and light trucks", "Transport"),
    "state_diesel_use_transport": ("Diesel: trucks, rail, ships", "Transport"),
    "state_jet_fuel_use_transport": ("Jet fuel: airlines and air cargo", "Transport"),
    "state_petroleum_use_industrial": ("Industry, farming, construction", None),
    "state_petroleum_use_commercial": ("Commercial buildings", None),
    "state_petroleum_use_residential": ("Households (heating oil, propane)", None),
    "state_petroleum_use_power": ("Power plants", None),
}
INDIA = {
    "state_petrol_sales": ("Petrol: cars and two-wheelers", None),
    "state_diesel_sales": ("Diesel: trucks, buses, farm pumps, fishing boats", None),
}
INDIA_TOTAL = "state_products_sales"
US_TOTAL = "state_petroleum_use_total"


class FuelUse(BaseModel):
    model_config = ConfigDict(frozen=True)
    label: str
    parent: str | None  # a part of another row (transport by fuel)
    mbbl_year: float  # million barrels a year (of crude, for India)
    share: float  # of the state's total
    extra_usd_m_month: list[float]  # crude cost added, $ million a month [p10, p90]


class FuelBill(BaseModel):
    model_config = ConfigDict(frozen=True)
    period: str  # "2024" or "2025-26"
    as_of: date
    source: str
    total_mbbl_year: float
    extra_usd_m_month: list[float]  # [p10, p90]
    rows: list[FuelUse]
    note: str


def bill(mbbl_year: float, base_brent: float, rise_pct: tuple[float, float]) -> list[float]:
    """$ million a month of crude cost added: a month's barrels x Brent x the rise."""
    month = mbbl_year / 12
    return [
        round(month * base_brent * rise_pct[0] / 100, 1),
        round(month * base_brent * rise_pct[1] / 100, 1),
    ]


async def _latest(
    db: AsyncSession, entity_id: UUID, metrics: list[str]
) -> dict[str, tuple[date, float]]:
    """Each metric's value in the latest period the state has its total for."""
    rows = (
        await db.execute(
            text(
                """
                SELECT x.metric_id, o.period_start, o.value FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.entity_id = :e AND x.metric_id = ANY(CAST(:m AS text[]))
                   AND o.value IS NOT NULL
                """
            ),
            {"e": entity_id, "m": metrics},
        )
    ).all()
    total = metrics[0]
    latest = max((r.period_start for r in rows if r.metric_id == total), default=None)
    return {r.metric_id: (r.period_start, float(r.value)) for r in rows if r.period_start == latest}


async def fuel_bill(
    db: AsyncSession, entity_id: UUID, base_brent: float, rise_pct: tuple[float, float]
) -> FuelBill | None:
    """None for a place with no state fuel data (countries, or a state outside the US and India)."""
    us = await _latest(db, entity_id, [US_TOTAL, *US])
    if US_TOTAL in us:
        as_of, total_kb = us[US_TOTAL]
        total = total_kb / 1000
        rows = [
            FuelUse(
                label=label,
                parent=parent,
                mbbl_year=round(us[m][1] / 1000, 2),
                share=round(us[m][1] / total_kb, 3) if total_kb else 0.0,
                extra_usd_m_month=bill(us[m][1] / 1000, base_brent, rise_pct),
            )
            for m, (label, parent) in US.items()
            if m in us
        ]
        return FuelBill(
            period=str(as_of.year),
            as_of=as_of,
            source="EIA State Energy Data System",
            total_mbbl_year=round(total, 2),
            extra_usd_m_month=bill(total, base_brent, rise_pct),
            rows=rows,
            note=(
                "Petroleum used in the state by sector, in the latest year EIA has published. "
                "The extra bill is the crude cost inside that fuel (a barrel of products taken "
                "as a barrel of crude), before refining margins and taxes. Industry includes "
                "petrochemical feedstocks such as ethane and propane, priced mostly off natural "
                "gas, so its crude cost is an overstatement where they dominate (Texas, "
                "Louisiana)."
            ),
        )
    india = await _latest(db, entity_id, [INDIA_TOTAL, *INDIA])
    if INDIA_TOTAL not in india:
        return None
    as_of, total_kt = india[INDIA_TOTAL]
    parts = {m: india[m][1] for m in INDIA if m in india}
    other = max(total_kt - sum(parts.values()), 0.0)

    def mbbl(kt: float) -> float:
        return kt * BARRELS_PER_TONNE / 1000

    rows = [
        FuelUse(
            label=label,
            parent=None,
            mbbl_year=round(mbbl(parts[m]), 2),
            share=round(parts[m] / total_kt, 3) if total_kt else 0.0,
            extra_usd_m_month=bill(mbbl(parts[m]), base_brent, rise_pct),
        )
        for m, (label, _) in INDIA.items()
        if m in parts
    ]
    rows.append(
        FuelUse(
            label="Other products: LPG, kerosene, naphtha, bitumen, fuel oil and others",
            parent=None,
            mbbl_year=round(mbbl(other), 2),
            share=round(other / total_kt, 3) if total_kt else 0.0,
            extra_usd_m_month=bill(mbbl(other), base_brent, rise_pct),
        )
    )
    return FuelBill(
        period=f"{as_of.year}-{(as_of.year + 1) % 100:02d}",
        as_of=as_of,
        source="PPAC state-wise industry sales",
        total_mbbl_year=round(mbbl(total_kt), 2),
        extra_usd_m_month=bill(mbbl(total_kt), base_brent, rise_pct),
        rows=rows,
        note=(
            f"Fuel sold in the state in the latest financial year, in barrels of crude at "
            f"{BARRELS_PER_TONNE} a tonne. Sales are where fuel is sold, not where it is burned; "
            "private imports and SEZ sales are not split by state. The extra bill is the crude "
            "cost inside that fuel, before refining margins, taxes, the rupee and the pump-price "
            "gate."
        ),
    )
