# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Compare: several series on one chart, each rebased to 100 at a common start.

Commodities come in different units ($/bbl, $/MMBtu, $/t, index points), so their levels cannot
share an axis, and two y-axes invite reading meaning into where lines cross. Rebasing puts every
series on one unit-free axis: "100 = its value at the start", so 120 means up 20% since then.

The start is common: the latest first date among the chosen series within the window, so no
series is measured over a longer stretch than the others. Each series is rebased to its first
value on or after that date (a monthly series may start at the first month after it). A series
whose base value is zero or negative cannot be rebased and is returned with the reason."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.pipelines import reads
from atlas_core.pipelines.reads import SeriesSummary
from atlas_core.provenance import DataMeta, Envelope

MAX_SERIES = 6  # the validated categorical palette has six slots; more lines stop being readable


class ComparePoint(BaseModel):
    model_config = ConfigDict(frozen=True)
    period: date
    value: float  # as stored, in the series' unit
    index: float  # value / base value * 100


class ComparedSeries(BaseModel):
    model_config = ConfigDict(frozen=True)

    series: SeriesSummary
    status: Literal["ok", "no_data", "not_rebasable"]
    reason: str | None = None
    base_period: date | None = None
    base_value: float | None = None
    last_period: date | None = None
    last_value: float | None = None
    change_pct: float | None = None  # last index - 100
    points: list[ComparePoint] = []


class Comparison(BaseModel):
    model_config = ConfigDict(frozen=True)

    start: date | None  # the common start actually used
    end: date | None
    basis: str
    series: list[ComparedSeries]


def rebase(
    named: Sequence[tuple[SeriesSummary, list[tuple[date, float]]]],
) -> tuple[date | None, list[ComparedSeries]]:
    """Pure: the common start, and each series rebased to its first value on or after it."""
    firsts = [pts[0][0] for _, pts in named if pts]
    start = max(firsts) if firsts else None
    out: list[ComparedSeries] = []
    for summary, pts in named:
        kept = [(d, v) for d, v in pts if start is not None and d >= start]
        if not kept:
            out.append(
                ComparedSeries(
                    series=summary,
                    status="no_data",
                    reason="No values in the chosen period.",
                )
            )
            continue
        base_period, base = kept[0]
        if base <= 0:
            out.append(
                ComparedSeries(
                    series=summary,
                    status="not_rebasable",
                    reason=(
                        f"Its value on {base_period.isoformat()} is {base:g}; a series cannot be "
                        "rebased to a zero or negative starting value."
                    ),
                    base_period=base_period,
                    base_value=base,
                )
            )
            continue
        points = [ComparePoint(period=d, value=v, index=v / base * 100) for d, v in kept]
        out.append(
            ComparedSeries(
                series=summary,
                status="ok",
                base_period=base_period,
                base_value=base,
                last_period=points[-1].period,
                last_value=points[-1].value,
                change_pct=points[-1].index - 100,
                points=points,
            )
        )
    return start, out


async def compare(
    db: AsyncSession, series_ids: Sequence[UUID], *, start: date | None, end: date | None
) -> Envelope[Comparison]:
    """Reads each series through `reads.series_data`, so visibility (licence, DEMO, personal
    use) is exactly what the series page enforces: a hidden series is a 404, as there."""
    named: list[tuple[SeriesSummary, list[tuple[date, float]]]] = []
    sources = []
    as_of = None
    for sid in dict.fromkeys(series_ids):  # de-duplicated, order kept
        data = await reads.series_data(db, sid, start=start, end=end, as_of=None)
        named.append(
            (
                data.data.series,
                [(p.period_start, p.value) for p in data.data.points if p.value is not None],
            )
        )
        sources.extend(data.meta.sources)
        if data.meta.as_of and (as_of is None or data.meta.as_of > as_of):
            as_of = data.meta.as_of
    common, compared = rebase(named)
    ends = [c.last_period for c in compared if c.last_period]
    basis = (
        f"Each line is 100 at its first value on or after {common.isoformat()}, the latest "
        "first date among the chosen series in this period, so all are measured from the same "
        "start. 120 means 20% above that starting value. Units differ, so levels are not "
        "compared, only change from the start."
        if common
        else "No values in the chosen period."
    )
    return Envelope(
        data=Comparison(
            start=common, end=max(ends) if ends else None, basis=basis, series=compared
        ),
        meta=DataMeta.of(sources, as_of),
    )
