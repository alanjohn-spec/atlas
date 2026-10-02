# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
r"""Signal engine (Part 6): transparent statistics, no black-box ML.

Two families, chosen by what the metric measures:

- Prices, indices and rates (\`kind\` price / index / rate) trend and wander, so comparing a level
  to a 5-year average says little. For them the question is "was this period's MOVE unusual?":
  the latest change (log change, or a point change for rates) against the distribution of past
  changes in a rolling window.
- Stocks have seasons and revert to a range. The question is "is this LEVEL unusual for the
  time of year?": the latest value against the same period in previous years (a seasonal
  baseline) once at least three full seasons exist, otherwise against a rolling window.
- Flows (consumption, trade, production) have seasons AND grow, so a level test mostly measures
  the growth trend. The question is "is this YEAR-ON-YEAR change unusual?": the change against
  the same period a year earlier, against the distribution of past year-on-year changes.

Every result carries both a classical score (mean / standard deviation) and a robust one
(median / MAD), the exact window and parameters, a plain-language sentence and the calculation.
Below the minimum history only a percent change is reported, never an anomaly.

A move is only taken between adjacent periods (next month, next week, or the next trading day
allowing for up to three holidays). A gap in the data is never read as one large move, and a
period that follows a gap gets no move signal at all.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from datetime import date, timedelta
from itertools import pairwise
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

METHOD_VERSION = "atlas-signals-v0.4"  # v0.4: no gaps bridged; median centre; flows year on year
Frequency = Literal["daily", "weekly", "monthly"]

# Minimum history before an anomaly may be raised (Part 6, configurable).
MIN_HISTORY: dict[str, int] = {"daily": 250, "weekly": 104, "monthly": 36}
ROLLING_WINDOW: dict[str, int] = {"daily": 500, "weekly": 260, "monthly": 60}
SEASONAL_YEARS = 5
PER_YEAR: dict[str, float] = {"daily": 252.0, "weekly": 52.0, "monthly": 12.0}


class Params(BaseModel):
    model_config = ConfigDict(frozen=True)

    notable: float = 2.0  # |robust score| at or above this is "Notable"
    high: float = 3.0  # and this is "High"
    min_history: dict[str, int] = Field(default_factory=lambda: dict(MIN_HISTORY))
    seasonal_years: int = SEASONAL_YEARS
    min_seasons: int = 3


class SeriesData(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    name: str
    frequency: Frequency
    kind: str
    unit: str
    unit_symbol: str
    points: list[tuple[date, float]]  # ascending, current vintage


class Signal(BaseModel):
    model_config = ConfigDict(frozen=True)

    series_key: str
    signal_type: Literal["ANOMALY", "PERCENT_CHANGE"]
    period_start: date
    current_value: float
    previous_value: float | None
    baseline_value: float | None
    abs_change: float | None
    pct_change: float | None
    score: float | None  # (x - mean) / sd
    robust_score: float | None  # (x - median) / (1.4826 * MAD)
    severity: Literal["high", "notable", "low", "none"]
    direction: Literal["up", "down", "flat"]
    confidence: Literal["high", "medium", "low"]
    method: str = METHOD_VERSION
    basis: Literal["move", "level", "year_on_year"]
    baseline_definition: str
    window_start: date | None
    window_end: date | None
    sample_size: int
    params: Params
    headline: str
    explanation: str
    calculation: str


# ----------------------------------------------------------------------------- helpers


def adjacent(a: date, b: date, frequency: Frequency) -> bool:
    """Whether `b` is the period right after `a` (holidays allowed for daily data)."""
    if frequency == "monthly":
        return (b.year * 12 + b.month) - (a.year * 12 + a.month) == 1
    if frequency == "weekly":
        return 6 <= (b - a).days <= 8
    weekdays = sum((a + timedelta(days=i)).weekday() < 5 for i in range(1, (b - a).days + 1))
    return 1 <= weekdays <= 4


def _robust(values: Sequence[float]) -> tuple[float, float]:
    median = statistics.median(values)
    mad = statistics.median(abs(v - median) for v in values) * 1.4826
    return median, mad


def _classic(values: Sequence[float]) -> tuple[float, float]:
    return statistics.fmean(values), statistics.stdev(values) if len(values) > 1 else 0.0


def _severity(robust: float | None, p: Params) -> Literal["high", "notable", "low", "none"]:
    if robust is None:
        return "none"
    a = abs(robust)
    return "high" if a >= p.high else "notable" if a >= p.notable else "low" if a >= 1.5 else "none"


def _confidence(
    n: int, minimum: int, classic: float | None, robust: float | None
) -> Literal["high", "medium", "low"]:
    """Plenty of history and both scores agreeing -> high; thin or disagreeing -> lower."""
    agree = (
        classic is not None
        and robust is not None
        and classic * robust > 0
        and (abs(abs(classic) - abs(robust)) < max(1.0, 0.5 * abs(robust)))
    )
    if n >= 2 * minimum and agree:
        return "high"
    if n >= minimum and (agree or classic is None):
        return "medium"
    return "low"


def fmt(value: float, unit_symbol: str) -> str:
    """Numbers always with units (Part 2, copy rules)."""
    magnitude = abs(value)
    if unit_symbol == "%":
        return f"{value:,.1f}%"
    digits = 0 if magnitude >= 1000 else 1 if magnitude >= 100 else 2 if magnitude >= 1 else 3
    text = f"{value:,.{digits}f}"
    if unit_symbol.startswith("$"):
        return f"${text}{unit_symbol[1:]}" if unit_symbol != "$" else f"${text}"
    return f"{text} {unit_symbol}"


def _season_key(d: date, frequency: Frequency) -> int:
    """The point in the year: the month, or the ISO week (week 53 folded into 52)."""
    return d.month if frequency == "monthly" else min(d.isocalendar().week, 52)


def _seasonal_lookup(
    points: Sequence[tuple[date, float]], frequency: Frequency
) -> dict[tuple[int, int], float]:
    return {(d.year, _season_key(d, frequency)): v for d, v in points}


def _same_period(
    lookup: dict[tuple[int, int], float], target: date, frequency: Frequency, years: int
) -> list[float]:
    r"""The value at the same point of the year in each of the previous \`years\` years."""
    key = _season_key(target, frequency)
    found = (lookup.get((target.year - back, key)) for back in range(1, years + 1))
    return [v for v in found if v is not None]


RESIDUAL_WINDOW: dict[str, int] = {"weekly": 156, "monthly": 60}
RESIDUALS_MIN = 24


def _seasonal_residuals(
    history: Sequence[tuple[date, float]],
    lookup: dict[tuple[int, int], float],
    frequency: Frequency,
    p: Params,
) -> tuple[list[float], list[float]]:
    """For each recent point, its distance from its own same-period centre in earlier years:
    (from the average, from the median) - the classic and the robust spread."""
    classic: list[float] = []
    robust: list[float] = []
    for d, v in history[-RESIDUAL_WINDOW[frequency] :]:
        prior = _same_period(lookup, d, frequency, p.seasonal_years)
        if len(prior) >= p.min_seasons:
            classic.append(v - statistics.fmean(prior))
            robust.append(v - statistics.median(prior))
    return classic, robust


def _period_phrase(d: date, frequency: Frequency) -> str:
    r"""\`d\` is the period start; weekly periods are named by their end (Saturday to Friday)."""
    if frequency == "monthly":
        return f"in {d.strftime('%B %Y')}"
    if frequency == "weekly":
        return f"in the week ending {(d + timedelta(days=6)).strftime('%-d %B %Y')}"
    return f"on {d.strftime('%-d %B %Y')}"


# ------------------------------------------------------------------------------ engine


def evaluate(
    series: SeriesData, at: date | None = None, params: Params | None = None
) -> Signal | None:
    r"""The signal for one period (the latest, or \`at\`), or None if there is nothing to say."""
    p = params or Params()
    points = [(d, v) for d, v in series.points if at is None or d <= at]
    if len(points) < 2:
        return None
    current_date, current = points[-1]
    if not adjacent(points[-2][0], current_date, series.frequency):
        return None  # the period before is missing: there is no move to judge
    previous = points[-2][1]
    history = points[:-1]
    minimum = p.min_history[series.frequency]
    pct = (current - previous) / abs(previous) * 100 if previous else None
    if series.kind in {"price", "index", "rate"}:
        return _move_signal(series, points, current_date, current, previous, pct, minimum, p)
    if series.kind == "physical_flow" and series.frequency in {"weekly", "monthly"}:
        yoy = _year_on_year_signal(series, history, current_date, current, minimum, p)
        if yoy is not None:
            return yoy
    return _level_signal(series, history, current_date, current, previous, pct, minimum, p)


def _move_signal(
    s: SeriesData,
    points: list[tuple[date, float]],
    when: date,
    current: float,
    previous: float,
    pct: float | None,
    minimum: int,
    p: Params,
) -> Signal:
    positive = sum(v > 0 for _, v in points) / len(points)
    use_log = s.kind != "rate" and positive >= 0.99
    moves: list[float | None] = [
        None
        if not adjacent(da, db, s.frequency)
        else (math.log(b) - math.log(a) if a > 0 and b > 0 else None)
        if use_log
        else (b - a)
        for (da, a), (db, b) in pairwise(points)
    ]
    if moves[-1] is None:  # e.g. a price at or below zero: a percentage move is undefined
        return _change_only(s, when, current, previous, pct, 0, minimum, p)
    latest = moves[-1]
    past = [m for m in moves[:-1] if m is not None][-ROLLING_WINDOW[s.frequency] :]
    window_start = points[-len(past) - 1][0] if past else None
    what = "change" if not use_log else "percentage change"
    if len(past) < minimum:
        return _change_only(s, when, current, previous, pct, len(past), minimum, p)
    mean, sd = _classic(past)
    median, mad = _robust(past)
    classic = (latest - mean) / sd if sd > 0 else None
    robust = (latest - median) / mad if mad > 0 else None
    severity = _severity(robust, p)
    direction = "up" if current > previous else "down" if current < previous else "flat"
    move_text = (
        f"{'+' if latest >= 0 else ''}{(math.exp(latest) - 1) * 100:.1f}%"
        if use_log
        else f"{'+' if latest >= 0 else ''}{latest:.2f} points"
    )
    typical = f"{(math.exp(mad) - 1) * 100:.1f}%" if use_log else f"{mad:.2f} points"
    period = _period_phrase(when, s.frequency)
    adjective = {
        "high": "An unusually large",
        "notable": "A larger than usual",
        "low": "A slightly larger than usual",
        "none": "A typical",
    }[severity]
    verb = {"up": "rose", "down": "fell", "flat": "was unchanged"}[direction]
    size = f"{abs(math.exp(latest) - 1) * 100:.1f}%" if use_log else f"{abs(latest):.2f} points"
    headline = (
        f"{s.name} {verb} {size} {period}" if direction != "flat" else f"{s.name} {verb} {period}"
    )
    explanation = (
        f"{adjective} {'rise' if direction == 'up' else 'fall' if direction == 'down' else 'move'} "
        f"compared with the last {len(past)} {_units(s.frequency)}: "
        f"a typical {_unit_word(s.frequency)} "
        f"moves about {typical} either way."
    )
    calculation = (
        f"Current {fmt(current, s.unit_symbol)}; previous {fmt(previous, s.unit_symbol)}; "
        f"{what} {move_text}. Past {len(past)} {_units(s.frequency)} "
        f"({window_start} to {points[-2][0]}): "
        f"median {what} {median:+.4f}, MAD-based spread {mad:.4f}, mean {mean:+.4f}, SD {sd:.4f}. "
        f"Robust score {robust:+.1f}; classic score {classic:+.1f}."
        if robust is not None and classic is not None
        else f"Current {fmt(current, s.unit_symbol)}; previous {fmt(previous, s.unit_symbol)}; "
        f"{what} {move_text}. "
        "Past moves have no spread, so no score."
    )
    return Signal(
        series_key=s.key,
        signal_type="ANOMALY",
        period_start=when,
        current_value=current,
        previous_value=previous,
        baseline_value=previous,
        abs_change=current - previous,
        pct_change=pct,
        score=_round(classic),
        robust_score=_round(robust),
        severity=severity,
        direction=direction,
        confidence=_confidence(len(past), minimum, classic, robust),
        basis="move",
        baseline_definition=(f"distribution of the previous {len(past)} {s.frequency} {what}s"),
        window_start=window_start,
        window_end=points[-2][0],
        sample_size=len(past),
        params=p,
        headline=headline,
        explanation=explanation,
        calculation=calculation,
    )


def _level_signal(
    s: SeriesData,
    history: list[tuple[date, float]],
    when: date,
    current: float,
    previous: float,
    pct: float | None,
    minimum: int,
    p: Params,
) -> Signal:
    if len(history) < minimum:
        return _change_only(s, when, current, previous, pct, len(history), minimum, p)
    seasonal = s.frequency in {"weekly", "monthly"}
    lookup = _seasonal_lookup(history, s.frequency) if seasonal else {}
    same = _same_period(lookup, when, s.frequency, p.seasonal_years) if seasonal else []
    residuals, robust_residuals = (
        _seasonal_residuals(history, lookup, s.frequency, p) if seasonal else ([], [])
    )
    if seasonal and len(same) >= p.min_seasons and len(residuals) >= RESIDUALS_MIN:
        # Centre: the same period in previous years - the median for the robust score, so one
        # abnormal year (2020) cannot drag "usual" down; the average for the classic score.
        # Spread: how far values usually sit from their own same-period centre, over ~3 years.
        # Five same-period values alone give an unstable spread (a tiny MAD by chance turns
        # noise into a "High" signal).
        mean = statistics.fmean(same)
        median = statistics.median(same)
        _, sd = _classic(residuals)
        _, mad = _robust([r - statistics.median(robust_residuals) for r in robust_residuals])
        definition = f"the same {_unit_word(s.frequency)} in the previous {len(same)} years"
        spread_note = f"spread from {len(residuals)} {_units(s.frequency)} of seasonal deviations"
        window_start = date(when.year - len(same), when.month, 1)
        n_compared = len(same)
    else:
        base_values = [v for _, v in history[-ROLLING_WINDOW[s.frequency] :]]
        mean, sd = _classic(base_values)
        median, mad = _robust(base_values)
        definition = f"the previous {len(base_values)} {_units(s.frequency)}"
        spread_note = "spread from the same values"
        window_start = history[-len(base_values)][0]
        n_compared = len(base_values)
    classic = (current - mean) / sd if sd > 0 else None
    robust = (current - median) / mad if mad > 0 else None
    severity = _severity(robust, p)
    # Words and arrow follow the same score as the severity (the robust one when it exists), so
    # a reading can never be called "notably high" on a score that says low.
    centre = median if robust is not None else mean
    direction = "up" if current > centre else "down" if current < centre else "flat"
    vs_base = (current - centre) / abs(centre) * 100 if centre else None
    period = _period_phrase(when, s.frequency)
    high_low = "high" if current >= centre else "low"
    adjective = {
        "high": "Unusually",
        "notable": "Notably",
        "low": "Slightly",
        "none": "About normally",
    }[severity]
    headline = (
        f"{s.name} near its usual level {period}"
        if severity == "none"
        else f"{s.name} {adjective.lower()} {high_low} {period}"
    )
    explanation = (
        f"{adjective} {high_low} compared with {definition}."
        if severity != "none"
        else f"Within the normal range for {definition}."
    )
    calculation = (
        f"Current {fmt(current, s.unit_symbol)}; {definition}: median "
        f"{fmt(median, s.unit_symbol)}, average {fmt(mean, s.unit_symbol)}; {vs_base:+.1f}% "
        f"against the median; robust score {robust:+.1f} (classic {classic:+.1f}, "
        f"{abs(classic):.1f} standard deviations {'above' if classic >= 0 else 'below'} the "
        f"average); {n_compared} comparison values; {spread_note}."
        if classic is not None and robust is not None and vs_base is not None
        else f"Current {fmt(current, s.unit_symbol)}; the comparison values have no spread, "
        "so no score."
    )
    return Signal(
        series_key=s.key,
        signal_type="ANOMALY",
        period_start=when,
        current_value=current,
        previous_value=previous,
        baseline_value=centre,
        abs_change=current - centre,
        pct_change=vs_base,
        score=_round(classic),
        robust_score=_round(robust),
        severity=severity,
        direction=direction,
        confidence=_confidence(len(history), minimum, classic, robust),
        basis="level",
        baseline_definition=definition,
        window_start=window_start,
        window_end=history[-1][0],
        sample_size=n_compared,
        params=p,
        headline=headline,
        explanation=explanation,
        calculation=calculation,
    )


def _year_on_year_signal(
    s: SeriesData,
    history: list[tuple[date, float]],
    when: date,
    current: float,
    minimum: int,
    p: Params,
) -> Signal | None:
    """None when there is no comparable year-earlier value or too few past changes; the caller
    then falls back to the level test."""
    lookup = _seasonal_lookup(history, s.frequency)
    year_ago = lookup.get((when.year - 1, _season_key(when, s.frequency)))
    if len(history) < minimum or year_ago is None or year_ago <= 0 or current <= 0:
        return None
    past: list[float] = []
    for d, v in history[-RESIDUAL_WINDOW[s.frequency] :]:
        before = lookup.get((d.year - 1, _season_key(d, s.frequency)))
        if before is not None and before > 0 and v > 0:
            past.append(math.log(v / before))
    if len(past) < RESIDUALS_MIN:
        return None
    latest = math.log(current / year_ago)
    mean, sd = _classic(past)
    median, mad = _robust(past)
    classic = (latest - mean) / sd if sd > 0 else None
    robust = (latest - median) / mad if mad > 0 else None
    severity = _severity(robust, p)
    stronger = latest >= median
    change = (math.exp(latest) - 1) * 100
    typical = (math.exp(median) - 1) * 100
    word = _unit_word(s.frequency)
    period = _period_phrase(when, s.frequency)
    adjective = {"high": "Unusually", "notable": "Notably", "low": "Slightly", "none": ""}[severity]
    strong_weak = "strong" if stronger else "weak"
    headline = (
        f"{s.name} {change:+.1f}% on a year earlier {period}, a usual change"
        if severity == "none"
        else (
            f"{s.name} {adjective.lower()} {strong_weak} {period}: {change:+.1f}% on a year earlier"
        )
    )
    explanation = (
        f"{adjective} {strong_weak} compared with a year earlier: over the last {len(past)} "
        f"{_units(s.frequency)} the change on the same {word} a year before was typically "
        f"{typical:+.1f}%; this {word} it was {change:+.1f}%."
        if severity != "none"
        else f"A usual year-on-year change: typically {typical:+.1f}% over the last "
        f"{len(past)} {_units(s.frequency)}."
    )
    calculation = (
        f"Current {fmt(current, s.unit_symbol)}; the same {word} a year earlier "
        f"{fmt(year_ago, s.unit_symbol)}; change {change:+.1f}% (log {latest:+.4f}); past "
        f"{len(past)} year-on-year log changes: median {median:+.4f}, MAD-based spread "
        f"{mad:.4f}, mean {mean:+.4f}, SD {sd:.4f}. Robust score {robust:+.1f}; classic score "
        f"{classic:+.1f}."
        if robust is not None and classic is not None
        else f"Current {fmt(current, s.unit_symbol)}; past year-on-year changes have no spread, "
        "so no score."
    )
    return Signal(
        series_key=s.key,
        signal_type="ANOMALY",
        period_start=when,
        current_value=current,
        previous_value=year_ago,
        baseline_value=year_ago,
        abs_change=current - year_ago,
        pct_change=change,
        score=_round(classic),
        robust_score=_round(robust),
        severity=severity,
        direction="up" if stronger else "down",
        confidence=_confidence(len(history), minimum, classic, robust),
        basis="year_on_year",
        baseline_definition=(
            f"the same {word} a year earlier, against the last {len(past)} year-on-year changes"
        ),
        window_start=history[-RESIDUAL_WINDOW[s.frequency] :][0][0],
        window_end=history[-1][0],
        sample_size=len(past),
        params=p,
        headline=headline,
        explanation=explanation,
        calculation=calculation,
    )


def _change_only(
    s: SeriesData,
    when: date,
    current: float,
    previous: float,
    pct: float | None,
    n: int,
    minimum: int,
    p: Params,
) -> Signal:
    """Too little history for an anomaly (Part 6): report the change, say why, no score."""
    period = _period_phrase(when, s.frequency)
    change = f"{pct:+.1f}%" if pct is not None else f"{current - previous:+,.2f}"
    return Signal(
        series_key=s.key,
        signal_type="PERCENT_CHANGE",
        period_start=when,
        current_value=current,
        previous_value=previous,
        baseline_value=None,
        abs_change=current - previous,
        pct_change=pct,
        score=None,
        robust_score=None,
        severity="none",
        direction="up" if current > previous else "down" if current < previous else "flat",
        confidence="low",
        basis="move",
        baseline_definition=f"none: {n} of the {minimum} {_units(s.frequency)} of history needed",
        window_start=None,
        window_end=None,
        sample_size=n,
        params=p,
        headline=f"{s.name} {change} {period}",
        explanation=(
            f"Change from the previous {_unit_word(s.frequency)} only: there is not yet enough "
            f"history ({n} of {minimum} {_units(s.frequency)}) to say whether this is unusual."
        ),
        calculation=(
            f"Current {fmt(current, s.unit_symbol)}; previous {fmt(previous, s.unit_symbol)}; "
            f"change {change}."
        ),
    )


def _units(frequency: str) -> str:
    return {"daily": "trading days", "weekly": "weeks", "monthly": "months"}[frequency]


def _unit_word(frequency: str) -> str:
    return {"daily": "day", "weekly": "week", "monthly": "month"}[frequency]


def _round(x: float | None) -> float | None:
    return None if x is None else round(x, 2)


def recent(series: SeriesData, periods: int, params: Params | None = None) -> list[Signal]:
    r"""Signals for each of the last \`periods\` observations (for the Overview time ranges)."""
    out: list[Signal] = []
    for d, _ in series.points[-periods:]:
        sig = evaluate(series, at=d, params=params)
        if sig is not None:
            out.append(sig)
    return out
