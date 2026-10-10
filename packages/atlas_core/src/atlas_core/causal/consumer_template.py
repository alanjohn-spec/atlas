# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The standard consumer template for every country (completion plan item 6): the proposal's
endpoints, each sized from the oil the country reports each group using (UN Energy Statistics
Database), with the crude cost a scenario adds to their bill.

Endpoints and the UN quantities behind them (product code . sector code):
- Households (cooking, heating, lighting): LPG, other kerosene and diesel (heating oil) used by
  households.
- Cars and motorbikes: gasoline used on roads.
- Road freight and buses: diesel used on roads.
- Aviation: jet fuel for domestic flights and international bunkers.
- Farming and forestry: diesel used by agriculture, forestry and fishing, less fishing.
- Fishing: diesel used by fishing.
- Power plants: diesel and fuel oil burned for electricity and heat.
- Petrochemicals: all naphtha, and LPG used by the chemical industry.
Fertiliser is made from natural gas, not oil: its world price is a scenario step (gas_price.py),
but no farmer's fertiliser bill is sized here, since no fertiliser use by country is loaded.

Each country reports what it can: diesel it does not split by sector is shown as its own row,
never shared out, so a country like India (most diesel unspecified) shows a small road-freight
row and a large unspecified one. The share is of the oil products listed (gasoline, diesel, LPG,
naphtha and fuel oil consumed, jet fuel, and oil burned in power plants). Extra cost is the crude
inside the fuel, as for states (state_fuel.py): tonnes x BARRELS_PER_TONNE x Brent x the rise."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.state_fuel import FuelBill, FuelUse, bill
from atlas_core.ontology.ppac_refineries import BARRELS_PER_TONNE

DATASET = "un_energy_oil_use"
COMPLETE = 0.9  # a year with at least this share of the country's most complete year's figures
ENDPOINTS: list[tuple[str, list[tuple[str, str, int]]]] = [  # label, [(product, sector, sign)]
    (
        "Households: cooking, heating, lighting",
        [("4630", "1231", 1), ("4669", "1231", 1), ("4670", "1231", 1)],
    ),
    ("Cars and motorbikes (road petrol)", [("4652", "1221", 1)]),
    ("Road freight and buses (road diesel)", [("4670", "1221", 1)]),
    ("Aviation (domestic and international)", [("4661", "1223", 1), ("4661", "052", 1)]),
    ("Farming and forestry", [("4670", "1232", 1), ("4670", "1232F", -1)]),
    ("Fishing", [("4670", "1232F", 1)]),
    ("Power plants", [("4670", "088", 1), ("4680", "088", 1)]),
    ("Petrochemicals (naphtha, LPG feedstock)", [("4640", "NA", 1), ("4630", "1213", 1)]),
    ("Diesel the country does not split by sector", [("4670", "1234", 1)]),
]
TOTAL = [("4652", "NA"), ("4670", "NA"), ("4630", "NA"), ("4640", "NA"), ("4680", "NA"),
         ("4661", "1223"), ("4661", "052"), ("4670", "088"), ("4680", "088")]  # fmt: skip


async def _figures(
    db: AsyncSession, entity_id: UUID | None
) -> dict[UUID, tuple[str, dict[date, dict[tuple[str, str], float]]]]:
    """Country -> (name, year -> {(product, sector): kt}); one country, or every one."""
    rows = (
        await db.execute(
            text(
                """
                SELECT x.entity_id, e.name, x.source_key, o.period_start, o.value FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id AND d.id = :ds
                  JOIN entities e ON e.id = x.entity_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE (CAST(:e AS uuid) IS NULL OR x.entity_id = CAST(:e AS uuid))
                   AND o.value IS NOT NULL
                """
            ),
            {"e": entity_id, "ds": DATASET},
        )
    ).all()
    found: dict[UUID, tuple[str, dict[date, dict[tuple[str, str], float]]]] = {}
    for r in rows:
        _, product, sector = r.source_key.split(".")
        _, by_year = found.setdefault(r.entity_id, (r.name, defaultdict(dict)))
        by_year[r.period_start][(product, sector)] = float(r.value)
    return found


def pick_year(by_year: dict[date, dict[tuple[str, str], float]]) -> date | None:
    """The latest year about as complete as the country's best: a first release can carry the
    totals before the sector split (Japan's 2024 had diesel in total but not by road)."""
    years = {y: len(got) for y, got in by_year.items() if ("4670", "NA") in got}
    if not years:
        return None
    best = max(years.values())
    return max(y for y, n in years.items() if n >= COMPLETE * best)


async def country_bill(
    db: AsyncSession, entity_id: UUID, base_brent: float, rise_pct: tuple[float, float]
) -> FuelBill | None:
    """None when the UN has no diesel figure for the country."""
    found = (await _figures(db, entity_id)).get(entity_id)
    year = pick_year(found[1]) if found else None
    if found is None or year is None:
        return None
    return build(year, found[1][year], base_brent, rise_pct)


async def every_country_bill(
    db: AsyncSession, base_brent: float, rise_pct: tuple[float, float]
) -> dict[UUID, tuple[str, FuelBill]]:
    """The template for every country with UN figures, in one query."""
    out: dict[UUID, tuple[str, FuelBill]] = {}
    for eid, (name, by_year) in (await _figures(db, None)).items():
        year = pick_year(by_year)
        bill_ = build(year, by_year[year], base_brent, rise_pct) if year else None
        if bill_ is not None:
            out[eid] = (name, bill_)
    return out


def build(
    year: date,
    got: dict[tuple[str, str], float],
    base_brent: float,
    rise_pct: tuple[float, float],
) -> FuelBill | None:
    """The template for one country-year from its UN figures, keyed (product, sector)."""
    total_kt = sum(got.get(k, 0.0) for k in TOTAL)
    if total_kt <= 0:
        return None

    def mbbl(kt: float) -> float:
        return kt * BARRELS_PER_TONNE / 1000

    uses: list[FuelUse] = []
    for label, parts in ENDPOINTS:
        if not any((p, s) in got for p, s, _ in parts):
            continue  # the country reports nothing for this group
        kt = max(sum(sign * got.get((p, s), 0.0) for p, s, sign in parts), 0.0)
        uses.append(
            FuelUse(
                label=label,
                parent=None,
                mbbl_year=round(mbbl(kt), 2),
                share=round(kt / total_kt, 3),
                extra_usd_m_month=bill(mbbl(kt), base_brent, rise_pct),
            )
        )
    unspecified = got.get(("4670", "1234"), 0.0) / got[("4670", "NA")] if got[("4670", "NA")] else 0
    return FuelBill(
        period=str(year.year),
        as_of=year,
        source="UN Energy Statistics Database (UNdata)",
        total_mbbl_year=round(mbbl(total_kt), 2),
        extra_usd_m_month=bill(mbbl(total_kt), base_brent, rise_pct),
        rows=uses,
        note=(
            "Oil products each group used in the latest year the UN has, as the country reported "
            f"them, in barrels of crude at {BARRELS_PER_TONNE} a tonne. "
            + (
                f"{unspecified:.0%} of its diesel is not split by sector, so the groups above "
                "understate road freight, farming and fishing. "
                if unspecified >= 0.2
                else ""
            )
            + "Fertiliser is made from natural gas: its world price is a step of the scenario, but "
            "farmers' fertiliser bills are not sized (no fertiliser use by country is loaded). "
            "The extra bill is the crude cost inside the fuel, before refining margins, taxes "
            "and currency."
        ),
    )
