# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The fitted stock effect: deviation from the five-year normal, the price fit (recovered from
synthetic data, and blind to 2026), the OECD share of a world draw, and observed draws."""

from __future__ import annotations

import math
from datetime import date
from itertools import pairwise

import numpy as np

from atlas_core.causal.stocks import deviation, fit, observed_draw


def _months(start: int, end: int) -> list[date]:
    return [date(y, m, 1) for y in range(start, end + 1) for m in range(1, 13)]


Series = dict[date, float]


def _synthetic(beta: float, *, shock_2026: float = 0.0) -> tuple[Series, Series, Series]:
    """Stocks wander; Brent moves by `beta` log-points per 100 Mb of stocks below normal (plus
    noise); world draws are three times the OECD change."""
    rng = np.random.default_rng(1)
    stocks: dict[date, float] = {}
    level = 2800.0
    for d in _months(2003, 2026):
        level += rng.normal(0, 25)
        stocks[d] = level
    dev = deviation(stocks)
    brent = {d: 70 * math.exp(-beta * dev.get(d, 0.0) / 100 + rng.normal(0, 0.02)) for d in stocks}
    for d in brent:
        if d.year == 2026:
            brent[d] *= math.exp(shock_2026)
    withdrawals: Series = {}
    months = sorted(stocks)
    for prev, d in pairwise(months):
        withdrawals[d] = (stocks[prev] - stocks[d]) * 3 / 30.4
    return stocks, brent, withdrawals


def test_deviation_is_against_the_same_month_over_five_years() -> None:
    stocks = {date(y, 3, 1): 100.0 + y - 2020 for y in range(2015, 2021)}
    assert deviation(stocks) == {date(2020, 3, 1): 3.0}  # 105 - mean(100..104 shifted) = 3


def test_the_fit_recovers_the_slope_and_ignores_2026() -> None:
    calm = fit(*_synthetic(0.16))
    shocked = fit(*_synthetic(0.16, shock_2026=0.5))
    assert calm is not None
    assert abs(calm.beta[1] - 0.16) < 0.02
    assert calm.beta[0] <= calm.beta[1] <= calm.beta[2]
    assert shocked == calm  # 2026 is out of sample
    assert calm.oecd_share[0] < 0.4  # world draws were three times the OECD change


def test_too_little_history_is_no_fit() -> None:
    stocks, brent, withdrawals = _synthetic(0.16)
    short = {d: v for d, v in stocks.items() if d.year >= 2020}
    assert fit(short, brent, withdrawals) is None


def test_observed_draw_is_the_fall_against_normal() -> None:
    stocks = dict.fromkeys(_months(2019, 2026), 2800.0)
    stocks[date(2026, 3, 1)] = 2750.0
    stocks[date(2026, 4, 1)] = 2700.0
    draw = observed_draw(stocks, date(2026, 2, 28), (date(2026, 3, 1), date(2026, 4, 30)))
    assert draw == 75.0
