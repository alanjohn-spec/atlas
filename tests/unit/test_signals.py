# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Signal engine against planted truth: anomalies planted in level and price series are
found with the right direction and severity, normal periods are not flagged, thin history
gives a change only, and every signal carries its calculation."""

from __future__ import annotations

import math
import re
from datetime import date, timedelta

import numpy as np

from atlas_core.signals.engine import SeriesData, evaluate, fmt, recent

RNG = np.random.default_rng(7)


def weekly_dates(n: int, end: date = date(2026, 9, 18)) -> list[date]:
    return [end - timedelta(weeks=n - 1 - i) for i in range(n)]


def stocks(n: int = 400, spike: float = 0.0) -> SeriesData:
    dates = weekly_dates(n)
    values = [
        440_000
        + 12_000 * math.sin(2 * math.pi * d.timetuple().tm_yday / 365.25)
        + RNG.normal(0, 4_500)
        for d in dates
    ]
    values[-1] += spike
    return SeriesData(
        key="STOCKS",
        name="US commercial crude oil stocks",
        frequency="weekly",
        kind="stock",
        unit="kbbl",
        unit_symbol="kb",
        points=list(zip(dates, values, strict=True)),
    )


def prices(n: int = 600, jump: float = 0.0) -> SeriesData:
    start = date(2024, 1, 1)
    dates = [
        start + timedelta(days=i) for i in range(n * 2) if (start + timedelta(days=i)).weekday() < 5
    ][:n]
    logp = np.log(3.0) + np.cumsum(RNG.normal(0, 0.03, n))
    values = list(np.exp(logp))
    values[-1] *= 1 + jump
    return SeriesData(
        key="HH",
        name="Henry Hub natural gas spot",
        frequency="daily",
        kind="price",
        unit="usd_mmbtu",
        unit_symbol="$/MMBtu",
        points=list(zip(dates, values, strict=True)),
    )


def test_planted_level_anomaly_is_found_against_the_seasonal_baseline() -> None:
    sig = evaluate(stocks(spike=35_000))
    assert sig is not None
    assert sig.signal_type == "ANOMALY"
    assert sig.basis == "level"
    assert sig.severity == "high"
    assert sig.direction == "up"
    assert sig.baseline_definition == "the same week in the previous 5 years"
    assert "unusually high" in sig.headline
    assert "standard deviations above" in sig.calculation
    assert "5 comparison values" in sig.calculation


def test_a_normal_week_is_not_flagged_high() -> None:
    sig = evaluate(stocks(spike=0.0))
    assert sig is not None
    assert sig.severity in {"none", "low", "notable"}


def test_planted_price_jump_is_judged_as_a_move_not_a_level() -> None:
    sig = evaluate(prices(jump=0.25))
    assert sig is not None
    assert sig.basis == "move"
    assert sig.severity == "high"
    assert sig.direction == "up"
    assert sig.headline.startswith("Henry Hub natural gas spot rose")
    assert "+25" in sig.headline or "+2" in sig.calculation


def test_thin_history_reports_a_change_and_says_why() -> None:
    sig = evaluate(stocks(n=30, spike=35_000))
    assert sig is not None
    assert sig.signal_type == "PERCENT_CHANGE"
    assert sig.score is None
    assert sig.severity == "none"
    assert "not yet enough history" in sig.explanation


def test_recent_evaluates_each_of_the_last_periods() -> None:
    sigs = recent(stocks(spike=35_000), periods=4)
    assert len(sigs) == 4
    assert [s.period_start for s in sigs] == sorted(s.period_start for s in sigs)
    assert sigs[-1].severity == "high"


def test_units_are_always_shown() -> None:
    assert fmt(440512.3, "kb") == "440,512 kb"
    assert fmt(89.53, "%") == "89.5%"
    assert fmt(3.123, "$/MMBtu") == "$3.12/MMBtu"
    assert fmt(70.0, "$/bbl") == "$70.00/bbl"


def test_seasonal_noise_rarely_produces_high_signals() -> None:
    # Regression: with only five same-week values, a tiny MAD by chance once turned ordinary
    # noise into "High" (robust scores above 20). The spread now comes from ~3 years of
    # seasonal deviations, so pure noise stays quiet.
    series = stocks(n=520)
    sigs = recent(series, periods=104)
    high = [s for s in sigs if s.severity == "high"]
    assert len(high) <= 2
    assert all(abs(s.robust_score or 0) < 6 for s in sigs)


def test_wording_names_periods_naturally() -> None:
    sig = evaluate(stocks(spike=35_000))
    assert sig is not None
    friday = sig.period_start + timedelta(days=6)
    assert f"in the week ending {friday.day} " in sig.headline
    falling = evaluate(prices(jump=-0.2))
    assert falling is not None
    assert re.search(r" fell \d+\.\d% on \d+ \w+ \d{4}$", falling.headline), falling.headline


def test_a_negative_price_does_not_turn_moves_into_level_differences() -> None:
    series = prices(n=600)
    points = list(series.points)
    points[300] = (points[300][0], -3.0)
    sig = evaluate(series.model_copy(update={"points": points}))
    assert sig is not None
    assert sig.basis == "move"
    assert "percentage change" in sig.calculation
    at_negative = evaluate(series.model_copy(update={"points": points[:301]}))
    assert at_negative is not None
    assert at_negative.signal_type == "PERCENT_CHANGE"  # undefined move: change only, no score
