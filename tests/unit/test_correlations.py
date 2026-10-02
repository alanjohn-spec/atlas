# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The correlation engine against known truth (synthetic, seeded): planted relationships are
recovered with the right lag, independent series are not "discovered", trending levels do not
create spurious correlation, and false-discovery control holds over many null pairs."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pytest

from atlas_core.correlations.engine import (
    Params,
    SeriesInput,
    _date_of,
    _index,
    align,
    benjamini_hochberg,
    effective_n,
    scan,
    scan_pair,
)

RNG = np.random.default_rng(20261002)


def months(n: int, start: date = date(2000, 1, 1)) -> list[date]:
    out, d = [], start
    for _ in range(n):
        out.append(d)
        d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    return out


def price(key: str, returns: np.ndarray, dates: list[date], base: float = 50.0) -> SeriesInput:
    levels = base * np.exp(np.cumsum(returns))
    return SeriesInput(
        key=key,
        name=key,
        frequency="monthly",
        kind="price",
        aggregation="mean",
        points=[(d, float(v)) for d, v in zip(dates, levels, strict=True)],
    )


def test_planted_same_period_relationship_is_found() -> None:
    n = 240
    shocks = RNG.normal(0, 0.05, n)
    a = price("A", shocks, months(n))
    b = price("B", 0.8 * shocks + RNG.normal(0, 0.03, n), months(n))
    rel = scan([a, b])[0]
    assert rel.status == "discovered"
    assert rel.lag == 0
    assert rel.r_pearson is not None
    assert rel.r_pearson > 0.75
    assert rel.ci_low is not None
    assert rel.ci_low > 0.6
    assert rel.stable is True
    assert rel.transformation == {"A": "log change", "B": "log change"}


def test_planted_lag_is_recovered_with_direction() -> None:
    n = 300
    shocks = RNG.normal(0, 0.05, n)
    a = price("A", shocks, months(n))
    lagged = np.concatenate([RNG.normal(0, 0.05, 2), shocks[:-2]])  # B follows A by 2 months
    b = price("B", 0.9 * lagged + RNG.normal(0, 0.02, n), months(n))
    rel = scan_pair(a, b, Params())
    assert rel.lag == 2  # positive lag: leader (A) leads follower (B)
    assert rel.lag_margin is not None
    assert rel.lag_margin > 0.3  # the right lag stands out clearly


def test_independent_series_are_not_discovered() -> None:
    n = 240
    a = price("A", RNG.normal(0, 0.05, n), months(n))
    b = price("B", RNG.normal(0, 0.05, n), months(n))
    assert scan([a, b])[0].status == "not_significant"


def test_trending_levels_do_not_create_spurious_correlation() -> None:
    # Two independent random walks with strong drifts: their LEVELS correlate strongly,
    # their changes do not. The engine must only ever look at changes.
    n = 240
    a = price("A", 0.01 + RNG.normal(0, 0.03, n), months(n))
    b = price("B", 0.01 + RNG.normal(0, 0.03, n), months(n))
    levels_a = np.array([v for _, v in a.points])
    levels_b = np.array([v for _, v in b.points])
    assert np.corrcoef(levels_a, levels_b)[0, 1] > 0.8
    assert scan([a, b])[0].status == "not_significant"


def test_false_discovery_control_over_many_null_pairs() -> None:
    n = 150
    series = [price(f"S{i}", RNG.normal(0, 0.05, n), months(n)) for i in range(16)]  # 120 pairs
    results = scan(series)
    assert len(results) == 120
    assert sum(r.status == "discovered" for r in results) == 0
    raw_hits = sum((r.p_value or 1) < 0.05 for r in results)
    assert raw_hits > 0, "without correction some null pairs would look significant"


def test_small_samples_report_nothing() -> None:
    a = price("A", RNG.normal(0, 0.05, 20), months(20))
    b = price("B", RNG.normal(0, 0.05, 20), months(20))
    rel = scan([a, b])[0]
    assert rel.status == "insufficient_data"
    assert rel.r_pearson is None


def test_frequencies_are_aligned_to_the_coarser_series() -> None:
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(800)]
    workdays = [d for d in days if d.weekday() < 5]
    daily = SeriesInput(
        key="D",
        name="D",
        frequency="daily",
        kind="price",
        aggregation="mean",
        points=[(d, 100 + i * 0.1) for i, d in enumerate(workdays)],
    )
    stock = SeriesInput(
        key="S",
        name="S",
        frequency="daily",
        kind="stock",
        aggregation="last",
        points=[(d, 1000 + i) for i, d in enumerate(workdays)],
    )
    monthly = SeriesInput(
        key="M",
        name="M",
        frequency="monthly",
        kind="price",
        aggregation="mean",
        points=[(d, 1.0) for d in months(26, date(2020, 1, 1))],
    )
    values, how = align(daily, "monthly")
    assert how == "daily -> monthly mean"
    jan = [100 + i * 0.1 for i, d in enumerate(workdays) if d.month == 1 and d.year == 2020]
    assert values[date(2020, 1, 1)] == pytest.approx(float(np.mean(jan)))
    _, how_stock = align(stock, "monthly")
    assert how_stock == "daily -> monthly end of period"
    with pytest.raises(ValueError, match="finer"):
        align(monthly, "daily")
    rel = scan_pair(daily, monthly, Params())
    assert rel.frequency == "monthly"


def test_rates_use_first_differences() -> None:
    n = 120
    rate = SeriesInput(
        key="Y",
        name="Y",
        frequency="monthly",
        kind="rate",
        aggregation="mean",
        points=[(d, 3 + 0.1 * math.sin(i)) for i, d in enumerate(months(n))],
    )
    other = price("P", RNG.normal(0, 0.05, n), months(n))
    assert scan_pair(rate, other, Params()).transformation["Y"] == "first difference"


def test_index_round_trip_and_helpers() -> None:
    for freq, d in (("monthly", date(2026, 8, 1)), ("daily", date(2026, 10, 2))):
        assert _date_of(_index(d, freq), freq) == d  # type: ignore[arg-type]
    assert benjamini_hochberg([0.01, 0.04, 0.03, 0.5]) == pytest.approx(
        [0.04, 0.0533333, 0.0533333, 0.5]
    )
    x = np.cumsum(RNG.normal(size=200))  # strongly autocorrelated
    assert effective_n(x, x) < 60


def test_exact_zero_p_values_survive_the_fdr_step() -> None:
    # Regression: a p-value of exactly 0.0 (overwhelming evidence) once became q = 1.0.
    n = 400
    shocks = RNG.normal(0, 0.05, n)
    a = price("A", shocks, months(n))
    b = price("B", shocks + RNG.normal(0, 0.001, n), months(n))
    rel = scan([a, b])[0]
    assert rel.p_value == 0.0
    assert rel.q_value == 0.0
    assert rel.status == "discovered"


def test_effective_n_never_exceeds_n() -> None:
    alternating = np.array([1.0, -1.0] * 100)
    assert effective_n(alternating, alternating) <= len(alternating)


def test_a_single_shared_spike_is_not_a_discovery() -> None:
    # Two independent series that share one enormous move (April 2020). Unclipped, Pearson was
    # pulled above 0.4 by that one point; extreme changes are now clipped at 5 robust SD, and
    # the rank correlation must agree in any case.
    n = 200
    ra, rb = RNG.normal(0, 0.02, n), RNG.normal(0, 0.02, n)
    ra[120] = rb[120] = 0.9
    rel = scan([price("A", ra, months(n)), price("B", rb, months(n))])[0]
    assert rel.r_pearson is not None
    assert rel.r_pearson < 0.3
    assert "extreme changes clipped" in rel.transformation["A"]
    assert rel.r_spearman is not None
    assert abs(rel.r_spearman) < 0.2
    assert rel.status == "not_significant"


def test_controls_are_tested_against_real_series_only() -> None:
    n = 120
    real = [price(f"R{i}", RNG.normal(0, 0.05, n), months(n)) for i in range(3)]
    controls = [price(f"C{i}", RNG.normal(0, 0.05, n), months(n)) for i in range(2)]
    pairs = {(r.leader, r.follower) for r in scan(real, controls=controls)}
    assert len(pairs) == 3 + 6  # 3 real pairs + 2 controls x 3 real series
    assert ("C0", "C1") not in pairs
    assert ("C1", "C0") not in pairs


def test_a_negative_price_skips_one_change_instead_of_switching_the_whole_series() -> None:
    # Regression: WTI settled at -$37.63 on 20 April 2020. One undefined log change once
    # switched 40 years of WTI to level differences.
    n = 300
    a = price("A", RNG.normal(0, 0.02, n), months(n))
    points = list(a.points)
    points[150] = (points[150][0], -5.0)
    rel_series = a.model_copy(update={"points": points})
    values, _ = align(rel_series, "monthly")
    from atlas_core.correlations.engine import changes

    out, how = changes(values, rel_series, "monthly")
    assert how == "log change (2 undefined changes skipped)"
    assert len(out) == n - 1 - 2


def test_a_shared_calendar_cycle_is_not_a_relationship() -> None:
    # India LPG demand "moved with" US gas storage before v0.3: both have a yearly cycle, so
    # their raw month-on-month changes correlated although nothing links them.
    rng = np.random.default_rng(21)
    months = [date(2010 + i // 12, i % 12 + 1, 1) for i in range(180)]

    def seasonal(key: str, phase: float) -> SeriesInput:
        values = [
            1000
            * (1 + 0.15 * math.sin(2 * math.pi * (d.month + phase) / 12))
            * (1 + rng.normal(0, 0.02))
            for d in months
        ]
        return SeriesInput(
            key=key,
            name=key,
            frequency="monthly",
            kind="physical_flow",
            aggregation="sum",
            points=list(zip(months, values, strict=True)),
        )

    rel = scan_pair(seasonal("A", 0.0), seasonal("B", 2.0), Params())
    assert rel.r_pearson is not None
    assert abs(rel.r_pearson) < 0.3
    assert "calendar-month average removed" in rel.transformation["A"]
