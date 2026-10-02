# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Pipeline framework pieces that need no database: config validation, quality checks,
diff classification and freshness status."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from atlas_core.ontology.reference import load
from atlas_core.pipelines.framework.contracts import CanonicalRow, Window
from atlas_core.pipelines.framework.dataset_config import (
    DatasetConfig,
    Freshness,
    Quality,
    problems_against_reference,
)
from atlas_core.pipelines.framework.diff import Change, Staged, classify, counts
from atlas_core.pipelines.framework.freshness import Status, status
from atlas_core.pipelines.framework.quality import (
    Row,
    check_duplicates,
    check_null_rate,
    check_range,
    check_row_count,
    check_schema,
    check_spikes,
    check_units,
)

D = date(2026, 9, 1)


def config(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "eia_weekly_stocks",
        "name": "EIA weekly stocks",
        "adapter": "atlas_core.pipelines.adapters.energy.eia:EiaSeriesAdapter",
        "source": "atlas_demo",
        "licence": "atlas-demo",
        "country": "US",
        "cadence": "weekly",
        "frequency": "weekly",
        "schedule": "0 18 * * 3",
        "freshness": {"expected_every_days": 7, "late_after_days": 9, "stale_after_days": 21},
        "series": [
            {
                "source_key": "PET.WCESTUS1.W",
                "metric": "crude_stocks_commercial",
                "entity": {"scheme": "iso3166_1_alpha2", "value": "US"},
                "name": "US commercial crude stocks",
                "original_unit": "kbbl",
            }
        ],
    }
    base.update(overrides)
    return base


def test_valid_config_loads_and_matches_reference() -> None:
    cfg = DatasetConfig.model_validate(config())
    assert problems_against_reference(cfg, load()) == []


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"id": "Bad-Id"}, "pattern"),
        ({"schedule": "weekly"}, "cron"),
        ({"adapter": "no_colon"}, "ClassName"),
        (
            {"freshness": {"expected_every_days": 7, "late_after_days": 30, "stale_after_days": 9}},
            "late_after",
        ),
        ({"unknown_key": 1}, "Extra inputs"),
    ],
)
def test_bad_configs_fail_loudly(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        DatasetConfig.model_validate(config(**overrides))


def test_entity_selector_needs_exactly_one_way() -> None:
    bad = config()
    bad["series"][0]["entity"] = {"scheme": "iso", "value": "US", "source": "x", "natural_key": "y"}
    with pytest.raises(ValidationError, match="either"):
        DatasetConfig.model_validate(bad)


def test_reference_cross_checks() -> None:
    cfg = config(frequency="daily")
    cfg["series"].append(
        {
            "source_key": "RWTC",
            "metric": "crude_spot_price",
            "entity": {"scheme": "iso3166_1_alpha2", "value": "US"},
            "name": "WTI",
            "original_unit": "usd_bbl",
        }
    )
    cfg["series"].append(
        {
            "source_key": "X",
            "metric": "no_such_metric",
            "entity": {"scheme": "iso3166_1_alpha2", "value": "US"},
            "name": "X",
            "original_unit": "furlongs",
        }
    )
    problems = problems_against_reference(DatasetConfig.model_validate(cfg), load())
    assert any("must say which price" in p for p in problems)
    assert any("unknown metric" in p for p in problems)
    assert any("metric is weekly, dataset is daily" in p for p in problems)


def test_window_and_canonical_row_validate_order() -> None:
    with pytest.raises(ValidationError):
        Window(start=date(2026, 2, 1), end=date(2026, 1, 1))
    with pytest.raises(ValidationError):
        CanonicalRow(
            source_series_key="k",
            period_start=D,
            period_end=D - timedelta(days=1),
            value=1,
            original_unit="bbl",
        )


Q = Quality(min_value=0, max_value=1000, max_null_rate=0.1, spike_sigma=6, row_count_drop_pct=50)


def rows(*values: float | None) -> list[Row]:
    return [
        Row(series_key="s", period_start=D + timedelta(days=7 * i), value=v)
        for i, v in enumerate(values)
    ]


def test_range_null_duplicate_and_unit_checks() -> None:
    assert check_range(rows(1, 2, 3), Q).passed
    out = check_range(rows(1, -5, 2000), Q)
    assert not out.passed
    assert out.blocks_publish
    assert len(out.failing_keys) == 2

    assert check_null_rate(rows(1, 2, 3, 4, 5, 6, 7, 8, 9, 10, None), Q).passed  # 9.1%
    assert not check_null_rate(rows(1, None, None), Q).passed

    dup = [*rows(1), *rows(2)]
    assert not check_duplicates(dup).passed
    assert check_duplicates(rows(1, 2)).passed

    bad_unit = [Row(series_key="s", period_start=D, value=1, unit_ok=False)]
    assert not check_units(bad_unit).passed


def test_spikes_warn_but_do_not_block() -> None:
    history = {"s": [100.0 + (i % 5) for i in range(52)]}
    result = check_spikes(rows(102, 400), history, Q)
    assert not result.passed
    assert result.severity == "warn"
    assert not result.blocks_publish
    assert len(result.failing_keys) == 1
    assert check_spikes(rows(400), {"s": [100.0] * 5}, Q).passed  # too little history to judge


def test_row_count_drop_and_schema_drift() -> None:
    assert check_row_count(100, None, Q).passed
    assert check_row_count(60, 100, Q).passed
    assert not check_row_count(40, 100, Q).passed
    drift = check_schema([{"period", "value", "new_col"}], {"period", "value"}, {"period", "value"})
    assert drift.severity == "warn"
    assert not drift.passed
    broken = check_schema([{"period"}], {"period", "value"}, {"period", "value"})
    assert broken.blocks_publish


def test_diff_classifies_new_revised_unchanged() -> None:
    staged = [
        Staged(series_id="a", period_start=D, value=10.0),
        Staged(series_id="a", period_start=D + timedelta(days=7), value=11.0),
        Staged(series_id="a", period_start=D + timedelta(days=14), value=12.5),
    ]
    current = {("a", D): (10.0, 0), ("a", D + timedelta(days=7)): (11.2, 0)}
    result = classify(staged, current, tolerance=1e-9)
    assert [c.change for c in result] == [Change.UNCHANGED, Change.REVISED, Change.NEW]
    assert result[1].previous_value == 11.2
    assert result[1].previous_revision == 0
    assert counts(result) == {Change.NEW: 1, Change.REVISED: 1, Change.UNCHANGED: 1}


def test_diff_tolerance_and_nulls() -> None:
    current = {("a", D): (10.0, 2)}
    assert (
        classify(
            [Staged(series_id="a", period_start=D, value=10.0 + 1e-12)], current, tolerance=1e-9
        )[0].change
        is Change.UNCHANGED
    )
    assert (
        classify([Staged(series_id="a", period_start=D, value=None)], current, tolerance=1e-9)[
            0
        ].change
        is Change.REVISED
    )


def test_freshness_status() -> None:
    f = Freshness(expected_every_days=7, late_after_days=9, stale_after_days=21)
    now = datetime(2026, 10, 2, tzinfo=UTC)
    assert status(last_success=None, last_run_failed=False, now=now, freshness=f) is Status.NEVER
    assert (
        status(last_success=now - timedelta(days=3), last_run_failed=False, now=now, freshness=f)
        is Status.FRESH
    )
    assert (
        status(last_success=now - timedelta(days=10), last_run_failed=False, now=now, freshness=f)
        is Status.LATE
    )
    assert (
        status(last_success=now - timedelta(days=30), last_run_failed=False, now=now, freshness=f)
        is Status.STALE
    )
    assert status(last_success=now, last_run_failed=True, now=now, freshness=f) is Status.FAILED
