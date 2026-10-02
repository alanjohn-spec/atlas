# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""A minimal 5-field cron matcher (minute hour day-of-month month day-of-week), UTC.

Supports `*`, numbers, lists (`1,15`), ranges (`1-5`) and steps (`*/15`, `0-30/10`).
Day-of-week: 0 or 7 = Sunday. Like cron, when both day fields are restricted a match on
either is enough.
"""

from __future__ import annotations

from datetime import datetime, timedelta

_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def _values(field: str, low: int, high: int) -> set[int]:
    out: set[int] = set()
    for part in field.split(","):
        base, _, step_text = part.partition("/")
        step = int(step_text) if step_text else 1
        if step <= 0:
            raise ValueError(f"bad step in {field!r}")
        if base == "*":
            start, end = low, high
        elif "-" in base:
            a, b = base.split("-", 1)
            start, end = int(a), int(b)
        else:
            start = end = int(base)
        if not (low <= start <= end <= high):
            raise ValueError(f"{field!r} is outside {low}-{high}")
        out.update(range(start, end + 1, step))
    return out


def parse(expression: str) -> tuple[set[int], ...]:
    fields = expression.split()
    if len(fields) != 5:
        raise ValueError("cron needs 5 fields")
    parsed = tuple(_values(f, lo, hi) for f, (lo, hi) in zip(fields, _BOUNDS, strict=True))
    dow = parsed[4]
    if 7 in dow:
        dow = (dow - {7}) | {0}
    return (*parsed[:4], dow)


def matches(expression: str, at: datetime) -> bool:
    minute, hour, dom, month, dow = parse(expression)
    fields = expression.split()
    weekday = (at.weekday() + 1) % 7  # Python Monday=0 -> cron Sunday=0
    day_ok = (
        (at.day in dom or weekday in dow)
        if fields[2] != "*" and fields[4] != "*"
        else (at.day in dom and weekday in dow)
    )
    return at.minute in minute and at.hour in hour and at.month in month and day_ok


def next_after(expression: str, after: datetime, *, horizon_days: int = 366) -> datetime | None:
    r"""The first matching minute strictly after \`after\` (minute resolution)."""
    at = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(horizon_days * 24 * 60):
        if matches(expression, at):
            return at
        at += timedelta(minutes=1)
    return None
