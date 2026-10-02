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
import pytest

from atlas_core.signals.engine import SeriesData, adjacent, evaluate, fmt, recent
from atlas_core.signals.service import _shown, in_window, period_end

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


def test_adjacency_allows_holidays_but_not_gaps() -> None:
    assert adjacent(date(2026, 9, 25), date(2026, 9, 28), "daily")  # Friday to Monday
    assert adjacent(date(2026, 12, 24), date(2026, 12, 28), "daily")  # Christmas
    assert not adjacent(date(2026, 9, 1), date(2026, 9, 15), "daily")
    assert adjacent(date(2026, 9, 12), date(2026, 9, 19), "weekly")
    assert not adjacent(date(2026, 9, 5), date(2026, 9, 19), "weekly")
    assert adjacent(date(2025, 12, 1), date(2026, 1, 1), "monthly")
    assert not adjacent(date(2022, 3, 1), date(2023, 4, 1), "monthly")


def test_a_gap_in_the_data_is_never_read_as_one_move() -> None:
    # PPAC's Indian basket has no FY 2022-23: March 2022 is followed by April 2023.
    rng = np.random.default_rng(3)
    before = list(80 * np.exp(np.cumsum(rng.normal(0, 0.03, 60))))
    points = [(date(2018 + i // 12, i % 12 + 1, 1), float(v)) for i, v in enumerate(before)]
    assert points[-1][0] == date(2022, 12, 1)
    jump = (date(2024, 2, 1), before[-1] * 1.6)
    meta = {
        "key": "ICB",
        "name": "Indian basket",
        "frequency": "monthly",
        "kind": "price",
        "unit": "usd_bbl",
        "unit_symbol": "$/bbl",
    }
    gapped = SeriesData.model_validate({**meta, "points": [*points, jump]})
    assert evaluate(gapped) is None  # no "rose 60% in a month" across a 14-month gap
    follow = (date(2024, 3, 1), jump[1] * 1.01)
    sig = evaluate(SeriesData.model_validate({**meta, "points": [*points, jump, follow]}))
    assert sig is not None
    assert sig.severity in {"none", "low"}  # the jump across the gap is not in the history
    assert sig.sample_size == len(points) - 1


def test_the_feed_window_allows_for_publication_lag() -> None:
    since = date(2026, 9, 3)  # "last 30 days" on 3 October
    assert period_end(date(2026, 8, 1), "monthly") == date(2026, 8, 31)
    assert period_end(date(2026, 12, 1), "monthly") == date(2026, 12, 31)
    assert in_window(date(2026, 8, 1), "monthly", since)  # August, published mid-September
    assert not in_window(date(2026, 6, 1), "monthly", since)
    assert in_window(date(2026, 8, 29), "weekly", since)
    assert not in_window(date(2026, 8, 1), "daily", since)


def test_words_follow_the_score_after_an_abnormal_year() -> None:
    # A stock judged on its level: the 5-year same-month average is dragged down by two
    # abnormal years, so a reading below every normal year sat above the average. It was
    # headlined "notably high" with a robust score of -2.2 (India jet fuel, August 2026).
    rng = np.random.default_rng(11)
    points: list[tuple[date, float]] = []
    for i in range(12 * 7 + 4):  # April 2019 .. July 2026
        d = date(2019 + (i + 3) // 12, (i + 3) % 12 + 1, 1)
        normal = 800 + rng.normal(0, 12)
        points.append((d, normal * (0.35 if date(2020, 4, 1) <= d < date(2021, 10, 1) else 1)))
    points.append((date(2026, 8, 1), 726.0))
    sig = evaluate(
        SeriesData(
            key="STK",
            name="Storage",
            frequency="monthly",
            kind="stock",
            unit="kt",
            unit_symbol="kt",
            points=points,
        )
    )
    assert sig is not None
    assert sig.basis == "level"
    assert sig.robust_score is not None
    assert sig.robust_score < 0
    assert sig.direction == "down"
    assert " low " in sig.headline
    assert sig.baseline_value is not None
    assert sig.baseline_value > 726  # the median of the same month, not the dragged average


def india_flow(augusts: dict[int, float], growth: float, name: str) -> SeriesData:
    r"""Monthly flow growing \`growth\` a year with a mild season, ending at the given Augusts."""
    rng = np.random.default_rng(5)
    points: list[tuple[date, float]] = []
    for year in range(2019, 2027):
        for month in range(1, 13):
            d = date(year, month, 1)
            if d > date(2026, 8, 1):
                break
            if month == 8 and year in augusts:
                points.append((d, augusts[year]))
                continue
            base = 1000 * (1 + growth) ** (year - 2019 + month / 12)
            points.append((d, base * (1 + 0.05 * math.sin(month)) * (1 + rng.normal(0, 0.015))))
    return SeriesData(
        key=name,
        name=name,
        frequency="monthly",
        kind="physical_flow",
        unit="kt",
        unit_symbol="kt",
        points=points,
    )


def test_a_growing_flow_is_judged_on_its_year_on_year_change() -> None:
    usual = india_flow({2025: 1000 * 1.07**6.7, 2026: 1000 * 1.07**7.7}, 0.07, "Petrol")
    sig = evaluate(usual)
    assert sig is not None
    assert sig.basis == "year_on_year"
    assert sig.severity in {"none", "low"}  # +7% on a year earlier is its normal growth
    broken = india_flow({2025: 1000 * 1.07**6.7, 2026: 1000 * 1.07**6.7 * 0.83}, 0.07, "LPG")
    sig = evaluate(broken)
    assert sig is not None
    assert sig.severity == "high"  # -17% on a year earlier, against +7% normally
    assert sig.direction == "down"
    assert "weak" in sig.headline
    assert "-17.0% on a year earlier" in sig.headline
    assert sig.baseline_value == pytest.approx(1000 * 1.07**6.7)


def test_a_filtered_story_says_how_much_of_it_is_shown() -> None:
    head = "Several places crude oil: 9 related moves in September 2026"
    assert _shown(head, 3) == "Several places crude oil: 3 of 9 related moves in September 2026"
    assert _shown(head, 9) == head
