# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""How much low inventories add to the crude price (causation-map plan, D15/E17 follow-up).

No source ATLAS found puts a number on "low stocks make the same loss move prices more", so the
size is fitted from public data, not cited: EIA's monthly OECD commercial stocks (crude and other
liquids) against the same month's average over the five years before (the "deviation"), and
Brent. The fit is on six-month changes (a fit on levels mostly measures trends), only on
FIT_FROM..FIT_TO, so 2026 is out of sample and the replays test it rather than tune it. Its range
is the 10th-90th percentile of a moving-block bootstrap: overlapping six-month changes are
correlated, so resampling single months would make the range look tighter than it is.

It is an association, not an experiment: demand shocks move both stocks and prices. Over
2010-2025 it is stable across sub-periods, which is why the engine uses it, labelled as fitted.

Stocks a scenario draws are world stocks; the share that shows in OECD commercial stocks is
fitted the same way, from twelve-month sums of EIA's world net withdrawals."""

from __future__ import annotations

import math
from datetime import date

import numpy as np
from pydantic import BaseModel, ConfigDict

FIT_FROM = 2010
FIT_TO = 2025
HORIZON = 6  # months: the change the price fit is made on
BLOCK = 12  # months per bootstrap block
DRAWS = 2000


class StockFit(BaseModel):
    """Brent's response to OECD commercial stocks, and the OECD share of a world draw."""

    model_config = ConfigDict(frozen=True)
    beta: tuple[float, float, float]  # log-points of Brent per 100 Mb below normal: p10, p50, p90
    r: float  # correlation of the six-month changes
    n: int
    oecd_share: tuple[float, float]  # share of a world stock draw seen in OECD commercial stocks
    period: str


def _month(d: date) -> int:
    return d.year * 12 + d.month - 1


def deviation(stocks: dict[date, float]) -> dict[date, float]:
    """Each month's stocks less the same month's average over the five years before."""
    by_m = {_month(d): v for d, v in stocks.items()}
    out: dict[date, float] = {}
    for d, v in stocks.items():
        prior = [by_m.get(_month(d) - 12 * k) for k in range(1, 6)]
        if all(p is not None for p in prior):
            out[d] = v - float(np.mean([p for p in prior if p is not None]))
    return out


def _changes(dev: dict[date, float], brent: dict[date, float]) -> tuple[np.ndarray, np.ndarray]:
    d_by = {_month(d): v for d, v in dev.items()}
    b_by = {_month(d): v for d, v in brent.items() if v > 0}
    xs: list[float] = []
    ys: list[float] = []
    for m in sorted(d_by):
        p = m - HORIZON
        if not (FIT_FROM * 12 <= m < (FIT_TO + 1) * 12):
            continue
        if p in d_by and m in b_by and p in b_by:
            xs.append((d_by[m] - d_by[p]) / 100.0)
            ys.append(math.log(b_by[m] / b_by[p]))
    return np.array(xs), np.array(ys)


def _slope(x: np.ndarray, y: np.ndarray) -> float:
    xc = x - x.mean()
    return float((xc * (y - y.mean())).sum() / (xc * xc).sum())


def fit(
    stocks: dict[date, float],
    brent: dict[date, float],
    withdrawals: dict[date, float],
    *,
    seed: int = 7,
) -> StockFit | None:
    """None when the loaded history is too short to fit (fewer than five years of changes)."""
    x, y = _changes(deviation(stocks), brent)
    if len(x) < 60:
        return None
    rng = np.random.default_rng(seed)
    starts = len(x) - BLOCK + 1
    betas = []
    for _ in range(DRAWS):
        idx = np.concatenate(
            [np.arange(s, s + BLOCK) for s in rng.integers(0, starts, len(x) // BLOCK + 1)]
        )[: len(x)]
        betas.append(-_slope(x[idx], y[idx]))  # stocks below normal -> price up
    p10, p50, p90 = (float(np.percentile(betas, q)) for q in (10, 50, 90))
    return StockFit(
        beta=(round(p10, 4), round(p50, 4), round(p90, 4)),
        r=round(float(np.corrcoef(x, y)[0, 1]), 2),
        n=len(x),
        oecd_share=oecd_share(stocks, withdrawals),
        period=f"{FIT_FROM}-{FIT_TO}",
    )


def oecd_share(stocks: dict[date, float], withdrawals: dict[date, float]) -> tuple[float, float]:
    """(slope, ratio of absolute sums) of twelve-month OECD commercial stock changes on twelve-month
    world net withdrawals, FIT_FROM..FIT_TO: two fair readings of one share, used as its range."""
    s_by = {_month(d): v for d, v in stocks.items()}
    w_by = {_month(d): (v, d) for d, v in withdrawals.items()}
    ws: list[float] = []
    os_: list[float] = []
    for m in range(FIT_FROM * 12 + 12, (FIT_TO + 1) * 12):
        window = [w_by.get(k) for k in range(m - 11, m + 1)]
        if m not in s_by or m - 12 not in s_by or any(w is None for w in window):
            continue
        ws.append(sum(w[0] * _days(w[1]) for w in window if w))
        os_.append(s_by[m - 12] - s_by[m])
    if len(ws) < 24:
        return (0.0, 0.0)
    w, o = np.array(ws), np.array(os_)
    readings = sorted([float(np.polyfit(w, o, 1)[0]), float(np.abs(o).sum() / np.abs(w).sum())])
    return (round(readings[0], 2), round(readings[1], 2))


def _days(d: date) -> int:
    nxt = date(d.year + d.month // 12, d.month % 12 + 1, 1)
    return (nxt - date(d.year, d.month, 1)).days


def observed_draw(stocks: dict[date, float], before: date, after: tuple[date, date]) -> float:
    """How far OECD stocks fell against normal from the month before an event to the average of
    the months scored (million barrels; negative if they rose). Replays feed this observed draw,
    as they feed the observed supply loss."""
    dev = {_month(d): v for d, v in deviation(stocks).items()}
    start = dev.get(_month(before))
    months = [dev.get(m) for m in range(_month(after[0]), _month(after[1]) + 1)]
    seen = [v for v in months if v is not None]
    if start is None or not seen:
        return 0.0
    return start - float(np.mean(seen))
