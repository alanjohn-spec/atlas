# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Quality checks (Part 5, stage 6). Pure functions over normalized rows; each returns a
result with a severity, so a `fail` can stop the publish and a `warn` is recorded."""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

from atlas_core.pipelines.framework.dataset_config import Quality

Severity = Literal["warn", "fail"]


class Row(BaseModel):
    """A normalized observation candidate, as quality checks see it."""

    model_config = ConfigDict(frozen=True)

    series_key: str
    period_start: date
    value: float | None
    unit_ok: bool = True


class CheckResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    passed: bool
    severity: Severity
    detail: str
    failing_keys: list[str] = []

    @property
    def blocks_publish(self) -> bool:
        return not self.passed and self.severity == "fail"


def _key(r: Row) -> str:
    return f"{r.series_key}@{r.period_start.isoformat()}"


def check_range(rows: list[Row], q: Quality) -> CheckResult:
    bad = [
        _key(r)
        for r in rows
        if r.value is not None
        and (
            (q.min_value is not None and r.value < q.min_value)
            or (q.max_value is not None and r.value > q.max_value)
        )
    ]
    bounds = f"[{q.min_value}, {q.max_value}]"
    return CheckResult(
        name="range",
        passed=not bad,
        severity="fail",
        detail=f"{len(bad)} values outside {bounds}" if bad else f"all values within {bounds}",
        failing_keys=bad[:20],
    )


def check_null_rate(rows: list[Row], q: Quality) -> CheckResult:
    nulls = [r for r in rows if r.value is None]
    rate = len(nulls) / len(rows) if rows else 0.0
    return CheckResult(
        name="null_rate",
        passed=rate <= q.max_null_rate,
        severity="fail",
        detail=f"{rate:.1%} missing values (limit {q.max_null_rate:.1%})",
        failing_keys=[_key(r) for r in nulls[:20]],
    )


def check_duplicates(rows: list[Row]) -> CheckResult:
    counts = Counter(_key(r) for r in rows)
    dupes = [k for k, n in counts.items() if n > 1]
    return CheckResult(
        name="duplicates",
        passed=not dupes,
        severity="fail",
        detail=f"{len(dupes)} series-periods appear more than once" if dupes else "no duplicates",
        failing_keys=dupes[:20],
    )


def check_units(rows: list[Row]) -> CheckResult:
    bad = [_key(r) for r in rows if not r.unit_ok]
    return CheckResult(
        name="unit_sanity",
        passed=not bad,
        severity="fail",
        detail=f"{len(bad)} rows in a unit that cannot convert to the metric's unit"
        if bad
        else "every unit converts to its metric's unit",
        failing_keys=bad[:20],
    )


def check_spikes(rows: list[Row], history: dict[str, list[float]], q: Quality) -> CheckResult:
    """Robust spike test: |x - median| / (1.4826 * MAD) against each series' history.
    A warning, not a failure: real markets do spike; the analyst should see it flagged."""
    flagged: list[str] = []
    for r in rows:
        past = history.get(r.series_key, [])
        if r.value is None or len(past) < 12:
            continue
        median = statistics.median(past)
        mad = statistics.median(abs(x - median) for x in past) * 1.4826
        if mad > 0 and abs(r.value - median) / mad > q.spike_sigma:
            flagged.append(_key(r))
    return CheckResult(
        name="spikes",
        passed=not flagged,
        severity="warn",
        detail=f"{len(flagged)} values more than {q.spike_sigma:g} robust SDs from history"
        if flagged
        else "no extreme moves against history",
        failing_keys=flagged[:20],
    )


def check_row_count(current: int, previous: int | None, q: Quality) -> CheckResult:
    if previous is None or previous == 0:
        return CheckResult(
            name="row_count", passed=True, severity="fail", detail="no previous run to compare"
        )
    drop = (previous - current) / previous * 100
    return CheckResult(
        name="row_count",
        passed=drop < q.row_count_drop_pct,
        severity="fail",
        detail=f"{current} rows vs {previous} last time ({-drop:+.0f}%)",
    )


def check_schema(
    record_fields: list[set[str]], expected: set[str], required: set[str]
) -> CheckResult:
    """Drift detection: missing required fields fail; unexpected new fields warn."""
    missing = {f for fields in record_fields for f in required - fields}
    extra = {f for fields in record_fields for f in fields - expected}
    if missing:
        return CheckResult(
            name="schema",
            passed=False,
            severity="fail",
            detail=f"required fields missing: {sorted(missing)}",
        )
    return CheckResult(
        name="schema",
        passed=not extra,
        severity="warn",
        detail=f"new fields appeared: {sorted(extra)}" if extra else "matches the expected schema",
    )


def check_quarantine_rate(read: int, quarantined: int, q: Quality) -> CheckResult:
    """A run that cannot use most of what it read is broken, not successful."""
    rate = quarantined / read if read else 0.0
    return CheckResult(
        name="quarantine_rate",
        passed=rate <= q.max_quarantine_rate,
        severity="fail",
        detail=f"{rate:.1%} of records quarantined (limit {q.max_quarantine_rate:.0%})",
    )
