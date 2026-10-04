# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Compare: rebasing several series to 100 at a common start."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from atlas_core.compare import rebase
from atlas_core.pipelines.reads import SeriesSummary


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
