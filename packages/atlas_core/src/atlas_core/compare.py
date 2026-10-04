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

import math
from collections.abc import Sequence
from datetime import date
from itertools import pairwise
from typing import Literal
from uuid import UUID

import numpy as np
from pydantic import BaseModel, ConfigDict
from scipy import stats
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.correlations.engine import (
    Frequency,
    Params,
    SeriesInput,
    _index,
    align,
    changes,
    effective_n,
    fisher_ci,
)
from atlas_core.pipelines import reads
from atlas_core.pipelines.reads import SeriesSummary
from atlas_core.provenance import DataMeta, Envelope
from atlas_core.relationships.statistical import confidence_of
from atlas_core.relationships.wording import RelationshipClass, phrase_for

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


class TailMove(BaseModel):
    """What the other series did in the reference's biggest moves of one direction."""

    model_config = ConfigDict(frozen=True)
    periods: int
    reference_avg_pct: float
    other_avg_pct: float


class CoMovement(BaseModel):
    """How one series moved with the reference over the comparison window. STATISTICAL only:
    the sentence comes from the wording policy, never "impact" or "causes"."""

    model_config = ConfigDict(frozen=True)

    series_id: UUID
    name: str
    status: Literal["ok", "insufficient"]
    reason: str | None = None
    frequency: Frequency
    sentence: str | None = None
    r_pearson: float | None = None
    r_spearman: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    clear: bool | None = None
    n: int = 0
    n_effective: float = 0.0
    # % moves exist only when both are prices or indices (log changes); otherwise r alone.
    per_10pct: float | None = None  # avg % move of this series per +10% move of the reference
    when_up: TailMove | None = None  # the reference's biggest rises (top 10% of periods)
    when_down: TailMove | None = None  # the reference's biggest falls (bottom 10%)


class Comparison(BaseModel):
    model_config = ConfigDict(frozen=True)

    start: date | None  # the common start actually used
    end: date | None
    basis: str
    series: list[ComparedSeries]
    reference_id: UUID | None = None
    co_movement: list[CoMovement] = []
    co_movement_method: str = ""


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


PRICE_LIKE = {"price", "index"}
TAIL = 0.1


def _frequency(a: SeriesInput, b: SeriesInput) -> Frequency:
    """Weekly, so markets that close hours apart are compared over the same week; monthly when
    either side is monthly."""
    return "monthly" if "monthly" in (a.frequency, b.frequency) else "weekly"


def _period_values(a: SeriesInput, b: SeriesInput, f: Frequency) -> tuple[SeriesInput, SeriesInput]:
    """Both sides take the same kind of period value. A series already at the period keeps its
    own; a finer price follows a coarse peer's average, else is read at the period end."""

    def fit(s: SeriesInput, peer: SeriesInput) -> SeriesInput:
        if s.frequency == f or s.kind not in PRICE_LIKE | {"rate"}:
            return s
        how = "mean" if peer.frequency == f and peer.aggregation == "mean" else "last"
        return s.model_copy(update={"aggregation": how})

    return fit(a, b), fit(b, a)


def _raw_pct(values: dict[date, float], f: Frequency) -> dict[int, float]:
    """Unclipped % change between adjacent periods, for the sizes of moves (the correlation uses
    the clipped log changes, so one shock cannot carry it)."""
    ordered = sorted((_index(d, f), v) for d, v in values.items())
    return {
        i1: (v1 / v0 - 1) * 100
        for (i0, v0), (i1, v1) in pairwise(ordered)
        if i1 - i0 == 1 and v0 > 0 and v1 > 0
    }


def co_move(ref: SeriesInput, other: SeriesInput, *, start: date, other_id: UUID) -> CoMovement:
    p = Params()
    f = _frequency(ref, other)
    a, b = _period_values(ref, other, f)
    av, _ = align(a, f)
    bv, _ = align(b, f)
    av = {d: v for d, v in av.items() if d >= start}
    bv = {d: v for d, v in bv.items() if d >= start}
    ac, how_a = changes(av, a, f)
    bc, how_b = changes(bv, b, f)
    common = sorted(set(ac) & set(bc))
    unit = "weeks" if f == "weekly" else "months"
    base = {"series_id": other_id, "name": other.name, "frequency": f}
    if len(common) < p.min_overlap:
        return CoMovement(
            **base,
            status="insufficient",
            n=len(common),
            reason=(
                f"Only {len(common)} {unit} overlap in this period; at least {p.min_overlap} are "
                "needed. Choose a longer period."
            ),
        )
    x = np.array([ac[i] for i in common])
    y = np.array([bc[i] for i in common])
    if np.std(x) == 0 or np.std(y) == 0:
        return CoMovement(**base, status="insufficient", n=len(common), reason="No variation.")
    n_eff = effective_n(x, y)
    r = float(np.corrcoef(x, y)[0, 1])
    rho = float(stats.spearmanr(x, y).statistic)
    low, high = fisher_ci(r, n_eff)
    clear = low > 0 or high < 0
    if clear:
        # No sub-period stability test here; a tight interval (its nearer end at |r| >= 0.5)
        # stands in for it, so r = 0.88 is not worded as "loosely".
        tight = min(abs(low), abs(high)) >= 0.5
        phrase = phrase_for(RelationshipClass.STATISTICAL, confidence_of(r, tight, False))
        sentence = phrase.sentence(other.name, ref.name, inverse=r < 0)
    else:
        sentence = f"{other.name} has shown no clear co-movement with {ref.name} in this period."
    out = CoMovement(
        **base,
        status="ok",
        sentence=sentence,
        r_pearson=r,
        r_spearman=rho,
        ci_low=low,
        ci_high=high,
        clear=clear,
        n=len(common),
        n_effective=n_eff,
    )
    if not (ref.kind in PRICE_LIKE and other.kind in PRICE_LIKE and "log" in how_a + how_b):
        return out
    beta = float(np.cov(x, y, ddof=1)[0, 1] / np.var(x, ddof=1))
    per_10 = (math.exp(beta * math.log(1.10)) - 1) * 100
    ra, rb = _raw_pct(av, f), _raw_pct(bv, f)
    both = sorted(set(ra) & set(rb))
    k = max(int(len(both) * TAIL), 3)
    by_ref = sorted(both, key=lambda i: ra[i])

    def tail(idx: list[int]) -> TailMove:
        return TailMove(
            periods=len(idx),
            reference_avg_pct=float(np.mean([ra[i] for i in idx])),
            other_avg_pct=float(np.mean([rb[i] for i in idx])),
        )

    return out.model_copy(
        update={
            "per_10pct": per_10,
            "when_up": tail(by_ref[-k:]) if len(both) >= 2 * k else None,
            "when_down": tail(by_ref[:k]) if len(both) >= 2 * k else None,
        }
    )


async def compare(
    db: AsyncSession,
    series_ids: Sequence[UUID],
    *,
    start: date | None,
    end: date | None,
    reference: UUID | None = None,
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
    meta_rows = (
        await db.execute(
            text(
                "SELECT x.id, m.kind, m.aggregation FROM series x JOIN metrics m "
                "ON m.id = x.metric_id WHERE x.id = ANY(:ids)"
            ),
            {"ids": [c.series.id for c in compared]},
        )
    ).all()
    kinds = {r.id: (r.kind, r.aggregation) for r in meta_rows}

    def as_input(c: ComparedSeries) -> SeriesInput:
        kind, aggregation = kinds[c.series.id]
        return SeriesInput(
            key=str(c.series.id),
            name=c.series.name,
            frequency=c.series.frequency,
            kind=kind,
            aggregation=aggregation,
            points=[(p.period, p.value) for p in c.points],
        )

    ok = [c for c in compared if c.status == "ok"]
    ref = next((c for c in ok if c.series.id == reference), ok[0] if ok else None)
    moves: list[CoMovement] = []
    if ref is not None and common is not None:
        ref_input = as_input(ref)
        moves = [
            co_move(ref_input, as_input(c), start=common, other_id=c.series.id)
            for c in ok
            if c is not ref
        ]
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
            start=common,
            end=max(ends) if ends else None,
            basis=basis,
            series=compared,
            reference_id=ref.series.id if ref else None,
            co_movement=moves,
            co_movement_method=(
                "Same-week changes (same-month when either series is monthly) over the chosen "
                "period; both sides use the same period value. Correlation on log changes with "
                "extreme moves clipped, 95% interval on the effective sample. Average moves are "
                "unclipped % changes. Biggest moves: the reference's top and bottom 10% of periods."
            ),
        ),
        meta=DataMeta.of(sources, as_of),
    )
