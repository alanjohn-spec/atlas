# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Stage-and-diff (Part 5, stage 7): classify each staged value against the current vintage.

Nothing is overwritten: a changed value becomes a new revision; an unchanged one is skipped.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Change(StrEnum):
    NEW = "new"
    REVISED = "revised"
    UNCHANGED = "unchanged"


class Staged(BaseModel):
    model_config = ConfigDict(frozen=True)

    series_id: str
    period_start: date
    value: float | None


class Classified(BaseModel):
    model_config = ConfigDict(frozen=True)

    row: Staged
    change: Change
    previous_value: float | None
    previous_revision: int | None


def _same(a: float | None, b: float | None, tolerance: float) -> bool:
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=tolerance, abs_tol=tolerance)


def classify(
    staged: list[Staged],
    current: Mapping[tuple[str, date], tuple[float | None, int]],
    *,
    tolerance: float,
) -> list[Classified]:
    """`current` maps (series_id, period_start) to (value, revision) of the current vintage."""
    out: list[Classified] = []
    for row in staged:
        prior = current.get((row.series_id, row.period_start))
        if prior is None:
            out.append(
                Classified(row=row, change=Change.NEW, previous_value=None, previous_revision=None)
            )
        elif _same(prior[0], row.value, tolerance):
            out.append(
                Classified(
                    row=row,
                    change=Change.UNCHANGED,
                    previous_value=prior[0],
                    previous_revision=prior[1],
                )
            )
        else:
            out.append(
                Classified(
                    row=row,
                    change=Change.REVISED,
                    previous_value=prior[0],
                    previous_revision=prior[1],
                )
            )
    return out


def counts(classified: list[Classified]) -> dict[Change, int]:
    result = dict.fromkeys(Change, 0)
    for c in classified:
        result[c.change] += 1
    return result
