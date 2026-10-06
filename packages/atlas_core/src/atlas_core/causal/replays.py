# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Replays: the closure engine run on past events, scored against what Brent actually did
(causation-map plan, increment E17).

Each replay feeds the engine the observed physical input (the supply lost, or the crude that had
to detour) and compares its 10th-90th percentile Brent range with the actual move in EIA's spot
price over the stated window. Misses are kept and explained: they say what the engine does not
model. Events that are not physical disruptions (sanctions, fear) are listed as out of scope
rather than forced through a supply model."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.scenario import Edges, Range, Transit, run
from atlas_core.causal.scenario_service import _edges, _transit

Kind = Literal["supply_loss", "detour", "out_of_scope"]


class Replay(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: str
    name: str
    kind: Kind
    before: tuple[date, date]  # Brent averaged over this window is the starting price
    after: tuple[date, date]  # ...and over this one is the outcome
    loss_mbd: float | None = None  # supply_loss: observed loss
    detour_mbd: float | None = None  # detour: crude that had to take the longer route
    months: float = 1.0
    input_note: str
    reading: str  # why the result came out as it did
    evidence: list[str]


REPLAYS = [
    Replay(
        id="abqaiq-2019",
        name="Abqaiq attack, Saudi Arabia",
        kind="supply_loss",
        before=(date(2019, 9, 13), date(2019, 9, 13)),
        after=(date(2019, 9, 16), date(2019, 9, 16)),
        loss_mbd=5.0,
        months=0.5,
        input_note="Abqaiq processing fell from about 7.0 to 2.0 million b/d for about two weeks.",
        reading=(
            "Inside, at the very bottom of the range: the outage was known to be short (full "
            "output by the end of September) and Saudi Arabia supplied customers from storage, "
            "so traders priced less than a lasting loss. Brent was back near $62 within two weeks."
        ),
        evidence=["eia-abqaiq-2019", "eia-abqaiq-restored-2019"],
    ),
    Replay(
        id="hormuz-2026-marjun",
        name="Hormuz closure, March-June 2026",
        kind="supply_loss",
        before=(date(2026, 2, 1), date(2026, 2, 28)),
        after=(date(2026, 3, 1), date(2026, 6, 30)),
        loss_mbd=9.435,
        months=4,
        input_note="EIA's estimate of shut-in Gulf crude production, March-June average.",
        reading="Inside: a long, physical loss is what the elasticity model describes.",
        evidence=["eia-steo-2026-09"],
    ),
    Replay(
        id="hormuz-2026-aug",
        name="Hormuz closure, August 2026",
        kind="supply_loss",
        before=(date(2026, 2, 1), date(2026, 2, 28)),
        after=(date(2026, 8, 1), date(2026, 8, 31)),
        loss_mbd=6.72,
        months=1,
        input_note="EIA's estimate of shut-in Gulf crude production in August.",
        reading="Inside, after the June reopening and renewed attacks.",
        evidence=["eia-steo-2026-09"],
    ),
    Replay(
        id="hormuz-2026-sep",
        name="Hormuz closure, September 2026",
        kind="supply_loss",
        before=(date(2026, 2, 1), date(2026, 2, 28)),
        after=(date(2026, 9, 1), date(2026, 9, 30)),
        loss_mbd=6.23,
        months=1,
        input_note="EIA's forecast shut-ins for the third quarter.",
        reading=(
            "Above the range: after seven months world inventories had fallen about 400 million "
            "barrels, and low stocks make the same loss move prices more. The engine warns of "
            "this but does not raise the range."
        ),
        evidence=["eia-steo-2026-09"],
    ),
    Replay(
        id="red-sea-2024",
        name="Red Sea diversion, December 2023-February 2024",
        kind="detour",
        before=(date(2023, 11, 1), date(2023, 11, 30)),
        after=(date(2023, 12, 1), date(2024, 2, 29)),
        detour_mbd=3.2,
        months=2,
        input_note="Flows round the Cape of Good Hope rose 3.2 million b/d (6.0 to 9.2) in 2024.",
        reading=(
            "Below the range: Brent fell. The diversion built up over weeks, OPEC+ had spare "
            "capacity and demand was soft, so oil held longer at sea raised freight costs rather "
            "than the crude price. The engine overstates detours when spare capacity is ample."
        ),
        evidence=["eia-red-sea-2024"],
    ),
    Replay(
        id="russia-2022",
        name="Russia sanctions, 2022",
        kind="out_of_scope",
        before=(date(2021, 12, 1), date(2021, 12, 31)),
        after=(date(2022, 3, 1), date(2022, 3, 31)),
        input_note="No chokepoint closed and little Russian oil was lost at first.",
        reading=(
            "Not a physical disruption: Brent rose on the risk of losing Russian supply and on "
            "buyers avoiding it. The engine models physical losses only, so it does not replay "
            "this; it is listed to be clear about what it cannot explain."
        ),
        evidence=[],
    ),
]


class ReplayResult(BaseModel):
    model_config = ConfigDict(frozen=True)
    replay: Replay
    brent_before: float | None
    brent_after: float | None
    actual_pct: float | None
    predicted: Range | None
    verdict: Literal["inside", "above", "below", "not replayed", "no price data"]


async def _brent(db: AsyncSession, window: tuple[date, date]) -> float | None:
    value = await db.scalar(
        text(
            """
            SELECT avg(o.value) FROM series x
              JOIN datasets_visible d ON d.id = x.dataset_id
              JOIN data_sources s ON s.id = d.source_id AND NOT s.is_demo
              JOIN entity_external_ids k ON k.entity_id = x.entity_id
                   AND k.scheme = 'atlas_commodity' AND k.value = 'brent'
              JOIN observations_current o ON o.series_id = x.id
             WHERE x.metric_id = 'crude_spot_price' AND o.period_start BETWEEN :a AND :b
            """
        ),
        {"a": window[0], "b": window[1]},
    )
    return float(value) if value is not None else None


def score(
    r: Replay, edges: Edges, before: float, after: float, detour_days: float | None
) -> tuple[Range | None, str]:
    if r.kind == "out_of_scope":
        return None, "not replayed"
    if r.kind == "detour":
        if detour_days is None:
            return None, "not replayed"
        transit = {
            "bab_el_mandeb": Transit(
                flow_mbd=r.detour_mbd or 0,
                rerouted_mbd=r.detour_mbd or 0,
                blocked_mbd=0,
                added_days=detour_days,
                importers=0,
            )
        }
        res = run(
            edges, closed=["bab_el_mandeb"], base_brent_usd=before, months=r.months, transit=transit
        )
    else:
        res = run(
            edges, closed=[], base_brent_usd=before, observed_loss_mbd=r.loss_mbd, months=r.months
        )
    price = res.step("crude_benchmarks").value
    if price is None:
        return None, "not replayed"
    actual = (after / before - 1) * 100
    verdict = (
        "inside" if price.p10 <= actual <= price.p90 else "above" if actual > price.p90 else "below"
    )
    return price, verdict


async def replays(db: AsyncSession) -> list[ReplayResult]:
    edges = await _edges(db)
    transit = await _transit(db)
    detour_days = transit["bab_el_mandeb"].added_days if "bab_el_mandeb" in transit else None
    out: list[ReplayResult] = []
    for r in REPLAYS:
        before, after = await _brent(db, r.before), await _brent(db, r.after)
        if before is None or after is None:
            out.append(
                ReplayResult(
                    replay=r,
                    brent_before=before,
                    brent_after=after,
                    actual_pct=None,
                    predicted=None,
                    verdict="no price data",
                )
            )
            continue
        predicted, verdict = score(r, edges, before, after, detour_days)
        out.append(
            ReplayResult(
                replay=r,
                brent_before=round(before, 2),
                brent_after=round(after, 2),
                actual_pct=round((after / before - 1) * 100, 1),
                predicted=predicted,
                verdict=verdict,
            )
        )
    return out
