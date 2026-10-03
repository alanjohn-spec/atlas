# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Read side of the pipeline platform: Data health (customers), series and observations
with point-in-time reads and lineage, and the operator views of runs and quarantine.

Customer reads go through `datasets_visible`, so a dataset without a complete licence
record cannot reach them (Part 5). Operator reads see everything, labelled.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.errors import NotFoundError
from atlas_core.pipelines.framework.cron import next_after
from atlas_core.pipelines.framework.dataset_config import Freshness
from atlas_core.pipelines.framework.freshness import Status, status
from atlas_core.provenance import DataMeta, Envelope, SourceRef


class _Out(BaseModel):
    model_config = ConfigDict(frozen=True)


class LicenceSummary(_Out):
    id: str
    name: str
    url: str | None
    tier: str | None
    attribution: str | None
    complete: bool


class DatasetHealth(_Out):
    id: str
    name: str
    source: str
    publisher: str
    cadence: str
    is_demo: bool
    status: Status
    last_updated: datetime | None
    coverage_start: date | None
    coverage_end: date | None
    series_count: int
    observation_count: int
    licence: LicenceSummary
    methodology: list[str]


class SeriesSummary(_Out):
    id: UUID
    name: str
    dataset_id: str
    metric_id: str
    metric_name: str
    entity_id: UUID
    entity_name: str
    unit: str
    frequency: str
    price_type: str | None
    venue_or_benchmark: str | None
    latest_period: date | None
    latest_value: float | None
    is_demo: bool


class Point(_Out):
    period_start: date
    period_end: date
    value: float | None
    revision: int
    approximate: bool
    quality_status: str


class SeriesData(_Out):
    series: SeriesSummary
    as_of: datetime | None
    points: list[Point]


class Lineage(_Out):
    series_id: UUID
    period_start: date
    revision: int
    value: float | None
    unit: str
    original_value: float | None
    original_unit: str
    approximate: bool
    known_at: datetime
    run_id: UUID
    run_started_at: datetime
    run_code_version: str
    artifact_sha256: str
    artifact_source_url: str
    artifact_retrieved_at: datetime
    raw_locator: str
    revisions: list[Point]


_HEALTH_SQL = """
    WITH obs AS (
      -- One pass over observations for every dataset (was five subqueries per dataset).
      SELECT y.dataset_id,
             max(o.known_at) AS last_success,
             min(o.period_start) FILTER (WHERE o.is_current) AS cov_start,
             max(o.period_start) FILTER (WHERE o.is_current) AS cov_end,
             count(*) FILTER (WHERE o.is_current) AS n_obs
        FROM observations o JOIN series y ON y.id = o.series_id
       GROUP BY y.dataset_id
    )
    SELECT d.id, d.name, d.cadence, d.is_demo, d.freshness, s.name AS source, s.publisher,
           l.id AS lic_id, l.name AS lic_name, l.url AS lic_url, l.tier AS lic_tier,
           l.attribution AS lic_attr,
           (l.id IN (SELECT id FROM licence_publishable)) AS lic_complete,
           -- "Last updated" = when we last learned a new or revised value (not when we last
           -- looked): a source that stops publishing must turn Late even if runs succeed.
           obs.last_success,
           (SELECT r.status = 'failed' FROM pipeline_runs r WHERE r.dataset_id = d.id
             AND NOT r.dry_run ORDER BY r.started_at DESC LIMIT 1) AS last_failed,
           obs.cov_start, obs.cov_end,
           (SELECT count(*) FROM series x WHERE x.dataset_id = d.id) AS n_series,
           coalesce(obs.n_obs, 0) AS n_obs,
           (SELECT array_agg(DISTINCT m.methodology) FROM series x JOIN metrics m ON m.id =
             x.metric_id
             WHERE x.dataset_id = d.id) AS methodology,
           d.schedule
      FROM {table} d JOIN data_sources s ON s.id = d.source_id
      JOIN licence_records l ON l.id = d.licence_id
      LEFT JOIN obs ON obs.dataset_id = d.id
     ORDER BY d.is_demo, d.name
"""


def _health(row: Any, now: datetime) -> DatasetHealth:
    return DatasetHealth(
        id=row.id,
        name=row.name,
        source=row.source,
        publisher=row.publisher,
        cadence=row.cadence,
        is_demo=row.is_demo,
        status=status(
            last_success=row.last_success,
            last_run_failed=bool(row.last_failed),
            now=now,
            freshness=Freshness.model_validate(row.freshness),
        ),
        last_updated=row.last_success,
        coverage_start=row.cov_start,
        coverage_end=row.cov_end,
        series_count=row.n_series,
        observation_count=row.n_obs,
        licence=LicenceSummary(
            id=row.lic_id,
            name=row.lic_name,
            url=row.lic_url,
            tier=row.lic_tier,
            attribution=row.lic_attr,
            complete=bool(row.lic_complete),
        ),
        methodology=sorted(row.methodology or []),
    )


async def data_health(db: AsyncSession) -> list[DatasetHealth]:
    """Customer view: only datasets that may be shown."""
    now = datetime.now(UTC)
    rows = (await db.execute(text(_HEALTH_SQL.format(table="datasets_visible")))).all()
    return [_health(r, now) for r in rows]


class PipelineAdminRow(_Out):
    health: DatasetHealth
    schedule: str
    next_run: datetime | None
    last_run_id: UUID | None
    last_run_status: str | None
    last_run_started: datetime | None
    last_run_counts: dict[str, int]
    pending_job: bool
    visible_to_customers: bool


async def admin_pipelines(db: AsyncSession) -> list[PipelineAdminRow]:
    now = datetime.now(UTC)
    rows = (await db.execute(text(_HEALTH_SQL.format(table="datasets")))).all()
    visible = set((await db.scalars(text("SELECT id FROM datasets_visible"))).all())
    out: list[PipelineAdminRow] = []
    for r in rows:
        last = (
            await db.execute(
                text(
                    "SELECT id, status, started_at, counts FROM pipeline_runs WHERE dataset_id = "
                    ":d "
                    "ORDER BY started_at DESC LIMIT 1"
                ),
                {"d": r.id},
            )
        ).one_or_none()
        pending = await db.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM pipeline_jobs WHERE dataset_id = :d AND "
                "finished_at IS NULL)"
            ),
            {"d": r.id},
        )
        out.append(
            PipelineAdminRow(
                health=_health(r, now),
                schedule=r.schedule,
                next_run=next_after(r.schedule, now),
                last_run_id=last.id if last else None,
                last_run_status=last.status if last else None,
                last_run_started=last.started_at if last else None,
                last_run_counts=dict(last.counts) if last else {},
                pending_job=bool(pending),
                visible_to_customers=r.id in visible,
            )
        )
    return out


_SERIES_SQL = """
    SELECT x.id, x.name, x.dataset_id, x.metric_id, m.name AS metric_name, x.entity_id,
           e.name AS entity_name, x.unit_id, x.frequency, x.price_type, x.venue_or_benchmark,
           d.is_demo, s.id AS source_id, s.name AS source_name, s.publisher AS source_publisher,
           coalesce(l.attribution, s.name) AS source_attribution, l.url AS source_licence_url,
           l.tier AS source_tier, d.is_demo AS source_is_demo,
           lt.period_start AS latest_period, lt.value AS latest_value, lt.known_at
      FROM series x
      JOIN datasets_visible d ON d.id = x.dataset_id
      JOIN data_sources s ON s.id = d.source_id
      LEFT JOIN licence_records l ON l.id = d.licence_id
      JOIN metrics m ON m.id = x.metric_id
      JOIN entities e ON e.id = x.entity_id
      LEFT JOIN LATERAL (
        SELECT period_start, value, known_at FROM observations_current o
         WHERE o.series_id = x.id ORDER BY period_start DESC LIMIT 1) lt ON true
"""


def _series(row: Any) -> SeriesSummary:
    return SeriesSummary(
        id=row.id,
        name=row.name,
        dataset_id=row.dataset_id,
        metric_id=row.metric_id,
        metric_name=row.metric_name,
        entity_id=row.entity_id,
        entity_name=row.entity_name,
        unit=row.unit_id,
        frequency=row.frequency,
        price_type=row.price_type,
        venue_or_benchmark=row.venue_or_benchmark,
        latest_period=row.latest_period,
        latest_value=row.latest_value,
        is_demo=row.is_demo,
    )


def _source(row: Any) -> SourceRef:
    return SourceRef(
        id=row.source_id,
        name=row.source_name,
        publisher=row.source_publisher,
        attribution=row.source_attribution,
        licence_url=row.source_licence_url,
        tier=row.source_tier,
        is_demo=row.source_is_demo,
    )


async def list_series(
    db: AsyncSession, *, entity_id: UUID | None, metric_id: str | None
) -> Envelope[list[SeriesSummary]]:
    rows = (
        await db.execute(
            text(
                _SERIES_SQL + " WHERE (CAST(:e AS uuid) IS NULL OR x.entity_id = :e)"
                " AND (CAST(:m AS text) IS NULL OR x.metric_id = :m) ORDER BY m.importance DESC, "
                "x.name"
            ),
            {"e": entity_id, "m": metric_id},
        )
    ).all()
    as_of = max((r.known_at for r in rows if r.known_at), default=None)
    return Envelope(
        data=[_series(r) for r in rows], meta=DataMeta.of([_source(r) for r in rows], as_of)
    )


async def series_summary(db: AsyncSession, series_id: UUID) -> Envelope[SeriesSummary]:
    row = (
        await db.execute(text(_SERIES_SQL + " WHERE x.id = :id"), {"id": series_id})
    ).one_or_none()
    if row is None:
        raise NotFoundError("We could not find that series.")
    return Envelope(data=_series(row), meta=DataMeta.of([_source(row)], row.known_at))


async def series_data(
    db: AsyncSession,
    series_id: UUID,
    *,
    start: date | None,
    end: date | None,
    as_of: datetime | None,
) -> Envelope[SeriesData]:
    row = (
        await db.execute(text(_SERIES_SQL + " WHERE x.id = :id"), {"id": series_id})
    ).one_or_none()
    if row is None:
        raw_hidden = await db.scalar(text("SELECT 1 FROM series WHERE id = :id"), {"id": series_id})
        raise NotFoundError(
            "This series is not available on your plan or its licence is not yet confirmed."
            if raw_hidden
            else "We could not find that series."
        )
    source = (
        "SELECT * FROM observations_as_of(:id, :as_of)"
        if as_of
        else "SELECT * FROM observations_current WHERE series_id = :id"
    )
    points = (
        await db.execute(
            text(
                f"SELECT period_start, period_end, value, revision, approximate, quality_status "  # noqa: S608 - one of two fixed sources
                f"FROM ({source}) o WHERE (CAST(:a AS date) IS NULL OR period_start >= :a) "
                "AND (CAST(:b AS date) IS NULL OR period_start <= :b) ORDER BY period_start"
            ),
            {"id": series_id, "as_of": as_of, "a": start, "b": end},
        )
    ).all()
    data = SeriesData(
        series=_series(row),
        as_of=as_of,
        points=[
            Point(
                period_start=p.period_start,
                period_end=p.period_end,
                value=p.value,
                revision=p.revision,
                approximate=p.approximate,
                quality_status=p.quality_status,
            )
            for p in points
        ],
    )
    return Envelope(data=data, meta=DataMeta.of([_source(row)], as_of or row.known_at))


async def lineage(db: AsyncSession, series_id: UUID, period: date) -> Envelope[Lineage]:
    """Rendered figure -> observation -> raw artifact, run and transformation (Part 1, rule 2)."""
    visible = (
        await db.execute(text(_SERIES_SQL + " WHERE x.id = :id"), {"id": series_id})
    ).one_or_none()
    if visible is None:
        raise NotFoundError("We could not find that series.")
    row = (
        await db.execute(
            text(
                """
                SELECT o.*, r.started_at AS run_started_at, r.code_version,
                       a.sha256, a.source_url, a.retrieved_at
                  FROM observations_current o
                  JOIN pipeline_runs r ON r.id = o.pipeline_run_id
                  JOIN raw_artifacts a ON a.id = o.raw_artifact_id
                 WHERE o.series_id = :s AND o.period_start = :p
                """
            ),
            {"s": series_id, "p": period},
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError("There is no observation for that period.")
    history = (
        await db.execute(
            text(
                "SELECT period_start, period_end, value, revision, approximate, quality_status "
                "FROM observations WHERE series_id = :s AND period_start = :p ORDER BY revision"
            ),
            {"s": series_id, "p": period},
        )
    ).all()
    data = Lineage(
        series_id=series_id,
        period_start=period,
        revision=row.revision,
        value=row.value,
        unit=row.unit,
        original_value=row.original_value,
        original_unit=row.original_unit,
        approximate=row.approximate,
        known_at=row.known_at,
        run_id=row.pipeline_run_id,
        run_started_at=row.run_started_at,
        run_code_version=row.code_version,
        artifact_sha256=row.sha256,
        artifact_source_url=row.source_url,
        artifact_retrieved_at=row.retrieved_at,
        raw_locator=row.raw_locator,
        revisions=[
            Point(
                period_start=h.period_start,
                period_end=h.period_end,
                value=h.value,
                revision=h.revision,
                approximate=h.approximate,
                quality_status=h.quality_status,
            )
            for h in history
        ],
    )
    return Envelope(data=data, meta=DataMeta.of([_source(visible)], row.known_at))


class RunStep(_Out):
    step: str
    status: str
    counts: dict[str, int]
    detail: str
    started_at: datetime
    finished_at: datetime


class QualityOut(_Out):
    name: str
    passed: bool
    severity: str
    detail: str
    failing_keys: list[str]


class RunDetail(_Out):
    id: UUID
    dataset_id: str
    mode: str
    dry_run: bool
    status: str
    window_start: date | None
    window_end: date
    requested_by: str
    code_version: str
    counts: dict[str, int]
    error: str | None
    started_at: datetime
    finished_at: datetime | None
    steps: list[RunStep]
    quality: list[QualityOut]
    artifacts: list[dict[str, Any]]
    quarantined: int


async def run_detail(db: AsyncSession, run_id: UUID) -> RunDetail:
    run = (
        await db.execute(text("SELECT * FROM pipeline_runs WHERE id = :id"), {"id": run_id})
    ).one_or_none()
    if run is None:
        raise NotFoundError("Run not found.")
    steps = (
        await db.execute(
            text("SELECT * FROM pipeline_run_steps WHERE run_id = :id ORDER BY ordinal"),
            {"id": run_id},
        )
    ).all()
    quality = (
        await db.execute(
            text("SELECT * FROM quality_check_results WHERE run_id = :id ORDER BY name"),
            {"id": run_id},
        )
    ).all()
    artifacts = (
        await db.execute(
            text(
                "SELECT a.id, a.label, a.sha256, a.size_bytes, a.source_url, a.retrieved_at "
                "FROM pipeline_run_artifacts p JOIN raw_artifacts a ON a.id = p.artifact_id "
                "WHERE p.run_id = :id ORDER BY a.label"
            ),
            {"id": run_id},
        )
    ).all()
    quarantined = await db.scalar(
        text("SELECT count(*) FROM quarantined_records WHERE run_id = :id"), {"id": run_id}
    )
    return RunDetail(
        id=run.id,
        dataset_id=run.dataset_id,
        mode=run.mode,
        dry_run=run.dry_run,
        status=run.status,
        window_start=run.window_start,
        window_end=run.window_end,
        requested_by=run.requested_by,
        code_version=run.code_version,
        counts=dict(run.counts),
        error=run.error,
        started_at=run.started_at,
        finished_at=run.finished_at,
        steps=[
            RunStep(
                step=s.step,
                status=s.status,
                counts=dict(s.counts),
                detail=s.detail,
                started_at=s.started_at,
                finished_at=s.finished_at,
            )
            for s in steps
        ],
        quality=[
            QualityOut(
                name=q.name,
                passed=q.passed,
                severity=q.severity,
                detail=q.detail,
                failing_keys=list(q.failing_keys),
            )
            for q in quality
        ],
        artifacts=[dict(a._mapping) for a in artifacts],
        quarantined=int(quarantined or 0),
    )


class RunRow(_Out):
    id: UUID
    status: str
    mode: str
    dry_run: bool
    requested_by: str
    started_at: datetime
    finished_at: datetime | None
    counts: dict[str, int]
    error: str | None


async def runs_for(db: AsyncSession, dataset_id: str, limit: int) -> list[RunRow]:
    rows = (
        await db.execute(
            text(
                "SELECT * FROM pipeline_runs WHERE dataset_id = :d ORDER BY started_at DESC "
                "LIMIT :n"
            ),
            {"d": dataset_id, "n": limit},
        )
    ).all()
    return [
        RunRow(
            id=r.id,
            status=r.status,
            mode=r.mode,
            dry_run=r.dry_run,
            requested_by=r.requested_by,
            started_at=r.started_at,
            finished_at=r.finished_at,
            counts=dict(r.counts),
            error=r.error,
        )
        for r in rows
    ]


class QuarantineRow(_Out):
    id: int
    dataset_id: str
    run_id: UUID
    reason: str
    raw_locator: str | None
    record: dict[str, Any]
    created_at: datetime


async def quarantine(db: AsyncSession, dataset_id: str | None, limit: int) -> list[QuarantineRow]:
    rows = (
        await db.execute(
            text(
                "SELECT * FROM quarantined_records WHERE (CAST(:d AS text) IS NULL OR dataset_id "
                "= :d) "
                "AND resolved_at IS NULL ORDER BY created_at DESC LIMIT :n"
            ),
            {"d": dataset_id, "n": limit},
        )
    ).all()
    return [
        QuarantineRow(
            id=r.id,
            dataset_id=r.dataset_id,
            run_id=r.run_id,
            reason=r.reason,
            raw_locator=r.raw_locator,
            record=dict(r.record),
            created_at=r.created_at,
        )
        for r in rows
    ]


class LicenceRow(_Out):
    id: str
    name: str
    url: str | None
    tier: str | None
    commercial_use: bool | None
    display: bool | None
    derived_use: bool | None
    redistribution: bool | None
    attribution: str | None
    reviewed_on: date | None
    reviewer: str | None
    notes: str
    complete: bool
    missing: list[str]
    datasets: list[str]


LICENCE_FIELDS = (
    "url",
    "tier",
    "commercial_use",
    "display",
    "derived_use",
    "redistribution",
    "attribution",
    "reviewed_on",
    "reviewer",
)


async def licences(db: AsyncSession) -> list[LicenceRow]:
    rows = (
        await db.execute(
            text(
                "SELECT l.*, (l.id IN (SELECT id FROM licence_publishable)) AS complete, "
                "coalesce((SELECT array_agg(d.id ORDER BY d.id) FROM datasets d WHERE "
                "d.licence_id = l.id), "
                "'{}') AS used_by FROM licence_records l ORDER BY l.id"
            )
        )
    ).all()
    out: list[LicenceRow] = []
    for r in rows:
        missing = [f for f in LICENCE_FIELDS if getattr(r, f) is None]
        if r.display is False:
            missing.append("display not allowed")
        out.append(
            LicenceRow(
                id=r.id,
                name=r.name,
                url=r.url,
                tier=r.tier,
                commercial_use=r.commercial_use,
                display=r.display,
                derived_use=r.derived_use,
                redistribution=r.redistribution,
                attribution=r.attribution,
                reviewed_on=r.reviewed_on,
                reviewer=r.reviewer,
                notes=r.notes,
                complete=bool(r.complete),
                missing=missing,
                datasets=list(r.used_by),
            )
        )
    return out
