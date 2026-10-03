# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Correlation engine v0 ("Moves with"), following Part 6's rules exactly:

1. Changes, not levels: log returns (positive prices, indices, volumes) or first differences
   (rates already in percent).
2. Honest frequency alignment: the finer series is resampled to the coarser one, by the
   metric's own aggregation (end of period for stocks, mean otherwise); the method is recorded.
3. Revisions: callers pass the vintage they mean (e.g. as known at a date); the as-of is stored.
4. An explicit lag scan within a window per cadence; the best lag is reported with how much it
   stands out from its neighbours.
5. A minimum sample and a minimum *effective* sample (autocorrelation shrinks it).
6. Stability across contiguous sub-periods; unstable relationships are labelled.
7. Multiple testing: Bonferroni across the lags scanned for a pair, then Benjamini-Hochberg
   across all pairs. The best of many pairs is never presented as a discovery on its own.
8. Effect size and uncertainty: coefficient, Fisher-z confidence interval on the effective n.
9. Rank correlation alongside Pearson; disagreement is flagged.
10. Everything needed to reproduce a result is in the returned model.

Output is a STATISTICAL relationship only: "historically related", never causal.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date, timedelta
from itertools import pairwise
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from scipy import stats

Frequency = Literal["daily", "weekly", "monthly"]
ORDER: dict[str, int] = {"daily": 0, "weekly": 1, "monthly": 2}
LAG_WINDOW: dict[str, int] = {"daily": 10, "weekly": 8, "monthly": 6}
METHOD_VERSION = "atlas-correlation-v0.4"  # v0.4: |r| floor 0.3; v0.3: deseasonalised, clipped


class Params(BaseModel):
    """Thresholds. Stored with every result so it can be reproduced."""

    model_config = ConfigDict(frozen=True)

    min_overlap: int = 30
    min_effective_n: float = 20.0
    fdr_q: float = 0.01  # see the Gate B report: at 0.05 one negative control slipped through
    # Effect-size floor. 0.3 since 2026-10-03 (was 0.2): with ~6,000 pairs, links weaker than this
    # carry little information and are where false discoveries land (Gate B re-run; Q6).
    min_abs_r: float = 0.3
    stability_blocks: int = 4
    min_block_size: int = 15
    max_block_spread: float = 0.5
    disagreement: float = 0.15


class SeriesInput(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    name: str
    frequency: Frequency
    kind: str  # metric kind: price, index, rate, stock, physical_flow, activity
    aggregation: str  # metric aggregation: mean, sum, last, ...
    points: list[tuple[date, float]]


class LagPoint(BaseModel):
    model_config = ConfigDict(frozen=True)
    lag: int
    r: float
    n: int


class Relationship(BaseModel):
    r"""One scanned pair. \`leader\` leads \`follower\` by \`lag\` periods when lag > 0."""

    model_config = ConfigDict(frozen=True)

    leader: str
    follower: str
    frequency: Frequency
    alignment: str
    transformation: dict[str, str]
    status: Literal["discovered", "not_significant", "insufficient_data"]
    lag: int | None = None
    r_pearson: float | None = None
    r_spearman: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    n: int = 0
    n_effective: float = 0.0
    p_value: float | None = None
    p_lag_adjusted: float | None = None
    q_value: float | None = None
    lag_profile: list[LagPoint] = Field(default_factory=list)
    lag_margin: float | None = None  # how far the best |r| stands above the next-best lag
    stable: bool | None = None
    block_r: list[float] = Field(default_factory=list)
    methods_disagree: bool = False
    period_start: date | None = None
    period_end: date | None = None
    method: str = METHOD_VERSION
    params: Params = Field(default_factory=Params)


# ------------------------------------------------------------------------- alignment


def _bucket(day: date, frequency: Frequency) -> date:
    if frequency == "monthly":
        return day.replace(day=1)
    if frequency == "weekly":
        return day + timedelta(days=(4 - day.weekday()) % 7)  # week ending Friday
    return day


def align(s: SeriesInput, target: Frequency) -> tuple[dict[date, float], str]:
    r"""Resample to \`target\` (never to a finer cadence). Returns (bucket -> value, method)."""
    if ORDER[target] < ORDER[s.frequency]:
        raise ValueError(f"cannot resample {s.frequency} {s.key} to finer {target}")
    if target == s.frequency:
        return {_bucket(d, target): v for d, v in s.points}, f"{s.frequency}, as published"
    use_last = s.aggregation == "last"
    buckets: dict[date, list[tuple[date, float]]] = {}
    for d, v in s.points:
        buckets.setdefault(_bucket(d, target), []).append((d, v))
    out: dict[date, float] = {}
    for b, vals in buckets.items():
        vals.sort()
        out[b] = vals[-1][1] if use_last else float(np.mean([v for _, v in vals]))
    how = "end of period" if use_last else "mean"
    return out, f"{s.frequency} -> {target} {how}"


def _index(d: date, frequency: Frequency) -> int:
    if frequency == "monthly":
        return d.year * 12 + d.month
    if frequency == "weekly":
        return d.toordinal() // 7
    return int(np.busday_count(date(1970, 1, 1), d))


def changes(
    values: dict[date, float], s: SeriesInput, frequency: Frequency
) -> tuple[dict[int, float], str]:
    """Period-on-period changes on a regular grid; a change is only taken between adjacent
    grid periods (gaps are never bridged)."""
    # Log changes for (essentially) positive series. A change touching a zero or negative value
    # (WTI on 20 April 2020) is undefined in logs: it is skipped and counted, never silently
    # turned into a level difference for the whole history.
    positive = sum(v > 0 for v in values.values()) / max(len(values), 1)
    use_log = s.kind != "rate" and positive >= 0.99
    ordered = sorted((_index(d, frequency), v) for d, v in values.items())
    out: dict[int, float] = {}
    skipped = 0
    for (i0, v0), (i1, v1) in pairwise(ordered):
        if i1 - i0 != 1:
            continue
        if not use_log:
            out[i1] = v1 - v0
        elif v0 > 0 and v1 > 0:
            out[i1] = math.log(v1) - math.log(v0)
        else:
            skipped += 1
    how = "first difference" if not use_log else "log change"
    if s.kind in SEASONAL_KINDS and frequency in {"weekly", "monthly"}:
        out = _deseasonalise(out, frequency)
        how += (
            ", calendar-month average removed"
            if frequency == "monthly"
            else (", calendar-week average removed")
        )
    out, clipped = _clip(out)
    if clipped:
        how += f", {clipped} extreme changes clipped at {CLIP_SD:g} robust SD"
    if use_log and skipped:
        how += f" ({skipped} undefined changes skipped)"
    return out, how


# One shared shock (April 2020) moves every series at once; a handful of such points can
# carry a Pearson correlation on their own. Changes beyond CLIP_SD robust standard deviations
# are pulled back to that bound, so a relationship has to show up in ordinary periods too.
CLIP_SD = 5.0


def _clip(changes: dict[int, float]) -> tuple[dict[int, float], int]:
    if len(changes) < 10:
        return changes, 0
    values = np.array(list(changes.values()))
    median = float(np.median(values))
    spread = 1.4826 * float(np.median(np.abs(values - median)))
    if spread == 0:
        return changes, 0
    low, high = median - CLIP_SD * spread, median + CLIP_SD * spread
    clipped = sum(1 for v in values if v < low or v > high)
    return {i: min(max(v, low), high) for i, v in changes.items()}, clipped


# Stocks and flows have a calendar cycle: their period-on-period changes share it, so two
# unrelated seasonal series would correlate (India LPG demand "moved with" US gas storage).
# Their changes are compared after removing each calendar month's (or week's) average change.
SEASONAL_KINDS = {"stock", "physical_flow"}


def _season_of(index: int, frequency: Frequency) -> int:
    if frequency == "monthly":
        return index % 12
    return min(date.fromordinal(max(index * 7, 1)).isocalendar().week, 52)


def _deseasonalise(changes: dict[int, float], frequency: Frequency) -> dict[int, float]:
    by_season: dict[int, list[float]] = {}
    for i, v in changes.items():
        by_season.setdefault(_season_of(i, frequency), []).append(v)
    mean = {k: float(np.mean(v)) for k, v in by_season.items()}
    return {i: v - mean[_season_of(i, frequency)] for i, v in changes.items()}


# --------------------------------------------------------------------------- statistics


def _autocorr1(x: np.ndarray) -> float:
    if len(x) < 3 or np.std(x) == 0:
        return 0.0
    return float(np.corrcoef(x[:-1], x[1:])[0, 1])


def effective_n(x: np.ndarray, y: np.ndarray) -> float:
    """Bartlett's adjustment for autocorrelated series (lag-1 approximation)."""
    rho = _autocorr1(x) * _autocorr1(y)
    rho = max(min(rho, 0.95), -0.95)
    # Never above n: negative autocorrelation must not manufacture extra evidence.
    return float(min(len(x), len(x) * (1 - rho) / (1 + rho)))


def p_value(r: float, n_eff: float) -> float:
    if n_eff <= 3 or abs(r) >= 1:
        return 0.0 if abs(r) >= 1 else 1.0
    t = r * math.sqrt((n_eff - 2) / (1 - r * r))
    return float(2 * stats.t.sf(abs(t), df=n_eff - 2))


def fisher_ci(r: float, n_eff: float) -> tuple[float, float]:
    if n_eff <= 3:
        return (-1.0, 1.0)
    z = math.atanh(max(min(r, 0.999999), -0.999999))
    half = 1.96 / math.sqrt(n_eff - 3)
    return (math.tanh(z - half), math.tanh(z + half))


def benjamini_hochberg(p: Sequence[float]) -> list[float]:
    """q-values (monotone BH adjustment)."""
    m = len(p)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: p[i])
    q = [0.0] * m
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, p[i] * m / rank)
        q[i] = min(running, 1.0)
    return q


def _paired(
    a: dict[int, float], b: dict[int, float], lag: int
) -> tuple[np.ndarray, np.ndarray, list[int]]:
    r"""b_t paired with a_{t-lag}: a leads b by \`lag\`."""
    idx = sorted(t for t in b if t - lag in a)
    return np.array([a[t - lag] for t in idx]), np.array([b[t] for t in idx]), idx


def scan_pair(leader: SeriesInput, follower: SeriesInput, params: Params) -> Relationship:
    r"""Everything except the cross-pair FDR step (see \`scan\`)."""
    target: Frequency = (
        leader.frequency
        if ORDER[leader.frequency] >= ORDER[follower.frequency]
        else follower.frequency
    )
    la, how_a = align(leader, target)
    fa, how_b = align(follower, target)
    ca, ta = changes(la, leader, target)
    cb, tb = changes(fa, follower, target)
    base = {
        "leader": leader.key,
        "follower": follower.key,
        "frequency": target,
        "alignment": f"{leader.key}: {how_a}; {follower.key}: {how_b}",
        "transformation": {leader.key: ta, follower.key: tb},
        "params": params,
    }
    window = LAG_WINDOW[target]
    profile: list[LagPoint] = []
    best: tuple[float, int] | None = None
    for lag in range(-window, window + 1):
        x, y, _ = _paired(ca, cb, lag)
        if len(x) < params.min_overlap or np.std(x) == 0 or np.std(y) == 0:
            continue
        r = float(np.corrcoef(x, y)[0, 1])
        profile.append(LagPoint(lag=lag, r=round(r, 4), n=len(x)))
        if best is None or abs(r) > abs(best[0]):
            best = (r, lag)
    if best is None:
        overlap = len(_paired(ca, cb, 0)[0])
        return Relationship(**base, status="insufficient_data", n=overlap)
    r, lag = best
    x, y, idx = _paired(ca, cb, lag)
    n_eff = effective_n(x, y)
    if n_eff < params.min_effective_n:
        return Relationship(
            **base,
            status="insufficient_data",
            n=len(x),
            n_effective=round(n_eff, 1),
            lag_profile=profile,
        )
    rho = float(stats.spearmanr(x, y).statistic)
    p = p_value(r, n_eff)
    lo, hi = fisher_ci(r, n_eff)
    others = sorted((abs(pt.r) for pt in profile if pt.lag != lag), reverse=True)
    blocks = _blocks(x, y, params)
    stable = (
        None
        if not blocks
        else all(math.copysign(1, b) == math.copysign(1, r) for b in blocks)
        and (max(blocks) - min(blocks)) <= params.max_block_spread
    )
    return Relationship(
        **base,
        status="not_significant",  # upgraded by \`scan\` after the FDR step
        lag=lag,
        r_pearson=round(r, 4),
        r_spearman=round(rho, 4),
        ci_low=round(lo, 4),
        ci_high=round(hi, 4),
        n=len(x),
        n_effective=round(n_eff, 1),
        p_value=p,
        p_lag_adjusted=min(1.0, p * len(profile)),
        lag_profile=profile,
        lag_margin=round(abs(r) - (others[0] if others else 0.0), 4),
        stable=stable,
        block_r=[round(b, 4) for b in blocks],
        methods_disagree=abs(r - rho) > params.disagreement or (r * rho < 0),
        period_start=_date_of(idx[0], target),
        period_end=_date_of(idx[-1], target),
    )


def _blocks(x: np.ndarray, y: np.ndarray, params: Params) -> list[float]:
    k = min(params.stability_blocks, len(x) // params.min_block_size)
    if k < 2:
        return []
    out = []
    for xs, ys in zip(np.array_split(x, k), np.array_split(y, k), strict=True):
        out.append(float(np.corrcoef(xs, ys)[0, 1]) if np.std(xs) > 0 and np.std(ys) > 0 else 0.0)
    return out


def _date_of(i: int, frequency: Frequency) -> date:
    r"""Inverse of \`_index\`."""
    if frequency == "monthly":
        year, month = divmod(i - 1, 12)
        return date(year, month + 1, 1)
    if frequency == "weekly":
        return date.fromordinal(i * 7)
    day: date = np.busday_offset("1970-01-01", i, roll="forward").astype("datetime64[D]").item()
    return day


def scan(
    series: Sequence[SeriesInput],
    params: Params | None = None,
    *,
    controls: Sequence[SeriesInput] = (),
) -> list[Relationship]:
    r"""All unordered pairs of \`series\` (each scanned once, lags in both directions), plus
    every control against every real series (never control against control), then BH across
    the whole family."""
    params = params or Params()
    results: list[Relationship] = []
    for i, a in enumerate(series):
        for b in series[i + 1 :]:
            results.append(scan_pair(a, b, params))
    for c in controls:
        for a in series:
            results.append(scan_pair(a, c, params))
    testable = [k for k, r in enumerate(results) if r.p_lag_adjusted is not None]
    adjusted = [results[k].p_lag_adjusted for k in testable]
    q = benjamini_hochberg([1.0 if p is None else p for p in adjusted])  # 0.0 is a real p-value
    for k, qv in zip(testable, q, strict=True):
        r = results[k]
        rp, rs = r.r_pearson or 0.0, r.r_spearman or 0.0
        # Part 6 rule 9 enforced, not just flagged: the rank correlation must agree, so a
        # Pearson coefficient driven by a few extreme moves is not a discovery.
        discovered = (
            qv <= params.fdr_q
            and abs(rp) >= params.min_abs_r
            and abs(rs) >= params.min_abs_r
            and rp * rs > 0
        )
        results[k] = r.model_copy(
            update={
                "q_value": qv,
                "status": "discovered" if discovered else "not_significant",
            }
        )
    return results
