# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The pipeline runner: the only code that knows the stage order (Part 5).

    plan -> extract -> validate -> normalize -> resolve -> quality -> publish -> derive -> record

Guarantees:
- One run per dataset at a time (Postgres advisory lock, independent of how it was started).
- Every stage writes a pipeline_run_steps row, so a failure says exactly where it stopped.
- Raw bytes are stored before anything is parsed; identical bytes mean "no change".
- Any failing quality check publishes nothing. Rows that cannot be used go to quarantine
  with a reason; they never silently disappear.
- Publish is one transaction. A changed value becomes a new revision; nothing is overwritten.
"""

from __future__ import annotations

import json
import logging
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from atlas_core.db.engine import Database
from atlas_core.ontology.reference import MetricSpec, Reference
from atlas_core.ontology.units import UnitRegistry
from atlas_core.pipelines.framework import quality as qc
from atlas_core.pipelines.framework.contracts import (
    Adapter,
    CanonicalRow,
    RawPayload,
    RawRecord,
    RunMode,
    Window,
)
from atlas_core.pipelines.framework.dataset_config import DatasetConfig, SeriesMapping
from atlas_core.pipelines.framework.diff import Change, Classified, Staged, classify, counts
from atlas_core.pipelines.framework.raw_store import RawStore
from atlas_core.pipelines.framework.registry import config_sha, sync_dataset
from atlas_core.version import code_version

log = logging.getLogger("atlas.pipeline")

# How far back an incremental run re-reads, to pick up revisions (Part 5, "Plan").
LOOKBACK = {
    "daily": timedelta(days=14),
    "weekly": timedelta(weeks=8),
    "monthly": timedelta(days=186),
    "quarterly": timedelta(days=400),
    "annual": timedelta(days=800),
}


class RunStatus(StrEnum):
    SUCCEEDED = "succeeded"
    NO_CHANGE = "no_change"
    FAILED = "failed"
    DRY_RUN = "dry_run"


class AlreadyRunningError(RuntimeError):
    pass


class Sample(BaseModel):
    model_config = ConfigDict(frozen=True)

    series: str
    period_start: date
    value: float | None
    previous_value: float | None
    change: Change


class RunReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: UUID
    dataset_id: str
    status: RunStatus
    window_start: date | None
    window_end: date
    counts: dict[str, int]
    quality: list[qc.CheckResult]
    samples: list[Sample]
    error: str | None = None


@dataclass
class _Normalized:
    mapping: SeriesMapping
    row: CanonicalRow
    value: float | None
    unit: str
    approximate: bool
    artifact_id: UUID | None
    locator: str


@dataclass
class _Quarantine:
    reason: str
    record: dict[str, Any]
    artifact_id: UUID | None
    locator: str | None


@dataclass
class _Context:
    run_id: UUID
    config: DatasetConfig
    window: Window
    dry_run: bool
    counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    quarantine: list[_Quarantine] = field(default_factory=list)


class StepFailedError(Exception):
    def __init__(self, step: str, message: str) -> None:
        super().__init__(f"{step}: {message}")
        self.step = step
        self.message = message


@dataclass
class Runner:
    r"""Construct once per process with its collaborators; call \`run\` per dataset."""

    database: Database  # the atlas_worker connection
    store: RawStore
    reference: Reference
    units: UnitRegistry
    adapter_factory: Callable[[DatasetConfig], Adapter]
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    # Derive stage (Part 5, stage 8): called with the series that gained or revised values.
    derivers: tuple[Callable[[Database, list[UUID]], Awaitable[dict[str, int]]], ...] = ()

    async def run(
        self,
        config: DatasetConfig,
        *,
        mode: RunMode = RunMode.INCREMENTAL,
        start: date | None = None,
        end: date | None = None,
        dry_run: bool = False,
        requested_by: str = "cli",
    ) -> RunReport:
        async with self.database.engine.connect() as lock_conn:
            if not await self._lock(lock_conn, config.id):
                raise AlreadyRunningError(f"{config.id} is already running")
            try:
                return await self._run_locked(config, mode, start, end, dry_run, requested_by)
            finally:
                await lock_conn.execute(
                    text("SELECT pg_advisory_unlock(hashtext(:id))"), {"id": config.id}
                )
                await lock_conn.commit()

    @staticmethod
    async def _lock(conn: AsyncConnection, dataset_id: str) -> bool:
        locked = await conn.scalar(
            text("SELECT pg_try_advisory_lock(hashtext(:id))"), {"id": dataset_id}
        )
        await conn.commit()
        return bool(locked)

    async def _run_locked(
        self,
        config: DatasetConfig,
        mode: RunMode,
        start: date | None,
        end: date | None,
        dry_run: bool,
        requested_by: str,
    ) -> RunReport:
        async with self.database.sessions() as db, db.begin():
            await sync_dataset(db, config)
            window = await self._plan(db, config, mode, start, end)
            run_id: UUID = (
                await db.execute(
                    text(
                        """
                        INSERT INTO pipeline_runs (dataset_id, mode, dry_run, window_start,
                          window_end, status, requested_by, code_version, config_sha256)
                        VALUES (:d, :mode, :dry, :ws, :we, 'running', :by, :code, :cfg)
                        RETURNING id
                        """
                    ),
                    {
                        "d": config.id,
                        "mode": mode.value,
                        "dry": dry_run,
                        "ws": window.start,
                        "we": window.end,
                        "by": requested_by,
                        "code": code_version(),
                        "cfg": config_sha(config),
                    },
                )
            ).scalar_one()
        ctx = _Context(run_id=run_id, config=config, window=window, dry_run=dry_run)
        await self._step(ctx, "plan", 1, time.monotonic(), detail=_window_text(window))
        log.info("run started", extra={"run_id": str(run_id), "dataset_id": config.id})

        quality: list[qc.CheckResult] = []
        samples: list[Sample] = []
        try:
            adapter = self.adapter_factory(config)
            if mode is RunMode.REPROCESS:
                artifacts, unchanged = await self._from_raw(ctx), False
            else:
                artifacts, unchanged = await self._extract(ctx, adapter)
            if unchanged and mode is RunMode.INCREMENTAL and not dry_run:
                await self._skip_rest(ctx, "the source returned exactly the same bytes as before")
                return await self._finish(ctx, RunStatus.NO_CHANGE, quality, samples)
            records = await self._validate(ctx, adapter, artifacts)
            normalized = await self._normalize(ctx, adapter, records)
            series_ids = await self._resolve(ctx, normalized)
            quality, warn_keys = await self._quality(ctx, normalized, series_ids)
            classified = await self._diff(ctx, normalized, series_ids)
            samples = _samples(classified, normalized, series_ids)
            if dry_run:
                await self._skip_rest(ctx, "dry run: nothing written", start_ordinal=7)
                return await self._finish(ctx, RunStatus.DRY_RUN, quality, samples)
            await self._publish(ctx, normalized, series_ids, classified, warn_keys)
            await self._derive(ctx, normalized, series_ids, classified)
            return await self._finish(ctx, RunStatus.SUCCEEDED, quality, samples)
        except StepFailedError as exc:
            log.warning("run failed", extra={"run_id": str(run_id), "step": exc.step})
            return await self._finish(ctx, RunStatus.FAILED, quality, samples, error=str(exc))
        except Exception as exc:  # recorded, then re-raised for the caller's logs
            await self._finish(
                ctx, RunStatus.FAILED, quality, samples, error=f"unexpected: {exc!r}"
            )
            raise

    # ---------------------------------------------------------------------------- stages

    async def _plan(
        self,
        db: AsyncSession,
        config: DatasetConfig,
        mode: RunMode,
        start: date | None,
        end: date | None,
    ) -> Window:
        today = self.now().date()
        if mode is RunMode.BACKFILL:
            if start is None:
                raise ValueError("a backfill needs a start date")
            return Window(start=start, end=end or today, mode=mode)
        watermark: date | None = await db.scalar(
            text(
                "SELECT max(o.period_start) FROM observations_current o "
                "JOIN series s ON s.id = o.series_id WHERE s.dataset_id = :d"
            ),
            {"d": config.id},
        )
        begin = start or (watermark - LOOKBACK[config.frequency] if watermark else None)
        return Window(start=begin, end=end or today, mode=mode)

    async def _extract(
        self, ctx: _Context, adapter: Adapter
    ) -> tuple[list[tuple[UUID | None, RawPayload]], bool]:
        """Store every payload; return [(artifact_id, payload)] and whether all were already
        known."""
        began = time.monotonic()
        stored: list[tuple[UUID | None, RawPayload]] = []
        all_known = True
        try:
            async for payload in adapter.extract(ctx.window):
                if ctx.dry_run:
                    stored.append((None, payload))
                    all_known = False
                    continue
                sha, key = self.store.put(ctx.config.id, payload.content)
                async with self.database.sessions() as db, db.begin():
                    existing = await db.scalar(
                        text("SELECT id FROM raw_artifacts WHERE dataset_id = :d AND sha256 = :s"),
                        {"d": ctx.config.id, "s": sha},
                    )
                    # "No change" means these exact bytes were already *published* by a
                    # successful run that used this same config: a failed run's bytes are
                    # retried, and a config change (new series, mapping fix) is applied.
                    published = existing is not None and await db.scalar(
                        text(
                            "SELECT EXISTS (SELECT 1 FROM pipeline_run_artifacts a "
                            "JOIN pipeline_runs r ON r.id = a.run_id WHERE a.artifact_id = :a "
                            "AND r.status = 'succeeded' AND r.config_sha256 = :cfg)"
                        ),
                        {"a": existing, "cfg": config_sha(ctx.config)},
                    )
                    if not published:
                        all_known = False
                    if existing is None:
                        existing = (
                            await db.execute(
                                text(
                                    """
                                    INSERT INTO raw_artifacts (dataset_id, sha256, size_bytes,
                                      content_type, source_url, label, storage_key, retrieved_at,
                                      first_run_id)
                                    VALUES (:d, :s, :n, :ct, :url, :label, :key, :at, :run)
                                    RETURNING id
                                    """
                                ),
                                {
                                    "d": ctx.config.id,
                                    "s": sha,
                                    "n": len(payload.content),
                                    "ct": payload.content_type,
                                    "url": payload.source_url,
                                    "label": payload.label,
                                    "key": key,
                                    "at": payload.retrieved_at,
                                    "run": ctx.run_id,
                                },
                            )
                        ).scalar_one()
                    await db.execute(
                        text(
                            "INSERT INTO pipeline_run_artifacts (run_id, artifact_id) "
                            "VALUES (:r, :a) ON CONFLICT DO NOTHING"
                        ),
                        {"r": ctx.run_id, "a": existing},
                    )
                stored.append((existing, payload))
        except Exception as exc:
            await self._step(ctx, "extract", 2, began, status="failed", detail=repr(exc))
            raise StepFailedError("extract", f"could not fetch from the source: {exc}") from exc
        ctx.counts["artifacts"] = len(stored)
        await self._step(
            ctx,
            "extract",
            2,
            began,
            counts={"artifacts": len(stored)},
            detail="no new bytes" if all_known else "new or changed bytes received",
        )
        if not stored:
            await self._step(
                ctx,
                "validate",
                3,
                time.monotonic(),
                status="failed",
                detail="the source returned nothing",
            )
            raise StepFailedError("extract", "the source returned nothing")
        return stored, all_known and bool(stored)

    async def _from_raw(self, ctx: _Context) -> list[tuple[UUID | None, RawPayload]]:
        """Reprocess (Part 5): re-read the artifacts of the last successful fetch from the raw
        store, without calling the source, e.g. after a mapping or unit fix."""
        began = time.monotonic()
        async with self.database.sessions() as db:
            rows = (
                await db.execute(
                    text(
                        """
                        SELECT a.id, a.storage_key, a.content_type, a.source_url, a.label,
                               a.retrieved_at
                          FROM pipeline_run_artifacts p JOIN raw_artifacts a ON a.id = p.artifact_id
                         WHERE p.run_id = (SELECT r.id FROM pipeline_runs r
                                            WHERE r.dataset_id = :d AND r.status = 'succeeded'
                                              AND r.mode <> 'reprocess'
                                            ORDER BY r.started_at DESC LIMIT 1)
                        """
                    ),
                    {"d": ctx.config.id},
                )
            ).all()
            if not ctx.dry_run:
                for r in rows:
                    await db.execute(
                        text(
                            "INSERT INTO pipeline_run_artifacts (run_id, artifact_id) "
                            "VALUES (:r, :a) ON CONFLICT DO NOTHING"
                        ),
                        {"r": ctx.run_id, "a": r.id},
                    )
                await db.commit()
        if not rows:
            await self._step(
                ctx, "extract", 2, began, status="failed", detail="nothing stored to reprocess yet"
            )
            raise StepFailedError("extract", "there is no successful fetch to reprocess")
        payloads = [
            (
                r.id,
                RawPayload(
                    content=self.store.get(r.storage_key),
                    content_type=r.content_type,
                    source_url=r.source_url,
                    retrieved_at=r.retrieved_at,
                    label=r.label,
                ),
            )
            for r in rows
        ]
        ctx.counts["artifacts"] = len(payloads)
        await self._step(
            ctx,
            "extract",
            2,
            began,
            counts={"artifacts": len(payloads)},
            detail="reprocessing stored artifacts; the source was not called",
        )
        return payloads

    async def _validate(
        self, ctx: _Context, adapter: Adapter, artifacts: list[tuple[UUID | None, RawPayload]]
    ) -> list[tuple[UUID | None, RawRecord]]:
        began = time.monotonic()
        schema = adapter.schema()
        records: list[tuple[UUID | None, RawRecord]] = []
        for artifact_id, payload in artifacts:
            try:
                records.extend((artifact_id, r) for r in adapter.parse(payload))
            except Exception as exc:
                await self._step(ctx, "validate", 3, began, status="failed", detail=repr(exc))
                raise StepFailedError(
                    "validate", f"could not parse {payload.label}: {exc}"
                ) from exc
        required = {f.name for f in schema.fields if f.required}
        check = qc.check_schema([set(r.data) for _, r in records], schema.names, required)
        ctx.counts["read"] = len(records)
        status = "failed" if check.blocks_publish else "succeeded"
        await self._step(
            ctx,
            "validate",
            3,
            began,
            status=status,
            counts={"records": len(records)},
            detail=check.detail,
        )
        if check.blocks_publish:
            raise StepFailedError("validate", check.detail)
        return records

    async def _normalize(
        self, ctx: _Context, adapter: Adapter, records: list[tuple[UUID | None, RawRecord]]
    ) -> list[_Normalized]:
        began = time.monotonic()
        metrics: Mapping[str, MetricSpec] = {m.id: m for m in self.reference.metrics}
        out: list[_Normalized] = []
        for artifact_id, record in records:
            try:
                rows = list(adapter.to_canonical(record))
            except Exception as exc:
                ctx.quarantine.append(
                    _Quarantine(
                        f"unparseable record: {exc}", record.data, artifact_id, record.locator
                    )
                )
                continue
            for row in rows:
                mapping = ctx.config.mapping(row.source_series_key)
                if mapping is None:
                    ctx.quarantine.append(
                        _Quarantine(
                            "series not in the dataset config",
                            record.data,
                            artifact_id,
                            record.locator,
                        )
                    )
                    continue
                if mapping.copyright_restricted:
                    ctx.counts["filtered_copyright"] += 1
                    continue
                metric = metrics[mapping.metric]
                if row.value is None:
                    out.append(
                        _Normalized(
                            mapping, row, None, metric.unit, False, artifact_id, record.locator
                        )
                    )
                    continue
                try:
                    converted = self.units.convert(
                        row.value, row.original_unit, metric.unit, commodity=metric.commodity
                    )
                except Exception as exc:
                    ctx.quarantine.append(
                        _Quarantine(f"unit: {exc}", record.data, artifact_id, record.locator)
                    )
                    continue
                out.append(
                    _Normalized(
                        mapping,
                        row,
                        converted.value,
                        metric.unit,
                        converted.approximate,
                        artifact_id,
                        record.locator,
                    )
                )
        ctx.counts["normalized"] = len(out)
        await self._step(
            ctx,
            "normalize",
            4,
            began,
            counts={"rows": len(out), "quarantined": len(ctx.quarantine)},
        )
        return out

    async def _resolve(self, ctx: _Context, rows: list[_Normalized]) -> dict[str, UUID]:
        r"""Map each series to its entity (external ID first, then natural key) and make sure
        a \`series\` row exists. Unresolvable series are quarantined, not guessed."""
        began = time.monotonic()
        series_ids: dict[str, UUID] = {}
        unresolved: set[str] = set()
        async with self.database.sessions() as db, db.begin():
            for mapping in {r.mapping.source_key: r.mapping for r in rows}.values():
                entity = await _entity_for(db, mapping)
                if entity is None:
                    unresolved.add(mapping.source_key)
                    continue
                metric = next(m for m in self.reference.metrics if m.id == mapping.metric)
                params = {
                    "d": ctx.config.id,
                    "k": mapping.source_key,
                    "name": mapping.name,
                    "metric": mapping.metric,
                    "entity": entity,
                    "freq": ctx.config.frequency,
                    "unit": metric.unit,
                    "orig": mapping.original_unit,
                    "pt": mapping.price.price_type if mapping.price else None,
                    "venue": mapping.price.venue_or_benchmark if mapping.price else None,
                    "cur": mapping.price.currency if mapping.price else None,
                    "cm": mapping.price.contract_month if mapping.price else None,
                    "adj": mapping.price.adjustment if mapping.price else None,
                }
                if ctx.dry_run:
                    existing = await db.scalar(
                        text("SELECT id FROM series WHERE dataset_id = :d AND source_key = :k"),
                        params,
                    )
                    # A dry run must not create series; an unknown one gets a placeholder id that
                    # matches no observations, so all of its rows classify as new.
                    series_ids[mapping.source_key] = existing or UUID(int=0)
                    continue
                series_ids[mapping.source_key] = (
                    await db.execute(
                        text(
                            """
                            INSERT INTO series (dataset_id, source_key, name, metric_id, entity_id,
                              frequency, unit_id, original_unit, price_type, venue_or_benchmark,
                              currency, contract_month, adjustment)
                            VALUES (:d, :k, :name, :metric, :entity, :freq, :unit, :orig, :pt,
                              :venue, :cur, :cm, :adj)
                            ON CONFLICT (dataset_id, source_key) DO UPDATE SET
                              name = EXCLUDED.name, metric_id = EXCLUDED.metric_id,
                              entity_id = EXCLUDED.entity_id, unit_id = EXCLUDED.unit_id,
                              original_unit = EXCLUDED.original_unit,
                              price_type = EXCLUDED.price_type,
                              venue_or_benchmark = EXCLUDED.venue_or_benchmark,
                              currency = EXCLUDED.currency,
                              contract_month = EXCLUDED.contract_month,
                              adjustment = EXCLUDED.adjustment
                            RETURNING id
                            """
                        ),
                        params,
                    )
                ).scalar_one()
        for r in rows:
            if r.mapping.source_key in unresolved:
                ctx.quarantine.append(
                    _Quarantine(
                        "entity could not be resolved",
                        {"series": r.mapping.source_key},
                        r.artifact_id,
                        r.locator,
                    )
                )
        rows[:] = [r for r in rows if r.mapping.source_key in series_ids]
        await self._step(
            ctx,
            "resolve",
            5,
            began,
            counts={"series": len(series_ids), "unresolved_series": len(unresolved)},
            detail=", ".join(sorted(unresolved)) or "every series resolved",
        )
        return series_ids

    async def _quality(
        self, ctx: _Context, rows: list[_Normalized], series_ids: dict[str, UUID]
    ) -> tuple[list[qc.CheckResult], set[str]]:
        began = time.monotonic()
        q = ctx.config.quality
        qrows = [
            qc.Row(series_key=r.mapping.source_key, period_start=r.row.period_start, value=r.value)
            for r in rows
        ]
        history = await self._history(
            series_ids, before=min((r.period_start for r in qrows), default=None)
        )
        async with self.database.sessions() as db:
            previous = await db.scalar(
                # Compare like with like: a full first load (no window start) is not a
                # baseline for an incremental window, and vice versa.
                text(
                    "SELECT (counts->>'read')::int FROM pipeline_runs WHERE dataset_id = :d "
                    "AND status = 'succeeded' AND mode = :m "
                    "AND (window_start IS NULL) = CAST(:full AS boolean) "
                    "ORDER BY started_at DESC LIMIT 1"
                ),
                {"d": ctx.config.id, "m": ctx.window.mode.value, "full": ctx.window.start is None},
            )
        results = [
            qc.check_range(qrows, q),
            qc.check_null_rate(qrows, q),
            qc.check_duplicates(qrows),
            qc.check_units([*qrows]),
            qc.check_spikes(qrows, history, q),
            qc.check_quarantine_rate(ctx.counts["read"], len(ctx.quarantine), q),
            qc.check_row_count(
                ctx.counts["read"], previous if ctx.window.mode is RunMode.INCREMENTAL else None, q
            ),
        ]
        if not ctx.dry_run:
            async with self.database.sessions() as db, db.begin():
                for r in results:
                    await db.execute(
                        text(
                            "INSERT INTO quality_check_results (run_id, name, passed, severity, "
                            "detail, failing_keys) VALUES (:run, :n, :p, :s, :d, CAST(:k AS jsonb))"
                        ),
                        {
                            "run": ctx.run_id,
                            "n": r.name,
                            "p": r.passed,
                            "s": r.severity,
                            "d": r.detail,
                            "k": _json(r.failing_keys),
                        },
                    )
        failed = [r for r in results if r.blocks_publish]
        await self._step(
            ctx,
            "quality",
            6,
            began,
            status="failed" if failed else "succeeded",
            counts={
                "checks": len(results),
                "failed": len(failed),
                "warnings": sum(1 for r in results if not r.passed and r.severity == "warn"),
            },
            detail="; ".join(r.detail for r in failed) or "all blocking checks passed",
        )
        if failed:
            raise StepFailedError("quality", "; ".join(f"{r.name}: {r.detail}" for r in failed))
        warn_keys = {k for r in results if r.severity == "warn" for k in r.failing_keys}
        return results, warn_keys

    async def _history(
        self, series_ids: dict[str, UUID], *, before: date | None
    ) -> dict[str, list[float]]:
        if before is None or not series_ids:
            return {}
        by_id = {v: k for k, v in series_ids.items()}
        async with self.database.sessions() as db:
            rows = (
                await db.execute(
                    text(
                        """
                        SELECT series_id, value FROM (
                          SELECT series_id, value, row_number() OVER (
                                   PARTITION BY series_id ORDER BY period_start DESC) AS n
                            FROM observations_current
                           WHERE series_id = ANY(:ids) AND period_start < :before
                             AND value IS NOT NULL) h
                         WHERE n <= 104
                        """
                    ),
                    {"ids": list(by_id), "before": before},
                )
            ).all()
        history: dict[str, list[float]] = defaultdict(list)
        for sid, value in rows:
            history[by_id[sid]].append(value)
        return history

    async def _diff(
        self, ctx: _Context, rows: list[_Normalized], series_ids: dict[str, UUID]
    ) -> list[Classified]:
        staged = [
            Staged(
                series_id=str(series_ids[r.mapping.source_key]),
                period_start=r.row.period_start,
                value=r.value,
            )
            for r in rows
        ]
        if not staged:
            return []
        async with self.database.sessions() as db:
            current_rows = (
                await db.execute(
                    text(
                        "SELECT series_id, period_start, value, revision FROM observations_current "
                        "WHERE series_id = ANY(:ids) AND period_start BETWEEN :a AND :b"
                    ),
                    {
                        "ids": list(set(series_ids.values())),
                        "a": min(s.period_start for s in staged),
                        "b": max(s.period_start for s in staged),
                    },
                )
            ).all()
        current = {(str(sid), p): (v, rev) for sid, p, v, rev in current_rows}
        classified = classify(staged, current, tolerance=ctx.config.quality.revision_tolerance)
        for change, n in counts(classified).items():
            ctx.counts[change.value] = n
        return classified

    async def _publish(
        self,
        ctx: _Context,
        rows: list[_Normalized],
        series_ids: dict[str, UUID],
        classified: list[Classified],
        warn_keys: set[str],
    ) -> None:
        """One transaction: new rows at revision 0, revised rows at previous + 1, the old
        vintage flipped to not-current. Unchanged rows are not touched."""
        began = time.monotonic()
        known_at = self.now()
        async with self.database.sessions() as db, db.begin():
            for r, c in zip(rows, classified, strict=True):
                if c.change is Change.UNCHANGED:
                    continue
                sid = series_ids[r.mapping.source_key]
                revision = 0
                if c.change is Change.REVISED:
                    revision = (c.previous_revision or 0) + 1
                    await db.execute(
                        text(
                            "UPDATE observations SET is_current = false WHERE series_id = :s "
                            "AND period_start = :p AND is_current"
                        ),
                        {"s": sid, "p": r.row.period_start},
                    )
                key = f"{r.mapping.source_key}@{r.row.period_start.isoformat()}"
                await db.execute(
                    text(
                        """
                        INSERT INTO observations (series_id, period_start, period_end, revision,
                          value, unit, original_value, original_unit, approximate, known_at,
                          is_current, quality_status, pipeline_run_id, raw_artifact_id, raw_locator)
                        VALUES (:s, :p, :pe, :rev, :v, :u, :ov, :ou, :approx, :known, true, :qs,
                          :run, :art, :loc)
                        """
                    ),
                    {
                        "s": sid,
                        "p": r.row.period_start,
                        "pe": r.row.period_end,
                        "rev": revision,
                        "v": r.value,
                        "u": r.unit,
                        "ov": r.row.value,
                        "ou": r.row.original_unit,
                        "approx": r.approximate,
                        "known": known_at,
                        "qs": "warn" if key in warn_keys else "ok",
                        "run": ctx.run_id,
                        "art": r.artifact_id,
                        "loc": r.locator,
                    },
                )
            for q in ctx.quarantine:
                await db.execute(
                    text(
                        "INSERT INTO quarantined_records (run_id, dataset_id, raw_artifact_id, "
                        "raw_locator, reason, record) VALUES (:run, :d, :a, :l, :reason, "
                        "CAST(:rec AS jsonb))"
                    ),
                    {
                        "run": ctx.run_id,
                        "d": ctx.config.id,
                        "a": q.artifact_id,
                        "l": q.locator,
                        "reason": q.reason,
                        "rec": _json(q.record),
                    },
                )
        ctx.counts["quarantined"] = len(ctx.quarantine)
        await self._step(
            ctx,
            "publish",
            7,
            began,
            counts={k: ctx.counts[k] for k in ("new", "revised", "unchanged", "quarantined")},
        )

    async def _derive(
        self,
        ctx: _Context,
        rows: list[_Normalized],
        series_ids: dict[str, UUID],
        classified: list[Classified],
    ) -> None:
        began = time.monotonic()
        affected = sorted(
            {
                series_ids[r.mapping.source_key]
                for r, c in zip(rows, classified, strict=True)
                if c.change is not Change.UNCHANGED
            },
            key=str,
        )
        if not affected or not self.derivers:
            why = "no new or revised values" if not affected else "no derivations registered"
            await self._step(ctx, "derive", 8, began, status="skipped", detail=why)
            return
        counts: dict[str, int] = {"series": len(affected)}
        try:
            for derive in self.derivers:
                counts.update(
                    {
                        k: v
                        for k, v in (await derive(self.database, affected)).items()
                        if isinstance(v, int)
                    }
                )
        except Exception as exc:  # data is published; a failed derivation must not undo it
            await self._step(
                ctx,
                "derive",
                8,
                began,
                status="failed",
                counts=counts,
                detail=f"derivation failed: {exc!r}",
            )
            log.exception("derive failed", extra={"run_id": str(ctx.run_id)})
            return
        await self._step(
            ctx, "derive", 8, began, counts=counts, detail="signals recomputed for affected series"
        )

    # ---------------------------------------------------------------------------- record

    async def _skip_rest(self, ctx: _Context, why: str, *, start_ordinal: int = 3) -> None:
        names = ["validate", "normalize", "resolve", "quality", "publish", "derive"]
        for ordinal, name in enumerate(names, start=3):
            if ordinal >= start_ordinal:
                await self._step(ctx, name, ordinal, time.monotonic(), status="skipped", detail=why)

    async def _finish(
        self,
        ctx: _Context,
        status: RunStatus,
        quality: list[qc.CheckResult],
        samples: list[Sample],
        *,
        error: str | None = None,
    ) -> RunReport:
        final_counts = dict(ctx.counts)
        final_counts["quarantined"] = len(ctx.quarantine)
        async with self.database.sessions() as db, db.begin():
            await db.execute(
                text(
                    "UPDATE pipeline_runs SET status = :s, counts = CAST(:c AS jsonb), error = :e, "
                    "finished_at = now() WHERE id = :id"
                ),
                {"s": status.value, "c": _json(final_counts), "e": error, "id": ctx.run_id},
            )
        await self._step(
            ctx,
            "record",
            9,
            time.monotonic(),
            status="failed" if status is RunStatus.FAILED else "succeeded",
            counts=final_counts,
            detail=error or status.value,
        )
        log.info(
            "run finished",
            extra={"run_id": str(ctx.run_id), "dataset_id": ctx.config.id, "status": status.value},
        )
        return RunReport(
            run_id=ctx.run_id,
            dataset_id=ctx.config.id,
            status=status,
            window_start=ctx.window.start,
            window_end=ctx.window.end,
            counts=final_counts,
            quality=quality,
            samples=samples,
            error=error,
        )

    async def _step(
        self,
        ctx: _Context,
        name: str,
        ordinal: int,
        began: float,
        *,
        status: str = "succeeded",
        counts: Mapping[str, int] | None = None,
        detail: str = "",
    ) -> None:
        elapsed = max(0.0, time.monotonic() - began)
        finished = self.now()
        async with self.database.sessions() as db, db.begin():
            await db.execute(
                text(
                    """
                    INSERT INTO pipeline_run_steps (run_id, step, ordinal, status, counts, detail,
                      started_at, finished_at)
                    VALUES (:r, :s, :o, :st, CAST(:c AS jsonb), :d, :sa, :fa)
                    ON CONFLICT (run_id, step) DO UPDATE SET status = EXCLUDED.status,
                      counts = EXCLUDED.counts, detail = EXCLUDED.detail,
                      finished_at = EXCLUDED.finished_at
                    """
                ),
                {
                    "r": ctx.run_id,
                    "s": name,
                    "o": ordinal,
                    "st": status,
                    "c": _json(dict(counts or {})),
                    "d": detail[:2000],
                    "sa": finished - timedelta(seconds=elapsed),
                    "fa": finished,
                },
            )


async def _entity_for(db: AsyncSession, mapping: SeriesMapping) -> UUID | None:
    sel = mapping.entity
    if sel.scheme is not None:
        found: UUID | None = await db.scalar(
            text("SELECT entity_id FROM entity_external_ids WHERE scheme = :s AND value = :v"),
            {"s": sel.scheme, "v": sel.value},
        )
        return found
    found = await db.scalar(
        text("SELECT id FROM entities WHERE source_id = :s AND natural_key = :k"),
        {"s": sel.source, "k": sel.natural_key},
    )
    return found


def _samples(
    classified: list[Classified], rows: list[_Normalized], series_ids: dict[str, UUID]
) -> list[Sample]:
    del series_ids
    out: list[Sample] = []
    for change in (Change.REVISED, Change.NEW):
        for r, c in zip(rows, classified, strict=True):
            if c.change is change and sum(1 for s in out if s.change is change) < 5:
                out.append(
                    Sample(
                        series=r.mapping.source_key,
                        period_start=r.row.period_start,
                        value=r.value,
                        previous_value=c.previous_value,
                        change=change,
                    )
                )
    return out


def _window_text(window: Window) -> str:
    start = window.start.isoformat() if window.start else "the beginning"
    return f"{window.mode.value}: {start} to {window.end.isoformat()}"


def _json(value: object) -> str:
    return json.dumps(value, default=str)
