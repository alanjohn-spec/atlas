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
from pathlib import Path

from atlas_core.config import Settings
from atlas_core.db.engine import Database
from atlas_core.ontology.demo import load_demo, read_demo
from atlas_core.ontology.geography import load_geography
from atlas_core.ontology.reference import load as load_reference
from atlas_core.ontology.seed_reference import seed_reference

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


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(prog="atlas")
    commands = parser.add_subparsers(dest="command", required=True)
    seed = commands.add_parser("seed", help="load reference, geography or demo data")
    seed.add_argument("target", choices=["reference", "geography", "demo", "all"])
    args = parser.parse_args(argv)

    settings = Settings()  # values come from the environment / .env
    results = asyncio.run(_seed(args.target, settings))
    json.dump(results, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
