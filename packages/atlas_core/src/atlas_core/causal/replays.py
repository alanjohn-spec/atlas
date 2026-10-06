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
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.scenario import Edges, Range, Stocks, Transit, run
from atlas_core.causal.scenario_service import (
    _edges,
    _transit,
    fit_stocks,
    stock_history,
    stocks_for,
)
from atlas_core.causal.stocks import observed_draw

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
    closed: list[str] = []  # chokepoints shut (decides which spare capacity is trapped)
    spare_month: date | None = None  # EIA's spare capacity in this month is the buffer
    spare_lost_mbd: float = 0.0  # spare capacity the event itself took out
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
        spare_month=date(2019, 8, 1),
        spare_lost_mbd=1.0,
        input_note="Abqaiq processing fell from about 7.0 to 2.0 million b/d for about two weeks.",
        reading=(
            "Inside. Spare capacity outside the attacked plants (OPEC's 2.2 million b/d less the 1 "
            "million b/d the attack took out) covered part of the loss, and the outage was known "
            "to be short. Brent was back near $62 within two weeks."
        ),
        evidence=["eia-abqaiq-2019", "eia-abqaiq-restored-2019", "eia-steo-2019-10"],
    ),
    Replay(
        id="hormuz-2026-marjun",
        name="Hormuz closure, March-June 2026",
        kind="supply_loss",
        before=(date(2026, 2, 1), date(2026, 2, 28)),
        after=(date(2026, 3, 1), date(2026, 6, 30)),
        loss_mbd=9.435,
        months=4,
        closed=["hormuz"],
        spare_month=date(2026, 2, 1),
        input_note="EIA's estimate of shut-in Gulf crude production, March-June average.",
        reading=(
            "Inside: a long, physical loss is what the elasticity model describes, and the stocks "
            "drawn by then (about 70 million barrels below normal in the OECD, on average) add a "
            "little. OPEC's spare capacity (2.2 million b/d) was almost all in the Gulf, so it "
            "could not help."
        ),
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
        closed=["hormuz"],
        spare_month=date(2026, 2, 1),
        input_note="EIA's estimate of shut-in Gulf crude production in August.",
        reading=(
            "Below the range once stocks are counted: OECD stocks were already about 150 million "
            "barrels below normal, which the fitted stock effect turns into a large rise, but "
            "Brent did not price it until September. Without the stock effect August was inside "
            "and September above: the market's response to stocks came late and all at once, "
            "while the fit is linear and immediate. Both misses are kept rather than tuning the "
            "fit on 2026."
        ),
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
        closed=["hormuz"],
        spare_month=date(2026, 2, 1),
        input_note="EIA's forecast shut-ins for the third quarter.",
        reading=(
            "Inside once stocks are counted: after seven months world inventories had fallen "
            "about 400 million barrels (OECD commercial stocks about 190 million below normal), "
            "and the fitted stock effect (2010-2025 data, so 2026 is out of sample) adds the "
            "rise the flow loss alone missed. Spare capacity does not help here: almost all of "
            "it was behind Hormuz."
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
        spare_month=date(2023, 11, 1),
        input_note="Flows round the Cape of Good Hope rose 3.2 million b/d (6.0 to 9.2) in 2024.",
        reading=(
            "Inside once normal movement is allowed for: with 3.2 million b/d of OPEC spare "
            "capacity able to reach the market, the engine expects no crude price rise from oil "
            "held longer at sea; Brent drifted down 2.9% on other news. The detour showed up in "
            "freight costs, which the engine does not price."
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
    normal_move_pct: float | None  # median Brent move over the same horizon, before the event
    verdict: Literal[
        "inside",
        "inside, within normal movement",
        "above",
        "below",
        "not replayed",
        "no price data",
    ]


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
    r: Replay,
    edges: Edges,
    before: float,
    after: float,
    detour_days: float | None,
    spare: tuple[float, float] = (0.0, 0.0),
    normal: float = 0.0,
    stocks: Stocks | None = None,
) -> tuple[Range | None, str]:
    """`spare`: (OPEC spare capacity, the part in the Middle East) in the event's month."""
    total, gulf = spare
    spare_mbd = max(total - r.spare_lost_mbd, 0.0)
    behind_hormuz = max(gulf - r.spare_lost_mbd, 0.0)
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
            edges,
            closed=["bab_el_mandeb"],
            base_brent_usd=before,
            months=r.months,
            transit=transit,
            spare_mbd=spare_mbd,
            spare_behind_hormuz_mbd=behind_hormuz,
            stocks=stocks,
        )
    else:
        res = run(
            edges,
            closed=r.closed,
            base_brent_usd=before,
            observed_loss_mbd=r.loss_mbd,
            months=r.months,
            spare_mbd=spare_mbd,
            spare_behind_hormuz_mbd=behind_hormuz,
            stocks=stocks,
        )
    price = res.step("crude_benchmarks").value
    if price is None:
        return None, "not replayed"
    actual = (after / before - 1) * 100
    return price, verdict_for(actual, price, normal)


def verdict_for(actual: float, price: Range, normal: float) -> str:
    """Inside the range; or inside once normal market movement is allowed for (other news moves
    the price too); otherwise above or below."""
    if price.p10 <= actual <= price.p90:
        return "inside"
    if price.p10 - normal <= actual <= price.p90 + normal:
        return "inside, within normal movement"
    return "above" if actual > price.p90 else "below"


async def spare_in(db: AsyncSession, month: date) -> tuple[float, float]:
    """(OPEC spare capacity, Middle East part) in a month, from EIA STEO history."""
    rows = (
        await db.execute(
            text(
                """
                SELECT x.source_key, o.value FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = 'opec_spare_capacity' AND o.period_start = :m
                   AND x.source_key IN ('STEO.COPS_OPEC.M', 'STEO.COPS_OPEC_R05.M')
                """
            ),
            {"m": month},
        )
    ).all()
    found = {r.source_key: float(r.value) for r in rows}
    return found.get("STEO.COPS_OPEC.M", 0.0), found.get("STEO.COPS_OPEC_R05.M", 0.0)


async def normal_move(db: AsyncSession, r: Replay) -> float | None:
    """Median absolute Brent move over the event's horizon in the two years before it: daily
    changes for a one-day event, month-on-month changes of monthly averages otherwise."""
    daily = (r.after[1] - r.after[0]).days < 7
    rows = (
        await db.execute(
            text(
                """
                SELECT date_trunc(:grain, o.period_start)::date AS p, avg(o.value) AS v
                  FROM series x JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN data_sources s ON s.id = d.source_id AND NOT s.is_demo
                  JOIN entity_external_ids k ON k.entity_id = x.entity_id
                       AND k.scheme = 'atlas_commodity' AND k.value = 'brent'
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = 'crude_spot_price'
                   AND o.period_start >= CAST(:start AS date) - 730 AND o.period_start < :start
                 GROUP BY 1 ORDER BY 1
                """
            ),
            {"grain": "day" if daily else "month", "start": r.before[0]},
        )
    ).all()
    values = [float(x.v) for x in rows]
    moves = sorted(abs(b / a - 1) * 100 for a, b in pairwise(values) if a)
    return round(moves[len(moves) // 2], 1) if moves else None


async def replays(db: AsyncSession) -> list[ReplayResult]:
    edges = await _edges(db)
    transit = await _transit(db)
    detour_days = transit["bab_el_mandeb"].added_days if "bab_el_mandeb" in transit else None
    oecd, monthly_brent, withdrawals = await stock_history(db)
    found = fit_stocks(oecd, monthly_brent, withdrawals)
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
                    normal_move_pct=None,
                    verdict="no price data",
                )
            )
            continue
        spare = await spare_in(db, r.spare_month) if r.spare_month else (0.0, 0.0)
        normal = await normal_move(db, r)
        # Replays are fed the stock draw that happened, as they are fed the loss that happened.
        draw = observed_draw(oecd, r.before[1], r.after) if found else None
        predicted, verdict = score(
            r, edges, before, after, detour_days, spare, normal or 0.0, stocks_for(found, draw)
        )
        out.append(
            ReplayResult(
                replay=r,
                brent_before=round(before, 2),
                brent_after=round(after, 2),
                actual_pct=round((after / before - 1) * 100, 1),
                predicted=predicted,
                normal_move_pct=normal,
                verdict=verdict,
            )
        )
    return out
