# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Signals in the database: compute (as the pipeline's derive step or on demand), keep a
revision trail, cluster related moves, and rank the "What changed?" feed (Part 6).

Rules carried out here:
- No signal is raised on a stale series (Part 6): a dataset whose data last changed longer
  ago than its stale threshold gets none.
- Revisions: when a recomputed signal differs from the stored one, the old row is kept,
  marked superseded, and the new one says why (Part 6: "note when a past signal changed").
- Only Notable and High signals are stored; the rest is noise for a feed.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.db.engine import Database
from atlas_core.pipelines.framework.dataset_config import Freshness
from atlas_core.pipelines.framework.freshness import Status, status
from atlas_core.provenance import DataMeta, Envelope, SourceRef
from atlas_core.signals.engine import METHOD_VERSION, Params, SeriesData, Signal, recent
from atlas_core.version import code_version

LOOKBACK_PERIODS = {"daily": 260, "weekly": 53, "monthly": 13}
STORED = {"high", "notable"}
SEVERITY_WEIGHT = {"high": 3.0, "notable": 2.0}
HALF_LIFE_DAYS = {"daily": 10.0, "weekly": 21.0, "monthly": 60.0}
# How long after a period ends its data usually arrives. "What changed in the last 30 days"
# must include August's monthly figures published in mid-September, although August
# ended more than 30 days ago.
WATCHED_BOOST = 1.5
PUBLICATION_LAG_DAYS = {"daily": 3, "weekly": 7, "monthly": 31}


def period_end(start: date, frequency: str) -> date:
    if frequency == "monthly":
        following = date(start.year + start.month // 12, start.month % 12 + 1, 1)
        return following - timedelta(days=1)
    if frequency == "weekly":
        return start + timedelta(days=6)
    return start


def in_window(start: date, frequency: str, since: date) -> bool:
    """A period is in the window if it ended there, or its data would normally have been
    published there."""
    return period_end(start, frequency) + timedelta(days=PUBLICATION_LAG_DAYS[frequency]) >= since


CLASS_OF_FILTER = {
    "crude": {"crude_oil"},
    "products": {"refined_product"},
    "gas": {"natural_gas"},
    "metals": {"precious_metal", "base_metal"},
    "agriculture": {"agriculture", "fertilizer"},
}


class ComputeReport(BaseModel):
    model_config = ConfigDict(frozen=True)
    series: int
    stored: int
    superseded: int
    unchanged: int
    retired: int
    skipped_stale: int
    clusters: int


async def _series_rows(db: AsyncSession, series_ids: Sequence[UUID] | None) -> list[Any]:
    result = await db.execute(
        text(
            """
                SELECT x.id, x.name, x.frequency, m.kind, x.unit_id, u.symbol, d.id AS dataset_id,
                       d.freshness,
                       (SELECT max(o.known_at) FROM observations o
                          JOIN series y ON y.id = o.series_id
                         WHERE y.dataset_id = d.id) AS last_change
                  FROM series x JOIN datasets d ON d.id = x.dataset_id
                  JOIN metrics m ON m.id = x.metric_id JOIN units u ON u.id = x.unit_id
                 WHERE x.frequency IN ('daily', 'weekly', 'monthly')
                   -- Personal-use data (0013) is context for one person, not a signal source.
                   AND d.licence_id NOT IN (SELECT id FROM licence_records WHERE personal_use)
                   AND (CAST(:ids AS uuid[]) IS NULL OR x.id = ANY(CAST(:ids AS uuid[])))
                """
        ),
        {"ids": list(series_ids) if series_ids is not None else None},
    )
    return list(result.all())


async def compute(
    db: AsyncSession, series_ids: Sequence[UUID] | None = None, params: Params | None = None
) -> ComputeReport:
    """(Re)compute recent signals for the given series (all when None), then recluster."""
    params = params or Params()
    now = datetime.now(UTC)
    stored = superseded = unchanged = stale = retired = 0
    rows = await _series_rows(db, series_ids)
    for row in rows:
        health = status(
            last_success=row.last_change,
            last_run_failed=False,
            now=now,
            freshness=Freshness.model_validate(row.freshness),
        )
        if health in {Status.STALE, Status.NEVER}:
            stale += 1
            continue
        points = (
            await db.execute(
                text(
                    "SELECT period_start, value, known_at FROM observations_current "
                    "WHERE series_id = :s AND value IS NOT NULL ORDER BY period_start"
                ),
                {"s": row.id},
            )
        ).all()
        if len(points) < 2:
            continue
        known_at = {p.period_start: p.known_at for p in points}
        data = SeriesData(
            key=str(row.id),
            name=row.name,
            frequency=row.frequency,
            kind=row.kind,
            unit=row.unit_id,
            unit_symbol=row.symbol,
            points=[(p.period_start, float(p.value)) for p in points],
        )
        evaluated = recent(data, LOOKBACK_PERIODS[row.frequency], params)
        if not evaluated:
            continue
        keep = {s.period_start: s for s in evaluated if s.severity in STORED}
        for sig in keep.values():
            outcome = await _upsert(db, row.id, sig, known_at[sig.period_start])
            stored += outcome == "new"
            superseded += outcome == "superseded"
            unchanged += outcome == "unchanged"
        retired += await _retire(db, row.id, evaluated[0].period_start, set(keep))
    clusters = await recluster(db)
    return ComputeReport(
        series=len(rows),
        stored=stored,
        superseded=superseded,
        unchanged=unchanged,
        retired=retired,
        skipped_stale=stale,
        clusters=clusters,
    )


async def _upsert(
    db: AsyncSession, series_id: UUID, sig: Signal, known_at: datetime
) -> Literal["new", "superseded", "unchanged"]:
    existing = (
        await db.execute(
            text(
                "SELECT id, current_value, robust_score, severity, headline, calculation, "
                "explanation, baseline_definition "
                "FROM signals "
                "WHERE series_id = :s AND period_start = :p AND signal_type = :t "
                "AND method = :m AND superseded_by IS NULL"
            ),
            {"s": series_id, "p": sig.period_start, "t": sig.signal_type, "m": sig.method},
        )
    ).one_or_none()
    if existing is not None and _same(existing, sig):
        return "unchanged"
    note = None
    if existing is not None:
        # Say what actually changed: a data revision is news to the analyst; a wording or
        # method update is not, and must not be presented as one.
        value_changed = not math.isclose(existing.current_value, sig.current_value, rel_tol=1e-12)
        note = (
            f"Recomputed after the source revised the data: the value changed from "
            f"{existing.current_value:,.4g} to {sig.current_value:,.4g}."
            if value_changed
            else "Recomputed with an updated method or wording; the value is unchanged."
        )
        # Step aside first (the partial unique index allows one current row): point at itself,
        # then at the new row once it exists.
        await db.execute(
            text("UPDATE signals SET superseded_by = id WHERE id = :id"), {"id": existing.id}
        )
    new_id: UUID = (
        await db.execute(
            text(
                """
                INSERT INTO signals (series_id, signal_type, period_start, current_value,
                  previous_value, baseline_value, abs_change, pct_change, score, robust_score,
                  severity, direction, confidence, basis, baseline_definition, window_start,
                  window_end, sample_size, params, method, code_version, headline, explanation,
                  calculation, data_known_at, revision_note)
                VALUES (:s, :t, :p, :cv, :pv, :bv, :ac, :pc, :sc, :rs, :sev, :dir, :conf, :basis,
                  :bdef, :ws, :we, :n, CAST(:params AS jsonb), :m, :code, :head, :exp, :calc,
                  :known, :note)
                RETURNING id
                """
            ),
            {
                "s": series_id,
                "t": sig.signal_type,
                "p": sig.period_start,
                "cv": sig.current_value,
                "pv": sig.previous_value,
                "bv": sig.baseline_value,
                "ac": sig.abs_change,
                "pc": sig.pct_change,
                "sc": sig.score,
                "rs": sig.robust_score,
                "sev": sig.severity,
                "dir": sig.direction,
                "conf": sig.confidence,
                "basis": sig.basis,
                "bdef": sig.baseline_definition,
                "ws": sig.window_start,
                "we": sig.window_end,
                "n": sig.sample_size,
                "params": sig.params.model_dump_json(),
                "m": sig.method,
                "code": code_version(),
                "head": sig.headline,
                "exp": sig.explanation,
                "calc": sig.calculation,
                "known": known_at,
                "note": note,
            },
        )
    ).scalar_one()
    if existing is not None:
        await db.execute(
            text("UPDATE signals SET superseded_by = :n WHERE id = :id"),
            {"n": new_id, "id": existing.id},
        )
        return "superseded"
    return "new"


def _same(existing: Any, sig: Signal) -> bool:
    """Unchanged only if everything a reader sees is identical (value, score, words)."""
    return (
        math.isclose(existing.current_value, sig.current_value, rel_tol=1e-12)
        and existing.severity == sig.severity
        and existing.robust_score == sig.robust_score
        and existing.headline == sig.headline
        and existing.calculation == sig.calculation
        and existing.explanation == sig.explanation
        and existing.baseline_definition == sig.baseline_definition
    )


async def _retire(db: AsyncSession, series_id: UUID, since: date, kept: set[date]) -> int:
    """Signals in the recomputed range step aside with a note saying why - replaced by a newer
    method, or no longer unusual. They are kept for the record, never silently deleted."""
    replaced = await db.execute(
        text(
            "UPDATE signals SET superseded_by = id, revision_note = :note "
            "WHERE series_id = :s AND superseded_by IS NULL AND period_start >= :since "
            "AND method <> :m"
        ),
        {
            "s": series_id,
            "since": since,
            "m": METHOD_VERSION,
            "note": f"Replaced by a recomputation with {METHOD_VERSION}.",
        },
    )
    dropped = await db.execute(
        text(
            "UPDATE signals SET superseded_by = id, revision_note = :note "
            "WHERE series_id = :s AND superseded_by IS NULL AND period_start >= :since "
            "AND NOT (period_start = ANY(CAST(:kept AS date[])))"
        ),
        {
            "s": series_id,
            "since": since,
            "kept": sorted(kept),
            "note": f"No longer flagged when recomputed with {METHOD_VERSION}.",
        },
    )
    return int((replaced.rowcount or 0) + (dropped.rowcount or 0))  # type: ignore[attr-defined]


async def recluster(db: AsyncSession) -> int:
    """Union related current signals in the same month: same place and commodity, or series with
    a discovered statistical relationship. Clusters of one are not clusters."""
    rows = (
        await db.execute(
            text(
                """
                SELECT s.id, s.series_id, date_trunc('month', s.period_start)::date AS month,
                       x.entity_id, e.name AS entity_name, coalesce(c.key, m.domain) AS commodity,
                       coalesce(cn.name, '') AS commodity_name,
                       d.is_demo
                  FROM signals s JOIN series x ON x.id = s.series_id
                  JOIN datasets d ON d.id = x.dataset_id
                  JOIN entities e ON e.id = x.entity_id JOIN metrics m ON m.id = x.metric_id
                  LEFT JOIN LATERAL (
                    SELECT coalesce(root.metadata->>'key', ce.metadata->>'key') AS key
                      FROM entities ce LEFT JOIN commodity_taxonomy t ON t.entity_id = ce.id
                      LEFT JOIN entities root ON root.id = t.parent_commodity_id
                     WHERE ce.id = m.commodity_id) c ON true
                  LEFT JOIN entities cn ON cn.metadata->>'key' = c.key AND cn.type_id = 'commodity'
                 WHERE s.superseded_by IS NULL AND s.period_start >= current_date - 400
                """
            )
        )
    ).all()
    related = {
        frozenset((a, b))
        for a, b in (
            await db.execute(
                text(
                    "SELECT leader_series_id, follower_series_id FROM series_relationships "
                    "WHERE status = 'discovered'"
                )
            )
        ).all()
    }
    parent = {r.id: r.id for r in rows}

    def find(x: UUID) -> UUID:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_month: dict[date, list[Any]] = defaultdict(list)
    for r in rows:
        by_month[r.month].append(r)
    reasons: dict[UUID, set[str]] = defaultdict(set)
    for members in by_month.values():
        for i, a in enumerate(members):
            for b in members[i + 1 :]:
                # Demo and live data are never mixed (non-negotiable 1), not even in a story.
                if a.series_id == b.series_id or a.is_demo != b.is_demo:
                    continue
                why = None
                if a.entity_id == b.entity_id and a.commodity == b.commodity:
                    why = "same place and commodity"
                elif frozenset((a.series_id, b.series_id)) in related:
                    why = "historically related (statistical)"
                if why:
                    ra, rb = find(a.id), find(b.id)
                    parent[ra] = rb
                    reasons[rb] |= {why} | reasons.pop(ra, set())
    groups: dict[UUID, list[Any]] = defaultdict(list)
    for r in rows:
        groups[find(r.id)].append(r)
    await db.execute(text("UPDATE signals SET cluster_id = NULL WHERE cluster_id IS NOT NULL"))
    await db.execute(text("DELETE FROM signal_clusters"))
    made = 0
    for root, members in groups.items():
        series_count = len({m.series_id for m in members})
        if series_count < 2:
            continue
        lead = members[0]
        place = (
            lead.entity_name
            if all(m.entity_id == lead.entity_id for m in members)
            else "Several places"
        )
        subject = lead.commodity_name or lead.commodity.replace("_", " ")
        headline = f"{place} {subject.lower()}: {series_count} related moves in {lead.month:%B %Y}"
        cid = (
            await db.execute(
                text(
                    "INSERT INTO signal_clusters (headline, rationale) VALUES (:h, :r) RETURNING id"
                ),
                {
                    "h": headline,
                    "r": "; ".join(sorted(reasons.get(root, {"same place and commodity"}))),
                },
            )
        ).scalar_one()
        await db.execute(
            text("UPDATE signals SET cluster_id = :c WHERE id = ANY(:ids)"),
            {"c": cid, "ids": [m.id for m in members]},
        )
        made += 1
    return made


async def derive(database: Database, series_ids: list[UUID]) -> dict[str, int]:
    """The pipeline's derive stage (Part 5, stage 8): recompute signals for affected series."""
    async with database.sessions() as db, db.begin():
        report = await compute(db, series_ids)
    return report.model_dump()


# ---------------------------------------------------------------------------------- feed


class SignalCard(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    headline: str
    explanation: str
    severity: str
    direction: str
    confidence: str
    basis: str
    period_start: date
    current_value: float
    pct_change: float | None
    abs_change: float | None = None
    watched: bool = False
    score: float | None
    robust_score: float | None
    unit_symbol: str
    series_id: UUID
    series_name: str
    entity_id: UUID
    entity_name: str
    metric_name: str
    frequency: str
    dataset_id: str
    last_updated: datetime
    is_demo: bool
    cluster_id: UUID | None
    revision_note: str | None
    data_revised: bool  # the underlying value was revised by the source
    sparkline: list[float]
    rank_score: float


class Cluster(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID | None
    headline: str
    rationale: str | None
    signals: list[SignalCard]


RANGE_DAYS = {"7d": 7, "30d": 30, "90d": 90, "1y": 365}


async def feed(
    db: AsyncSession,
    *,
    region: str,
    commodity: str,
    range_: str,
    limit: int = 10,
    entity_id: UUID | None = None,
    watched: set[UUID] | None = None,
    signal_id: UUID | None = None,
) -> Envelope[list[Cluster]]:
    since = date.today() - timedelta(days=RANGE_DAYS[range_])
    rows = (
        await db.execute(
            text(
                """
                SELECT s.*, x.name AS series_name, x.entity_id, e.name AS entity_name,
                       m.name AS metric_name, m.importance, x.frequency, d.id AS dataset_id,
                       d.is_demo, u.symbol AS unit_symbol, src.id AS source_id,
                       src.name AS source_name, src.publisher AS source_publisher,
                       coalesce(l.attribution, src.name) AS source_attribution,
                       l.url AS source_licence_url, l.tier AS source_tier,
                       d.is_demo AS source_is_demo,
                       -- Where the series' market is: its place's country; else a regional
                       -- benchmark's market; crude benchmarks are global context; else the
                       -- dataset's country (US Gulf Coast diesel is a US market).
                       coalesce(iso.value, e.metadata->>'market',
                         CASE WHEN coalesce(et.class, root.class, ct.class) = 'crude_oil'
                              AND e.type_id = 'commodity' THEN NULL ELSE d.country END)
                         AS country_code,
                       -- The series' own commodity first (silver under a generic metal
                       -- price metric), else the metric's commodity.
                       coalesce(et.class, root.class, ct.class) AS commodity_class
                  FROM signals s JOIN series x ON x.id = s.series_id
                  JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN data_sources src ON src.id = d.source_id
                  LEFT JOIN licence_records l ON l.id = d.licence_id
                  JOIN entities e ON e.id = x.entity_id JOIN metrics m ON m.id = x.metric_id
                  JOIN units u ON u.id = x.unit_id
                  LEFT JOIN entities ctry ON ctry.id = coalesce(
                    e.country_id, CASE WHEN e.type_id = 'country' THEN e.id END)
                  LEFT JOIN entity_external_ids iso
                    ON iso.entity_id = ctry.id AND iso.scheme = 'iso3166_1_alpha2'
                  LEFT JOIN commodity_taxonomy ct ON ct.entity_id = m.commodity_id
                  LEFT JOIN commodity_taxonomy root ON root.entity_id = ct.parent_commodity_id
                  LEFT JOIN commodity_taxonomy et ON et.entity_id = x.entity_id
                 WHERE s.superseded_by IS NULL
                   AND (s.period_start >= :earliest OR CAST(:sid AS uuid) IS NOT NULL)
                   AND (CAST(:sid AS uuid) IS NULL OR s.id = CAST(:sid AS uuid))
                   AND (CAST(:entity AS uuid) IS NULL OR EXISTS (
                        SELECT 1 FROM entity_hierarchy h
                         WHERE h.ancestor_id = CAST(:entity AS uuid)
                           AND h.descendant_id = x.entity_id))
                """
            ),
            {"earliest": since - timedelta(days=62), "entity": entity_id, "sid": signal_id},
        )
    ).all()
    if signal_id is None:  # one signal's card is built whatever its age
        rows = [r for r in rows if in_window(r.period_start, r.frequency, since)]
    wanted_classes = CLASS_OF_FILTER.get(commodity)
    region_code = {"us": "US", "in": "IN"}.get(region)
    picked = [
        r
        for r in rows
        if (region_code is None or r.country_code in (region_code, None))
        and (wanted_classes is None or r.commodity_class in wanted_classes)
    ]
    today = date.today()
    cards: list[SignalCard] = []
    for r in picked:
        age = max((today - period_end(r.period_start, r.frequency)).days, 0)
        score = (
            SEVERITY_WEIGHT[r.severity]
            * (r.importance / 5)
            * 0.5 ** (age / HALF_LIFE_DAYS[r.frequency])
            * (1.0 if r.confidence == "high" else 0.8 if r.confidence == "medium" else 0.6)
            # Relevance to the organization's watchlists (Part 6 ranking).
            * (WATCHED_BOOST if watched and r.series_id in watched else 1.0)
        )
        spark = (
            (
                await db.execute(
                    text(
                        "SELECT value FROM observations_current "
                        "WHERE series_id = :s AND period_start <= :p "
                        "ORDER BY period_start DESC LIMIT 30"
                    ),
                    {"s": r.series_id, "p": r.period_start},
                )
            )
            .scalars()
            .all()
        )
        cards.append(
            SignalCard(
                id=r.id,
                headline=r.headline,
                explanation=r.explanation,
                severity=r.severity,
                direction=r.direction,
                confidence=r.confidence,
                basis=r.basis,
                period_start=r.period_start,
                current_value=r.current_value,
                pct_change=r.pct_change,
                abs_change=r.abs_change,
                watched=bool(watched and r.series_id in watched),
                score=r.score,
                robust_score=r.robust_score,
                unit_symbol=r.unit_symbol,
                series_id=r.series_id,
                series_name=r.series_name,
                entity_id=r.entity_id,
                entity_name=r.entity_name,
                metric_name=r.metric_name,
                frequency=r.frequency,
                dataset_id=r.dataset_id,
                last_updated=r.data_known_at,
                is_demo=r.is_demo,
                cluster_id=r.cluster_id,
                revision_note=r.revision_note,
                data_revised=bool(
                    r.revision_note and r.revision_note.startswith("Recomputed after the source")
                ),
                sparkline=[float(v) for v in reversed(spark) if v is not None],
                rank_score=round(score, 4),
            )
        )
    # Keep only the latest signal per series in the feed; older ones live on the detail page.
    latest: dict[UUID, SignalCard] = {}
    for c in sorted(cards, key=lambda c: c.period_start):
        latest[c.series_id] = c
    clusters: dict[UUID | None, list[SignalCard]] = defaultdict(list)
    for c in latest.values():
        clusters[c.cluster_id].append(c)
    meta_rows = {r.id: r for r in picked}
    headlines = {
        cid: (h, why)
        for cid, h, why in (
            await db.execute(text("SELECT id, headline, rationale FROM signal_clusters"))
        ).all()
    }
    out: list[Cluster] = []
    for cid, members in clusters.items():
        members.sort(key=lambda c: -c.rank_score)
        if cid is None or len(members) < 2:
            out.extend(
                Cluster(id=None, headline=m.headline, rationale=None, signals=[m]) for m in members
            )
        else:
            head, why = headlines.get(cid, (members[0].headline, None))
            out.append(
                Cluster(id=cid, headline=_shown(head, len(members)), rationale=why, signals=members)
            )
    out.sort(key=lambda c: -max(s.rank_score for s in c.signals))
    out = out[:limit]
    sources = [
        SourceRef(
            id=r.source_id,
            name=r.source_name,
            publisher=r.source_publisher,
            attribution=r.source_attribution,
            licence_url=r.source_licence_url,
            tier=r.source_tier,
            is_demo=r.source_is_demo,
        )
        for c in out
        for s in c.signals
        for r in [meta_rows[s.id]]
    ]
    as_of = max((s.last_updated for c in out for s in c.signals), default=None)
    return Envelope(data=out, meta=DataMeta.of(sources, as_of))


def _shown(headline: str, shown: int) -> str:
    """A story told under a filter says how much of it is on screen: "3 of 9 related moves"."""
    match = re.search(r"(\d+) related moves", headline)
    if match is None or int(match.group(1)) == shown:
        return headline
    return headline.replace(match.group(0), f"{shown} of {match.group(1)} related moves", 1)


class HistoryPoint(BaseModel):
    model_config = ConfigDict(frozen=True)
    period: date
    value: float


class SignalDetail(BaseModel):
    model_config = ConfigDict(frozen=True)

    card: SignalCard
    calculation: str
    baseline_definition: str
    window_start: date | None
    window_end: date | None
    sample_size: int
    score: float | None
    robust_score: float | None
    baseline_value: float | None
    previous_value: float | None
    method: str
    code_version: str
    params: dict[str, Any]
    computed_at: datetime
    history: list[HistoryPoint]
    earlier_versions: list[dict[str, Any]]


async def detail(db: AsyncSession, signal_id: UUID) -> Envelope[SignalDetail]:
    from atlas_core.errors import NotFoundError

    row = (
        await db.execute(
            text(
                "SELECT s.*, x.dataset_id FROM signals s JOIN series x ON x.id = s.series_id "
                "JOIN datasets_visible d ON d.id = x.dataset_id WHERE s.id = :id"
            ),
            {"id": signal_id},
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError("We could not find that signal.")
    # The same card code as the feed, for this one signal (not the whole year's feed).
    envelope = await feed(
        db, region="both", commodity="all", range_="1y", limit=1, signal_id=signal_id
    )
    card = next((s for c in envelope.data for s in c.signals if s.id == signal_id), None)
    if card is None:
        raise NotFoundError("That signal is no longer current.")
    history = (
        await db.execute(
            text(
                "SELECT period_start, value FROM observations_current WHERE series_id = :s "
                "AND value IS NOT NULL AND period_start >= :a ORDER BY period_start"
            ),
            {"s": row.series_id, "a": (row.window_start or row.period_start) - timedelta(days=0)},
        )
    ).all()
    earlier = (
        await db.execute(
            text(
                "SELECT current_value, severity, computed_at, revision_note FROM signals "
                "WHERE superseded_by IS NOT NULL AND series_id = :s AND period_start = :p "
                "ORDER BY computed_at"
            ),
            {"s": row.series_id, "p": row.period_start},
        )
    ).all()
    data = SignalDetail(
        card=card,
        calculation=row.calculation,
        baseline_definition=row.baseline_definition,
        window_start=row.window_start,
        window_end=row.window_end,
        sample_size=row.sample_size,
        score=row.score,
        robust_score=row.robust_score,
        baseline_value=row.baseline_value,
        previous_value=row.previous_value,
        method=row.method,
        code_version=row.code_version,
        params=dict(row.params),
        computed_at=row.computed_at,
        history=[HistoryPoint(period=h.period_start, value=float(h.value)) for h in history],
        earlier_versions=[dict(e._mapping) for e in earlier],
    )
    # Provenance of THIS signal only: its own dataset's source, never the whole feed's.
    src = (
        await db.execute(
            text(
                "SELECT s.id, s.name, s.publisher, coalesce(l.attribution, s.name) AS attribution, "
                "l.url, l.tier, d.is_demo FROM datasets d "
                "JOIN data_sources s ON s.id = d.source_id "
                "LEFT JOIN licence_records l ON l.id = d.licence_id WHERE d.id = :d"
            ),
            {"d": row.dataset_id},
        )
    ).one()
    source = SourceRef(
        id=src.id,
        name=src.name,
        publisher=src.publisher,
        attribution=src.attribution,
        licence_url=src.url,
        tier=src.tier,
        is_demo=src.is_demo,
    )
    return Envelope(data=data, meta=DataMeta.of([source], row.data_known_at))
