# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""`atlas` command line. Writes to global data run as the atlas_worker role.

atlas seed reference     licences, sources, types, units, commodities, metrics
atlas seed geography     Natural Earth countries and first-level divisions
atlas seed demo          the labelled DEMO facilities (data/demo/facilities.yaml)
atlas seed all           all three, in order
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from atlas_core.config import Settings
from atlas_core.db.engine import Database
from atlas_core.ontology.demo import load_demo, read_demo
from atlas_core.ontology.geography import load_geography
from atlas_core.ontology.reference import load as load_reference
from atlas_core.ontology.seed_reference import seed_reference
from atlas_core.pipelines.framework.contracts import RunMode
from atlas_core.pipelines.service import (
    enqueue_due,
    load_configs,
    make_runner,
    process_next_job,
    sync_all,
)

REPO = Path(__file__).resolve().parents[4]
DEMO_FILE = REPO / "data" / "demo" / "facilities.yaml"


async def _seed(target: str, settings: Settings) -> dict[str, dict[str, int]]:
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    database = Database(settings.worker_database_url)
    steps = ["reference", "geography", "demo"] if target == "all" else [target]
    results: dict[str, dict[str, int]] = {}
    try:
        for step in steps:
            async with database.sessions() as db, db.begin():
                if step == "reference":
                    results[step] = await seed_reference(db, load_reference())
                elif step == "geography":
                    results[step] = await load_geography(db, settings.cache_dir)
                else:
                    results[step] = await load_demo(db, read_demo(DEMO_FILE))
    finally:
        await database.dispose()
    return results


async def _pipeline(args: argparse.Namespace, settings: Settings) -> int:
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    configs = load_configs()
    if args.action == "list":
        for config in configs.values():
            print(f"{config.id:28} {config.frequency:8} {config.schedule:16} {config.name}")
        return 0
    if args.dataset not in configs:
        raise SystemExit(f"Unknown dataset {args.dataset!r}. Try: atlas pipeline list")
    database = Database(settings.worker_database_url)
    try:
        runner = make_runner(settings, database)
        mode = {
            "backfill": RunMode.BACKFILL,
            "reprocess": RunMode.REPROCESS,
        }.get(args.action, RunMode.INCREMENTAL)
        report = await runner.run(
            configs[args.dataset],
            mode=mode,
            start=args.start,
            end=args.end,
            dry_run=args.dry_run,
            requested_by="cli",
        )
    finally:
        await database.dispose()
    print(report.model_dump_json(indent=2))
    return 0 if report.status != "failed" else 1


async def _worker(settings: Settings, poll_seconds: float) -> None:
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    configs = load_configs()
    database = Database(settings.worker_database_url)
    runner = make_runner(settings, database)
    await sync_all(database, configs)
    last_minute: datetime | None = None
    logging.getLogger("atlas.worker").info("worker started with %d datasets", len(configs))
    try:
        while True:
            now = datetime.now(UTC).replace(second=0, microsecond=0)
            if now != last_minute:
                await enqueue_due(database, configs, now)
                last_minute = now
            if await process_next_job(runner, configs) is None:
                await asyncio.sleep(poll_seconds)
    finally:
        await database.dispose()


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per request is noise
    parser = argparse.ArgumentParser(prog="atlas")
    commands = parser.add_subparsers(dest="command", required=True)
    seed = commands.add_parser("seed", help="load reference, geography or demo data")
    seed.add_argument("target", choices=["reference", "geography", "demo", "all"])
    pipeline = commands.add_parser("pipeline", help="run or inspect dataset pipelines")
    pipeline.add_argument("action", choices=["list", "run", "backfill", "reprocess"])
    pipeline.add_argument("dataset", nargs="?")
    pipeline.add_argument("--from", dest="start", type=date.fromisoformat)
    pipeline.add_argument("--to", dest="end", type=date.fromisoformat)
    pipeline.add_argument("--dry-run", action="store_true")
    worker = commands.add_parser("worker", help="process queued and scheduled pipeline runs")
    worker.add_argument("--poll-seconds", type=float, default=5.0)
    args = parser.parse_args(argv)

    settings = Settings()  # values come from the environment / .env
    if args.command == "pipeline":
        if args.action != "list" and not args.dataset:
            parser.error("give a dataset id")
        if args.action == "backfill" and args.start is None:
            parser.error("a backfill needs --from")
        return asyncio.run(_pipeline(args, settings))
    if args.command == "worker":
        asyncio.run(_worker(settings, args.poll_seconds))
        return 0
    results = asyncio.run(_seed(args.target, settings))
    json.dump(results, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
