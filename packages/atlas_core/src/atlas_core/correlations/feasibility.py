# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Gate B: data and correlation feasibility (Part 9, Slice 4).

Runs the engine on every real (non-demo) series as currently known, together with negative
controls (series whose timing has been destroyed), in ONE false-discovery-controlled scan,
checks the relationships economics says must exist, persists the results, and writes
docs/validation/feasibility.md. The report is generated from the numbers, never typed by hand.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID

import numpy as np
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.correlations.engine import METHOD_VERSION, Params, Relationship, SeriesInput, scan
from atlas_core.version import code_version

# See the report: oil prices were administered before the 1970s; the daily series start in 2006.
ANALYSIS_START = date(2006, 1, 1)
CONTROL_SEED = 20261002


class SeriesInfo(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    dataset_id: str
    source_key: str
    key: str = ""  # the analysis key: source_key, qualified by dataset when not unique
    name: str
    frequency: str
    kind: str
    aggregation: str
    first: date
    last: date
    n: int
    licence_complete: bool
    visible: bool
    source_id: str = ""
    licence_reviewer: str | None = None


class Expectation(BaseModel):
    model_config = ConfigDict(frozen=True)

    a: str
    b: str
    sign: Literal[1, -1]
    max_abs_lag: int
    why: str


EXPECTED: list[Expectation] = [
    Expectation(
        a="PET.RBRTE.D",
        b="PET.RWTC.D",
        sign=1,
        max_abs_lag=1,
        why="Daily Brent and WTI (EIA) price the same light sweet crude; closing times differ",
    ),
    Expectation(
        a="PET.RWTC.D",
        b="PET.EER_EPMRU_PF4_Y35NY_DPG.D",
        sign=1,
        max_abs_lag=1,
        why="Gasoline is refined from crude; its price tracks crude day to day",
    ),
    Expectation(
        a="Crude oil, Brent",
        b="Crude oil, WTI",
        sign=1,
        max_abs_lag=0,
        why="Two light sweet crude benchmarks arbitraged against each other",
    ),
    Expectation(
        a="Crude oil, Brent",
        b="Crude oil, Dubai",
        sign=1,
        max_abs_lag=0,
        why="Brent and Dubai price the same global crude market",
    ),
    Expectation(
        a="10 Yr", b="2 Yr", sign=1, max_abs_lag=0, why="Yields along one curve move together"
    ),
    Expectation(
        a="CRUDEOIL.TOTIMPSB.KTONS",
        b="CRUDEOIL.REFINOBS.KTONS",
        sign=1,
        max_abs_lag=1,
        why="India imports most of the crude its refineries run",
    ),
    Expectation(
        a="DTWEXBGS",
        b="Gold",
        sign=-1,
        max_abs_lag=1,
        why="Dollar-priced gold tends to fall when the dollar strengthens",
    ),
]


class ControlSpec(BaseModel):
    model_config = ConfigDict(frozen=True)
    key: str
    based_on: str
    how: str


class Result(BaseModel):
    model_config = ConfigDict(frozen=True)

    computed_at: datetime
    vintage_as_of: datetime
    params: Params
    series: list[SeriesInfo]
    controls: list[ControlSpec]
    relationships: list[Relationship]
    pairs_tested: int


async def load_series(
    db: AsyncSession, *, as_of: datetime
) -> tuple[list[SeriesInfo], list[SeriesInput]]:
    rows = (
        await db.execute(
            text(
                """
                SELECT x.id, x.dataset_id, x.source_key, x.name, x.frequency, m.kind,
                       m.aggregation,
                       (d.licence_id IN (SELECT id FROM licence_publishable)) AS licence_complete,
                       (d.id IN (SELECT id FROM datasets_visible)) AS visible,
                       d.source_id, l.reviewer AS licence_reviewer
                  FROM series x JOIN datasets d ON d.id = x.dataset_id
                  LEFT JOIN licence_records l ON l.id = d.licence_id
                  JOIN metrics m ON m.id = x.metric_id
                 WHERE NOT d.is_demo AND x.frequency IN ('daily', 'weekly', 'monthly')
                   -- Personal-use data (0013) never enters the published scan.
                   AND NOT coalesce(l.personal_use, false)
                 ORDER BY x.dataset_id, x.source_key
                """
            )
        )
    ).all()
    infos: list[SeriesInfo] = []
    inputs: list[SeriesInput] = []
    counts = Counter(r.source_key for r in rows)
    for r in rows:
        # Source keys are unique within a dataset, not across them ("total" could recur).
        key = r.source_key if counts[r.source_key] == 1 else f"{r.dataset_id}/{r.source_key}"
        points = (
            await db.execute(
                text(
                    "SELECT period_start, value FROM observations_as_of(:s, :t) "
                    "WHERE value IS NOT NULL AND period_start >= :start ORDER BY period_start"
                ),
                {"s": r.id, "t": as_of, "start": ANALYSIS_START},
            )
        ).all()
        if not points:
            continue
        infos.append(
            SeriesInfo(
                id=r.id,
                dataset_id=r.dataset_id,
                source_key=r.source_key,
                key=key,
                name=r.name,
                frequency=r.frequency,
                kind=r.kind,
                aggregation=r.aggregation,
                first=points[0][0],
                last=points[-1][0],
                n=len(points),
                licence_complete=r.licence_complete,
                visible=r.visible,
                source_id=r.source_id,
                licence_reviewer=r.licence_reviewer,
            )
        )
        inputs.append(
            SeriesInput(
                key=key,
                name=r.name,
                frequency=r.frequency,
                kind=r.kind,
                aggregation=r.aggregation,
                points=[(p, float(v)) for p, v in points],
            )
        )
    return infos, inputs


def controls(inputs: Sequence[SeriesInput]) -> tuple[list[SeriesInput], list[ControlSpec]]:
    """Two negative controls per base series: the changes shuffled (same distribution, no
    timing), and the series circularly shifted far beyond the lag window. Neither may be
    "discovered" against anything."""
    rng = np.random.default_rng(CONTROL_SEED)
    out: list[SeriesInput] = []
    specs: list[ControlSpec] = []
    picks = [
        s
        for s in inputs
        if s.key
        in {
            "Crude oil, Brent",
            "10 Yr",
            "DTWEXBGS",
            "Copper",
            "CRUDEOIL.TOTIMPSB.KTONS",
            "PET.RWTC.D",
        }
    ]
    for s in picks:
        values = np.array([v for _, v in s.points])
        dates = [d for d, _ in s.points]
        positive = s.kind != "rate" and bool((values > 0).all())
        steps = np.diff(np.log(values)) if positive else np.diff(values)
        shuffled = rng.permutation(steps)
        start = np.log(values[0]) if positive else values[0]
        levels = np.concatenate([[start], start + np.cumsum(shuffled)])
        if positive:
            levels = np.exp(levels)
        key = f"control: shuffled {s.key}"
        out.append(
            s.model_copy(
                update={
                    "key": key,
                    "name": key,
                    "points": list(zip(dates, levels.tolist(), strict=True)),
                }
            )
        )
        specs.append(ControlSpec(key=key, based_on=s.key, how="period changes randomly permuted"))
        # A distinct random shift per control: equal shifts would keep two controls aligned
        # with each other in time and preserve their real co-movement.
        shift = int(rng.integers(len(values) // 4, 3 * len(values) // 4))
        key = f"control: shifted {s.key}"
        out.append(
            s.model_copy(
                update={
                    "key": key,
                    "name": key,
                    "points": list(zip(dates, np.roll(values, shift).tolist(), strict=True)),
                }
            )
        )
        specs.append(
            ControlSpec(
                key=key,
                based_on=s.key,
                how=f"circularly shifted by {shift} periods (far beyond the lag window)",
            )
        )
    return out, specs


async def run(db: AsyncSession, *, params: Params | None = None) -> Result:
    params = params or Params()
    as_of = datetime.now(UTC)
    infos, inputs = await load_series(db, as_of=as_of)
    extra, specs = controls(inputs)
    relationships = scan(inputs, params, controls=extra)
    by_key = {i.key: i.id for i in infos}
    real = [r for r in relationships if r.leader in by_key and r.follower in by_key]
    # Each scan replaces the last one entirely: pairs, keys and methods all change over time.
    await db.execute(text("DELETE FROM series_relationships"))
    for r in real:
        await db.execute(
            text(
                """
                INSERT INTO series_relationships (leader_series_id, follower_series_id, status,
                  frequency, alignment, transformation, lag, r_pearson, r_spearman, ci_low,
                  ci_high, n, n_effective, p_value, p_lag_adjusted, q_value, lag_profile,
                  lag_margin, stable, block_r, methods_disagree, period_start, period_end,
                  vintage_as_of, pairs_tested, method, params, code_version)
                VALUES (:a, :b, :status, :freq, :align, CAST(:tr AS jsonb), :lag, :rp, :rs, :lo,
                  :hi, :n, :neff, :p, :padj, :q, CAST(:prof AS jsonb), :margin, :stable,
                  CAST(:blocks AS jsonb), :dis, :ps, :pe, :asof, :pairs, :method,
                  CAST(:params AS jsonb), :code)
                """
            ),
            {
                "a": by_key[r.leader],
                "b": by_key[r.follower],
                "status": r.status,
                "freq": r.frequency,
                "align": r.alignment,
                "tr": json.dumps(r.transformation),
                "lag": r.lag,
                "rp": r.r_pearson,
                "rs": r.r_spearman,
                "lo": r.ci_low,
                "hi": r.ci_high,
                "n": r.n,
                "neff": r.n_effective,
                "p": r.p_value,
                "padj": r.p_lag_adjusted,
                "q": r.q_value,
                "prof": json.dumps([p.model_dump() for p in r.lag_profile]),
                "margin": r.lag_margin,
                "stable": r.stable,
                "blocks": json.dumps(r.block_r),
                "dis": r.methods_disagree,
                "ps": r.period_start,
                "pe": r.period_end,
                "asof": as_of,
                "pairs": len(relationships),
                "method": r.method,
                "params": r.params.model_dump_json(),
                "code": code_version(),
            },
        )
    return Result(
        computed_at=datetime.now(UTC),
        vintage_as_of=as_of,
        params=params,
        series=infos,
        controls=specs,
        relationships=relationships,
        pairs_tested=len(relationships),
    )


# ------------------------------------------------------------------------------ report


def _find(result: Result, a: str, b: str) -> Relationship | None:
    for r in result.relationships:
        if {r.leader, r.follower} == {a, b}:
            return r
    return None


def _fmt(x: float | None, digits: int = 2) -> str:
    return "–" if x is None else f"{x:.{digits}f}"


def _q(x: float | None) -> str:
    return "–" if x is None else ("<0.001" if x < 0.001 else f"{x:.3f}")


def _lag_text(r: Relationship) -> str:
    if r.lag is None:
        return "–"
    if r.lag == 0:
        return "same period"
    leader, follower, k = (
        (r.leader, r.follower, r.lag) if r.lag > 0 else (r.follower, r.leader, -r.lag)
    )
    unit = {"daily": "day", "weekly": "week", "monthly": "month"}[r.frequency]
    return f"{leader} leads {follower} by {k} {unit}{'s' if k > 1 else ''}"


def sanity(result: Result) -> list[tuple[Expectation, Relationship | None, bool]]:
    out = []
    for e in EXPECTED:
        r = _find(result, e.a, e.b)
        ok = bool(
            r is not None
            and r.status == "discovered"
            and r.r_pearson is not None
            and np.sign(r.r_pearson) == e.sign
            and r.lag is not None
            and abs(r.lag) <= e.max_abs_lag
        )
        out.append((e, r, ok))
    return out


def render(result: Result, *, idempotency: Sequence[tuple[str, str, str]]) -> str:
    keys_control = {c.key for c in result.controls}
    discovered = [r for r in result.relationships if r.status == "discovered"]
    control_hits = [r for r in discovered if r.leader in keys_control or r.follower in keys_control]
    real_hits = [r for r in discovered if r not in control_hits]
    expected_pairs = {frozenset((e.a, e.b)) for e in EXPECTED}
    surprising = [r for r in real_hits if frozenset((r.leader, r.follower)) not in expected_pairs]
    checks = sanity(result)
    sources = sorted({s.source_id or s.dataset_id for s in result.series})
    passed_sanity = sum(ok for _, _, ok in checks)
    go = (
        len(result.series) >= 12
        and len(sources) >= 4
        and not control_hits
        and passed_sanity >= len(checks) - 1
    )
    p = result.params
    lines: list[str] = []
    w = lines.append
    w("# Gate B — data and correlation feasibility")
    w("")
    w(
        f"Generated by `atlas analyze feasibility` on {result.computed_at:%Y-%m-%d %H:%M} UTC, "
        "from the "
        f"database as known at {result.vintage_as_of:%Y-%m-%d %H:%M} UTC ({METHOD_VERSION}, "
        f"{code_version()}). Numbers in this file come from the run; nothing is typed by hand. "
        "The narrative sections are marked **Assessment**."
    )
    w("")
    w("## Recommendation")
    w("")
    w(f"**{'GO' if go else 'NO-GO'}** for Slice 5, on these grounds:")
    w("")
    w(f"- {len(result.series)} real series from {len(sources)} sources (target: ≥ 12 from ≥ 4).")
    w(
        f"- {passed_sanity} of {len(checks)} sanity relationships recovered with the expected "
        "sign and lag."
    )
    w(
        f"- {len(control_hits)} discoveries involving the {len(result.controls)} negative controls "
        "(must be 0)."
    )
    loose = [
        r
        for r in result.relationships
        if (r.leader in keys_control or r.follower in keys_control)
        and r.q_value is not None
        and r.q_value <= 0.05
        and abs(r.r_pearson or 0) >= p.min_abs_r
        and abs(r.r_spearman or 0) >= p.min_abs_r
        and (r.r_pearson or 0) * (r.r_spearman or 0) > 0
    ]
    w(
        f"- Sensitivity: at the looser q ≤ 0.05, {len(loose)} control "
        f"pair{'s' if len(loose) != 1 else ''} would pass, which is within what a 5% "
        f"false-discovery rate allows. ATLAS uses q ≤ {p.fdr_q}; this line is printed so the "
        "threshold cannot be quietly tuned."
    )
    weak_floor = 0.2
    weak = [
        r
        for r in result.relationships
        if (r.leader in keys_control or r.follower in keys_control)
        and r.q_value is not None
        and r.q_value <= p.fdr_q
        and abs(r.r_pearson or 0) >= weak_floor
        and abs(r.r_spearman or 0) >= weak_floor
        and (r.r_pearson or 0) * (r.r_spearman or 0) > 0
    ]
    w(
        f"- Sensitivity: at the earlier effect-size floor |r| ≥ {weak_floor}, {len(weak)} control "
        f"pair{'s' if len(weak) != 1 else ''} would pass at q ≤ {p.fdr_q}. ATLAS requires "
        f"|r| ≥ {p.min_abs_r} (raised on 2026-10-03 when the scan grew to thousands of pairs)."
    )
    w(
        f"- {len(real_hits)} relationships discovered among {result.pairs_tested} pairs tested "
        f"(false-discovery rate held at q ≤ {p.fdr_q})."
    )
    w("")
    has_eia = any(s.dataset_id.startswith("eia_") for s in result.series)
    gated = sorted({s.dataset_id for s in result.series if not s.visible})
    caveats = []
    if not has_eia:
        caveats.append(
            "the EIA series that Part 9 names are not in this run (they need the EIA API key); "
            "World Bank monthly averages stand in for the crude checks"
        )
    if gated:
        caveats.append(
            f"{', '.join(gated)} {'is' if len(gated) == 1 else 'are'} loaded but hidden from "
            "customers until the licence record is complete; analysed here because feasibility "
            "is internal"
        )
    drafts = sorted(
        {s.dataset_id for s in result.series if s.licence_reviewer == "engineering draft"}
    )
    if drafts:
        caveats.append(
            f"the licence records for {', '.join(drafts)} are engineering drafts awaiting "
            "product-owner confirmation"
        )
    if not caveats:
        caveats.append("none recorded by this run")
    w("**Assessment — caveats the product owner should weigh:** " + "; ".join(caveats) + ".")
    w("")
    w("## Method")
    w("")
    w(
        "Changes, not levels (log changes for positive prices, indices and volumes; first "
        "differences for "
        "rates). Series of different cadence are aligned to the coarser one (mean, or end of "
        "period for "
        f"stocks). Lags scanned: ±10 business days, ±8 weeks or ±6 months. A pair needs at least "
        f"{p.min_overlap} overlapping changes and an effective sample (after autocorrelation) of "
        "at least "
        f"{p.min_effective_n:g}. p-values use the effective n, are Bonferroni-adjusted for the "
        "number of "
        "lags scanned, then Benjamini–Hochberg across **all** pairs, controls included. A "
        "discovery needs "
        f"q ≤ {p.fdr_q}, |r| ≥ {p.min_abs_r}, and a rank (Spearman) correlation of the same "
        f"sign with |ρ| ≥ {p.min_abs_r}, so a few extreme moves cannot make a discovery. The "
        "effective sample is never allowed to exceed the real one. "
        f"Stability: the overlap is split into up to "
        f"{p.stability_blocks} contiguous blocks; stable means the same sign in every block and a "
        "spread of "
        f"at most {p.max_block_spread}. Spearman is reported alongside Pearson. Analysis window: "
        "from "
        f"{ANALYSIS_START.isoformat()} (before the 1970s, oil prices were administered — the "
        "World Bank "
        "file shows Brent and Dubai at the identical fixed price — and the daily series start in "
        "2006)."
    )
    w("")
    w("## Series: coverage, cadence, history and licence")
    w("")
    w("| Dataset | Series | Cadence | From | To | Values | Years | Licence | Shown to customers |")
    w("|---|---|---|---|---|---|---|---|---|")
    for s in result.series:
        years = (s.last - s.first).days / 365.25
        draft = " (draft)" if s.licence_reviewer == "engineering draft" else ""
        licence = f"complete{draft}" if s.licence_complete else "**incomplete**"
        w(
            f"| `{s.dataset_id}` | {s.name} | {s.frequency} | {s.first} | {s.last} | {s.n:,} | "
            f"{years:.1f} | {licence} | "
            f"{'yes' if s.visible else '**no — gated**'} |"
        )
    w("")
    w(
        "“Draft” marks a licence record written by the build and not yet confirmed by the "
        "product owner (Admin → Licences)."
    )
    w("")
    w("## Idempotent refresh")
    w("")
    w("| Evidence | Where |")
    w("|---|---|")
    for what, where, detail in idempotency:
        w(f"| {what} | {where}{(' — ' + detail) if detail else ''} |")
    w("")
    w("## Sanity checks: relationships economics says must exist")
    w("")
    w("| Pair | Expected | Found | r (95% CI) | Spearman | Lag | n (eff.) | q | Stable | Result |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for e, r, ok in checks:
        exp = f"{'positive' if e.sign > 0 else 'negative'}, lag ≤ {e.max_abs_lag}"
        if r is None:
            w(f"| {e.a} ~ {e.b} | {exp} | not tested | – | – | – | – | – | – | **missing** |")
            continue
        w(
            f"| {e.a} ~ {e.b} | {exp} | {r.status.replace('_', ' ')} | {_fmt(r.r_pearson)} "
            f"({_fmt(r.ci_low)} to {_fmt(r.ci_high)}) | {_fmt(r.r_spearman)} | {_lag_text(r)} | "
            f"{r.n} ({r.n_effective:.0f}) | {_q(r.q_value)} | {'yes' if r.stable else 'no'} | "
            f"{'pass' if ok else '**fail**'} |"
        )
    w("")
    w("Why each is expected: " + "; ".join(f"*{e.a} ~ {e.b}*: {e.why}" for e in EXPECTED) + ".")
    w("")
    w("## Negative controls")
    w("")
    w("| Control | Built from | How |")
    w("|---|---|---|")
    for c in result.controls:
        w(f"| {c.key} | {c.based_on} | {c.how} |")
    w("")
    w(
        "Each control was scanned against every real series (never against another control), "
        "in the same FDR family as the real pairs. Discoveries involving a control: "
        f"**{len(control_hits)}**."
    )
    for r in control_hits:
        w(f"- {r.leader} ~ {r.follower}: r {_fmt(r.r_pearson)}, q {_q(r.q_value)}")
    w("")
    w("## Discovered relationships")
    w("")
    w("All are STATISTICAL: “historically related”, never causal (Part 6).")
    w("")
    w("| Pair | r (95% CI) | Spearman | Lag | Lag margin | n (eff.) | q | Stable | Note |")
    w("|---|---|---|---|---|---|---|---|---|")
    for r in sorted(real_hits, key=lambda r: -abs(r.r_pearson or 0)):
        note = []
        if frozenset((r.leader, r.follower)) not in expected_pairs:
            note.append("exploratory")
        if not r.stable:
            note.append("unstable")
        if r.methods_disagree:
            note.append("Pearson and Spearman disagree")
        w(
            f"| {r.leader} ~ {r.follower} | {_fmt(r.r_pearson)} ({_fmt(r.ci_low)} to "
            f"{_fmt(r.ci_high)}) | "
            f"{_fmt(r.r_spearman)} | {_lag_text(r)} | {_fmt(r.lag_margin)} | {r.n} "
            f"({r.n_effective:.0f}) | "
            f"{_q(r.q_value)} | {'yes' if r.stable else 'no'} | {', '.join(note) or 'expected'} |"
        )
    w("")
    w(
        f"**Surprising or exploratory** (not in the expected list): {len(surprising)}. These are "
        "shown to "
        "users as “exploratory”, with sample size and stability, and are never upgraded to causal "
        "links "
        "automatically; a curator may propose them as candidates (Slice 7)."
    )
    w("")
    insufficient = [
        r
        for r in result.relationships
        if r.status == "insufficient_data"
        and r.leader not in keys_control
        and r.follower not in keys_control
    ]
    w(
        f"Pairs with too little overlapping data to say anything: {len(insufficient)} (reported "
        "as nothing, "
        "by design)."
    )
    w("")
    return "\n".join(lines) + "\n"
