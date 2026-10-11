# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Wiring for the pipeline platform: build a Runner from settings, process queued jobs,
and enqueue scheduled runs. Used by the CLI and the worker process."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

from sqlalchemy import text

from atlas_core.config import Settings
from atlas_core.db.engine import Database
from atlas_core.ontology.reference import load as load_reference
from atlas_core.ontology.units import registry
from atlas_core.pipelines.framework import cron
from atlas_core.pipelines.framework.contracts import RunMode
from atlas_core.pipelines.framework.dataset_config import DatasetConfig, all_configs
from atlas_core.pipelines.framework.raw_store import LocalRawStore
from atlas_core.pipelines.framework.registry import build_adapter, sync_dataset
from atlas_core.pipelines.framework.runner import AlreadyRunningError, Runner, RunReport
from atlas_core.signals import service as signals

log = logging.getLogger("atlas.worker")


def secrets_from(settings: Settings) -> dict[str, str]:
    return {
        "eia_api_key": settings.eia_api_key.get_secret_value(),
        "bea_api_key": settings.bea_api_key.get_secret_value(),
        "comtrade_api_key": settings.comtrade_api_key.get_secret_value()
        or settings.comtrade_api_key_secondary.get_secret_value(),
        "gie_api_key": settings.gie_api_key.get_secret_value(),
        "gfw_api_key": settings.gfw_api_key.get_secret_value(),
    }


def make_runner(settings: Settings, database: Database) -> Runner:
    secrets = secrets_from(settings)
    return Runner(
        database=database,
        store=LocalRawStore(settings.raw_dir),
        reference=load_reference(),
        units=registry(),
        adapter_factory=lambda config: build_adapter(config, secrets),
        derivers=(signals.derive,),
    )


async def sync_all(database: Database, configs: dict[str, DatasetConfig]) -> None:
    async with database.sessions() as db, db.begin():
        for config in configs.values():
            await sync_dataset(db, config)


async def process_next_job(runner: Runner, configs: dict[str, DatasetConfig]) -> RunReport | None:
    """Claim the oldest unclaimed job (SKIP LOCKED), run it, record the outcome."""
    async with runner.database.sessions() as db, db.begin():
        job = (
            await db.execute(
                text(
                    """
                    UPDATE pipeline_jobs SET claimed_at = now()
                     WHERE id = (SELECT id FROM pipeline_jobs WHERE claimed_at IS NULL
                                  ORDER BY requested_at FOR UPDATE SKIP LOCKED LIMIT 1)
                    RETURNING id, dataset_id, mode, window_start, window_end, dry_run, requested_by
                    """
                )
            )
        ).one_or_none()
    if job is None:
        return None
    report: RunReport | None = None
    error: str | None = None
    try:
        config = configs[job.dataset_id]
        report = await runner.run(
            config,
            mode=RunMode(job.mode),
            start=job.window_start,
            end=job.window_end,
            dry_run=job.dry_run,
            requested_by=job.requested_by,
        )
    except AlreadyRunningError as exc:
        error = str(exc)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        log.exception("job failed", extra={"job_id": job.id})
    async with runner.database.sessions() as db, db.begin():
        await db.execute(
            text(
                "UPDATE pipeline_jobs SET finished_at = now(), run_id = :r, error = :e "
                "WHERE id = :id"
            ),
            {"r": report.run_id if report else None, "e": error, "id": job.id},
        )
    return report


async def enqueue_due(
    database: Database, configs: dict[str, DatasetConfig], at: datetime
) -> list[str]:
    """Enqueue every enabled dataset whose cron matches this minute (UTC). The partial
    unique index keeps it to one pending job per dataset."""
    minute = at.astimezone(UTC).replace(second=0, microsecond=0)
    due = [c.id for c in configs.values() if cron.matches(c.schedule, minute)]
    queued: list[str] = []
    async with database.sessions() as db, db.begin():
        for dataset_id in due:
            result = await db.execute(
                text(
                    "INSERT INTO pipeline_jobs (dataset_id, requested_by) "
                    "SELECT :d, 'schedule' FROM datasets WHERE id = :d AND enabled "
                    "ON CONFLICT DO NOTHING"
                ),
                {"d": dataset_id},
            )
            if result.rowcount:  # type: ignore[attr-defined]
                queued.append(dataset_id)
    return queued


def load_configs() -> dict[str, DatasetConfig]:
    return all_configs()


def today() -> date:
    return datetime.now(UTC).date()
