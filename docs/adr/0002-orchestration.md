# ADR-0002: Orchestration — Procrastinate on Postgres, our own run tables as truth

- Status: Accepted, 2026-10-02

## Context
Part 5 needs scheduled runs, "refresh now", backfill, one concurrent run per dataset,
retries, and an admin view of runs by stage. Options: Celery + Redis, Dagster,
Prefect, a Postgres-backed queue.

## Decision
- **Procrastinate** (Postgres-backed task queue, asyncio-native, periodic tasks) in
  a separate `worker` process. No Redis, no extra service.
- **`pipeline_runs` / `pipeline_run_steps` are the single source of truth** for run
  state. Procrastinate's own tables are an implementation detail of delivery.
- **One concurrent run per dataset** via `pg_try_advisory_xact_lock(hashtext(dataset_id))`
  inside the runner, independent of the queue (so a CLI run and a queued run can't
  collide either).
- The runner (`atlas_core.pipelines.framework.runner`) is a plain async function
  `run(dataset_id, window, mode)`; the queue task, the CLI and tests all call it.
  Swapping to Dagster/Prefect later means wrapping that function, not rewriting it.

## Consequences
- One fewer moving part (no broker); jobs are transactional with our data.
- Throughput ceiling is far above our needs (tens of datasets, not millions of jobs).
- If Procrastinate ever blocks us, the seam is one module.
