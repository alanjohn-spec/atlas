# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The pump-price gate for any country (completion plan E14): how much of a crude rise reached
its retail diesel price in the last big rise, measured, not assumed.

The pass-through is the map's "Diesel pass-through, 2020-22 oil rise" layer
(country_measures.pass_through_values): the change in the country's retail diesel price (World
Bank Global Fuel Prices Database, US$ a litre) over the change in crude's cost a litre (Brent),
December 2020 to June 2022. India measures 0.32 (the edge crude-to-india-diesel). Below HELD
the country held most of the rise off the pump (administered prices, subsidies, tax cuts); at
FULL or more its taxes added to the rise. In dollars, so currency moves are in it, and over one
episode, so it says what the country did then, not what it must do next. A scenario's pump move
is crude's rise a litre x the country's own pass-through. Edge crude-to-retail-diesel."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.country_measures import BARREL_LITRES, EPISODE, pass_through_values

HELD = 0.5
FULL = 1.0
Reading = Literal["held", "partly passed", "passed in full"]


class PumpGate(BaseModel):
    model_config = ConfigDict(frozen=True)
    pass_through: float  # cents at the pump per cent of crude a litre, 2020-22
    diesel_start: float  # US$ a litre, December 2020
    diesel_end: float  # US$ a litre, June 2022
    brent_start: float  # $ a barrel
    brent_end: float
    reading: Reading
    pump_cents_litre: list[float] | None  # [low, high] for the scenario; None without a price
    note: str


def reading(pass_through: float) -> Reading:
    if pass_through < HELD:
        return "held"
    return "passed in full" if pass_through >= FULL else "partly passed"


def pump_move(base_brent: float, rise_pct: tuple[float, float], pass_through: float) -> list[float]:
    """[low, high] US cents a litre at the pump: crude's rise a litre x the pass-through."""
    cents = [base_brent * r / 100 * 100 / BARREL_LITRES * pass_through for r in rise_pct]
    return [round(min(cents), 1), round(max(cents), 1)]


NOTE = (
    "Measured over the 2020-22 rise: retail diesel {d0:.2f} to {d1:.2f} US$ a litre (World Bank) "
    "while Brent went ${b0:.0f} to ${b1:.0f}, so {pt:.2f} of crude's rise a litre reached the "
    "pump: {what}. In dollars, so currency moves are in it; one episode, so it says what the "
    "country did then, not what it must do next."
)
WHAT: dict[Reading, str] = {
    "held": "most of it was held off the pump (administered prices, subsidies or tax cuts)",
    "partly passed": "part of it was held",
    "passed in full": "all of it, with taxes on top",
}


async def pump_gate(
    db: AsyncSession,
    country: UUID,
    base_brent: float | None,
    rise_pct: tuple[float, float] | None,
) -> PumpGate | None:
    """The country's measured pump gate and the scenario's pump move; None without its World
    Bank diesel prices for both months."""
    crude, values = await pass_through_values(db)
    mine = next((v for v in values if v.entity_id == country), None)
    if mine is None or mine.from_value is None or mine.to_value is None or len(crude) < 2:
        return None
    pt = round(mine.value, 2)
    what = reading(pt)
    b0, b1 = crude[EPISODE[0]], crude[EPISODE[1]]
    return PumpGate(
        pass_through=pt,
        diesel_start=round(mine.from_value, 3),
        diesel_end=round(mine.to_value, 3),
        brent_start=round(b0, 1),
        brent_end=round(b1, 1),
        reading=what,
        pump_cents_litre=pump_move(base_brent, rise_pct, pt)
        if base_brent and rise_pct is not None
        else None,
        note=NOTE.format(
            d0=mine.from_value, d1=mine.to_value, b0=b0, b1=b1, pt=pt, what=WHAT[what]
        ),
    )
