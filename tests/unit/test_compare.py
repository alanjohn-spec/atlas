# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Compare: rebasing several series to 100 at a common start."""

from __future__ import annotations

import uuid
from datetime import date

import numpy as np
import pytest

from atlas_core.compare import co_move, rebase
from atlas_core.correlations.engine import SeriesInput
from atlas_core.pipelines.reads import SeriesSummary
from atlas_core.relationships.wording import RelationshipClass, overstates


def _summary(name: str, frequency: str = "daily") -> SeriesSummary:
    return SeriesSummary(
        id=uuid.uuid4(),
        name=name,
        dataset_id="d",
        metric_id="m",
        metric_name="m",
        entity_id=uuid.uuid4(),
        entity_name="e",
        unit="usd_bbl",
        frequency=frequency,
        price_type=None,
        venue_or_benchmark=None,
        latest_period=None,
        latest_value=None,
        is_demo=False,
    )


def test_every_series_starts_at_100_on_a_common_start() -> None:
    oil = [(date(2024, 1, d), 70.0 + d) for d in range(1, 31)]
    gold = [(date(2024, 1, d), 2000.0) for d in range(10, 31)]  # starts later
    start, out = rebase([(_summary("Oil"), oil), (_summary("Gold"), gold)])
    assert start == date(2024, 1, 10)  # the latest first date: nobody is measured longer
    assert [c.status for c in out] == ["ok", "ok"]
    assert out[0].base_period == date(2024, 1, 10)
    assert out[0].base_value == 80.0
    assert out[0].points[0].index == pytest.approx(100.0)
    assert out[1].points[0].index == pytest.approx(100.0)
    assert out[0].points[-1].index == pytest.approx(100 * 100 / 80)
    assert out[0].change_pct == pytest.approx(25.0)
    assert out[0].points[-1].value == 100.0  # the stored value travels with its index


def test_monthly_series_rebases_at_its_first_month_after_the_start() -> None:
    daily = [(date(2024, 1, d), 50.0) for d in range(5, 31)]
    monthly = [(date(2023, 12, 1), 10.0), (date(2024, 1, 1), 11.0), (date(2024, 2, 1), 12.1)]
    start, out = rebase([(_summary("Daily"), daily), (_summary("Monthly", "monthly"), monthly)])
    assert start == date(2024, 1, 5)
    assert out[1].base_period == date(2024, 2, 1)  # first value on or after the common start
    assert out[1].change_pct == pytest.approx(0.0)


def test_zero_or_negative_base_and_empty_series_say_why() -> None:
    wti = [(date(2020, 4, 20), -37.63), (date(2020, 4, 21), 10.01)]
    empty: list[tuple[date, float]] = []
    start, out = rebase([(_summary("WTI"), wti), (_summary("Nothing"), empty)])
    assert start == date(2020, 4, 20)
    assert out[0].status == "not_rebasable"
    assert out[0].reason is not None
    assert "-37.63" in out[0].reason
    assert out[0].points == []
    assert out[1].status == "no_data"


def _walk(returns: list[float], name: str, kind: str = "price") -> SeriesInput:
    from datetime import timedelta

    days: list[date] = []
    d = date(2023, 1, 2)
    while len(days) < len(returns):
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    level = 100 * np.exp(np.cumsum(returns))
    return SeriesInput(
        key=name,
        name=name,
        frequency="daily",
        kind=kind,
        aggregation="last" if kind == "index" else "mean",
        points=[(day, float(v)) for day, v in zip(days, level, strict=True)],
    )


def test_co_movement_measures_the_opposite_move_in_percent() -> None:
    rng = np.random.default_rng(5)
    oil = rng.normal(0, 0.02, 700)
    equity = -0.1 * oil + rng.normal(0, 0.001, 700)  # about -1% per +10% oil
    got = co_move(
        _walk(list(oil), "Oil"),
        _walk(list(equity), "Equity", "index"),
        start=date(2023, 1, 2),
        other_id=uuid.uuid4(),
    )
    assert got.status == "ok"
    assert got.frequency == "weekly"
    assert got.r_pearson is not None
    assert got.r_pearson < -0.6
    assert got.clear is True
    assert got.per_10pct == pytest.approx(-1.0, abs=0.3)
    assert got.when_up is not None
    assert got.when_down is not None
    assert got.when_up.reference_avg_pct > 5
    assert got.when_up.other_avg_pct < 0
    assert got.when_down.other_avg_pct > 0
    assert got.sentence is not None
    assert "moved opposite to Oil" in got.sentence
    assert not overstates(got.sentence, RelationshipClass.STATISTICAL)


def test_co_movement_refuses_a_thin_overlap_and_says_why() -> None:
    rng = np.random.default_rng(1)
    got = co_move(
        _walk(list(rng.normal(0, 0.01, 60)), "A"),
        _walk(list(rng.normal(0, 0.01, 60)), "B"),
        start=date(2023, 1, 2),
        other_id=uuid.uuid4(),
    )
    assert got.status == "insufficient"
    assert got.reason is not None
    assert "longer period" in got.reason


def test_country_change_compares_the_chosen_span_and_end_year() -> None:
    from atlas_core.country_measures import change

    years = {1985: 772.6, 2015: 1322.9, 2020: 1396.4, 2024: 1450.9, 2025: 1463.9}
    forty = change(years, 40, None)
    assert forty is not None
    assert forty[:2] == (1985, 2025)
    assert forty[4] == pytest.approx((1463.9 / 772.6 - 1) * 100)
    five = change(years, 5, 2020)
    assert five is not None
    assert five[:4] == (2015, 2020, 1322.9, 1396.4)
    assert five[4] == pytest.approx(5.556, abs=1e-3)
    assert change(years, 3, None) is None  # 2022 missing: no comparison, not a guess
    assert change(years, 1, 2030) is None


def test_country_growth_and_migration_use_the_span() -> None:
    from atlas_core.country_measures import average, migration

    growth = {2021: 1.0, 2022: 2.0, 2023: 3.0}
    assert average(growth, 1, 2023) == 3.0
    assert average(growth, 3, 2023) == pytest.approx(2.0)
    assert average(growth, 5, 2023) is None  # 2019-2020 missing: no average, not a guess

    moves = {2021: 100.0, 2022: -40.0, 2023: 60.0}
    pops = {2020: 10_000.0, 2022: 12_000.0}
    three = migration(moves, pops, 3, 2023)
    assert three is not None
    assert three[:2] == (2021, 120.0)
    assert three[2] == pytest.approx(12.0)  # per 1,000 of the 2020 population
    one = migration(moves, pops, 1, 2023)
    assert one is not None
    assert one[:2] == (2023, 60.0)
    assert one[2] == pytest.approx(5.0)
    assert migration(moves, pops, 5, 2023) is None
