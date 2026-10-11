# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""`atlas` command line. Writes to global data run as the atlas_worker role.

atlas seed reference     licences, sources, types, units, commodities, metrics
atlas seed geography     Natural Earth countries and first-level divisions
atlas seed facilities    real facilities with Wikidata locations (data/facilities/facilities.yaml)
  atlas seed refineries    refineries from OpenStreetMap (data/facilities/osm_refineries.yaml),
                           then US capacities from EIA (data/facilities/eia_us_refineries.yaml)
                           and India's from PPAC (data/facilities/ppac_refinery_capacity.yaml)
  atlas seed lng           LNG terminals from GEM's gas tracker (.data/gem/GEM-GGIT-LNG-*.xlsx)
atlas seed chokepoints   IMF PortWatch maritime chokepoints (data/routes/chokepoints.yaml)
atlas seed ports         IMF PortWatch oil and gas ports (data/routes/ports.yaml)
atlas seed pipelines     GEM oil, NGL and gas pipelines (.data/gem/*.geojson, owner-downloaded)
atlas seed owners        GEM owners of the loaded pipelines (.data/gem ownership workbook)
atlas seed companies     listed companies on the causation paths (data/companies/*.yaml)
atlas seed causal        the curated causal rule set (data/causal/rules.yaml)
atlas seed demo          the labelled DEMO facilities (data/demo/facilities.yaml)
atlas seed all           all of them, in order
atlas causal verify      check every evidence quote is still at its URL (network)
atlas events sync        PortWatch disruptions and ATLAS's chokepoint traffic-drop checks
  atlas news sync          GDELT news watches: count new days, flag spikes, publish confirmed
  atlas news publish       publish confirmed news spikes as events (the worker does it too)
atlas routes exposure    each importer's crude by the chokepoints it passes (Comtrade + router)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal import service as causal
from atlas_core.causal.evidence_check import report as evidence_report
from atlas_core.causal.evidence_check import verify as verify_evidence
from atlas_core.causal.rules import load_rules
from atlas_core.config import Settings
from atlas_core.correlations import feasibility
from atlas_core.db.engine import Database
from atlas_core.ontology.chokepoints import load_chokepoints, read_chokepoints
from atlas_core.ontology.companies import load_companies, read_companies
from atlas_core.ontology.demo import load_demo, load_demo_events, read_demo, read_events
from atlas_core.ontology.eia_refineries import load_eia_refineries, read_eia_refineries
from atlas_core.ontology.energy_companies import load_energy_companies, read_energy_companies
from atlas_core.ontology.export_bans import load_bans, read_bans
from atlas_core.ontology.facilities import load_facilities, read_facilities
from atlas_core.ontology.gem_fields import gem_entities, load_fields, read_fields
from atlas_core.ontology.gem_lng import load_lng_terminals
from atlas_core.ontology.gem_ownership import load_ownership
from atlas_core.ontology.gem_pipelines import GAS_FUELS, load_pipelines, read_pipelines
from atlas_core.ontology.geography import load_geography
from atlas_core.ontology.osm_refineries import load_osm_refineries, read_osm_refineries
from atlas_core.ontology.ports import load_ports, read_ports
from atlas_core.ontology.ppac_refineries import load_ppac_capacity, read_ppac_capacity
from atlas_core.ontology.reference import load as load_reference
from atlas_core.ontology.seed_reference import seed_reference
from atlas_core.pipelines.adapters._base import USER_AGENT
from atlas_core.pipelines.framework.contracts import RunMode
from atlas_core.pipelines.framework.cron import matches
from atlas_core.pipelines.service import (
    enqueue_due,
    load_configs,
    make_runner,
    process_next_job,
    sync_all,
)
from atlas_core.routes import disruptions, exposure, news_service
from atlas_core.routes.news import read_watches
from atlas_core.signals import service as signals
from atlas_core.watchlists import service as watchlists

REPO = Path(__file__).resolve().parents[4]
DEMO_FILE = REPO / "data" / "demo" / "facilities.yaml"
EVENTS_FILE = REPO / "data" / "demo" / "events.yaml"
NEWS_DAYS = 35  # the 28-day baseline, the 3-day window and a few days' slack
FACILITIES_FILE = REPO / "data" / "facilities" / "facilities.yaml"
CHOKEPOINTS_FILE = REPO / "data" / "routes" / "chokepoints.yaml"
PORTS_FILE = REPO / "data" / "routes" / "ports.yaml"
GEM_DIR = REPO / ".data" / "gem"
COMPANIES_FILE = REPO / "data" / "companies" / "companies.yaml"
OSM_REFINERIES_FILE = REPO / "data" / "facilities" / "osm_refineries.yaml"
EIA_REFINERIES_FILE = REPO / "data" / "facilities" / "eia_us_refineries.yaml"
PPAC_CAPACITY_FILE = REPO / "data" / "facilities" / "ppac_refinery_capacity.yaml"
FUEL_USERS_FILE = (
    REPO / "data" / "companies" / "fuel_users.yaml"
)  # scripts/generate_sec_fuel_users.py
ENERGY_COMPANIES_FILE = REPO / "data" / "companies" / "energy_companies.yaml"
EXPORT_BANS_FILE = REPO / "data" / "events" / "export_bans.yaml"


async def _fields(db: AsyncSession) -> dict[str, int]:
    """Oil and gas fields and their GEM owners; needs the extraction tracker and the ownership
    tracker in .data/gem (owner-downloaded)."""
    books = sorted(GEM_DIR.glob("Global-Oil-and-Gas-Extraction-Tracker-*.xlsx"))
    owners = sorted(GEM_DIR.glob("Global-Energy-Ownership-Tracker-*.xlsx"))
    if not books or not owners:
        raise SystemExit(f"No GEM extraction or ownership workbook in {GEM_DIR}")
    return await load_fields(db, read_fields(books[-1]), gem_entities(owners[-1]))


async def _energy_companies(db: AsyncSession) -> dict[str, int]:
    """Refiners and producers, and their links to the map's refineries (EIA parents)."""
    return await load_energy_companies(
        db,
        read_energy_companies(ENERGY_COMPANIES_FILE, load_rules()),
        read_eia_refineries(EIA_REFINERIES_FILE),
        read_ppac_capacity(PPAC_CAPACITY_FILE),
    )


async def _seed(target: str, settings: Settings) -> dict[str, dict[str, int]]:
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    database = Database(settings.worker_database_url)
    steps = (
        [
            "reference",
            "geography",
            "facilities",
            "refineries",
            "lng",
            "chokepoints",
            "ports",
            "pipelines",
            "owners",
            "fields",
            "companies",
            "causal",
            "export_bans",
            "demo",
        ]
        if target == "all"
        else [target]
    )
    results: dict[str, dict[str, int]] = {}
    try:
        for step in steps:
            async with database.sessions() as db, db.begin():
                if step == "reference":
                    results[step] = await seed_reference(db, load_reference())
                elif step == "geography":
                    results[step] = await load_geography(db, settings.cache_dir)
                elif step == "facilities":
                    results[step] = await load_facilities(db, read_facilities(FACILITIES_FILE))
                    results["ppac_capacity"] = await load_ppac_capacity(
                        db, read_ppac_capacity(PPAC_CAPACITY_FILE)
                    )
                elif step == "chokepoints":
                    results[step] = await load_chokepoints(db, read_chokepoints(CHOKEPOINTS_FILE))
                elif step == "pipelines":
                    found = sorted(GEM_DIR.glob("GEM-GOIT-Oil-NGL-Pipelines-*.geojson"))
                    if not found:
                        raise SystemExit(f"No GEM pipelines GeoJSON in {GEM_DIR}")
                    results[step] = await load_pipelines(db, read_pipelines(found[-1]))
                    gas = sorted(GEM_DIR.glob("GEM-GGIT-Gas-Pipelines-*.geojson"))
                    if not gas:
                        raise SystemExit(f"No GEM gas pipelines GeoJSON in {GEM_DIR}")
                    results["gas_pipelines"] = await load_pipelines(
                        db, read_pipelines(gas[-1], GAS_FUELS), GAS_FUELS
                    )
                elif step == "owners":
                    books = sorted(GEM_DIR.glob("Global-Energy-Ownership-Tracker-*.xlsx"))
                    if not books:
                        raise SystemExit(f"No GEM ownership workbook in {GEM_DIR}")
                    results[step] = await load_ownership(db, books[-1])
                    # GEM's companies and links were rebuilt: fields' owners and the energy
                    # companies' holdings go back on.
                    if sorted(GEM_DIR.glob("Global-Oil-and-Gas-Extraction-Tracker-*.xlsx")):
                        results["fields"] = await _fields(db)
                    results["energy_companies"] = await _energy_companies(db)
                elif step == "fields":
                    results[step] = await _fields(db)
                elif step == "ports":
                    results[step] = await load_ports(db, read_ports(PORTS_FILE))
                elif step == "lng":
                    books = sorted(GEM_DIR.glob("GEM-GGIT-LNG-*.xlsx"))
                    if not books:
                        raise SystemExit(f"No GEM GGIT LNG workbook in {GEM_DIR}")
                    results[step] = await load_lng_terminals(db, books[-1])
                elif step == "refineries":
                    results[step] = await load_osm_refineries(
                        db, read_osm_refineries(OSM_REFINERIES_FILE)
                    )
                    results["eia_refineries"] = await load_eia_refineries(
                        db, read_eia_refineries(EIA_REFINERIES_FILE)
                    )
                    results["ppac_capacity"] = await load_ppac_capacity(
                        db, read_ppac_capacity(PPAC_CAPACITY_FILE)
                    )
                    # Reloading refineries drops their owner links: put them back.
                    results["energy_companies"] = await _energy_companies(db)
                elif step == "companies":
                    results[step] = await load_companies(db, read_companies(COMPANIES_FILE))
                    results["fuel_users"] = await load_companies(
                        db, read_companies(FUEL_USERS_FILE)
                    )
                    results["energy_companies"] = await _energy_companies(db)
                elif step == "causal":
                    results[step] = await causal.seed(db, load_rules())
                elif step == "export_bans":
                    rules = load_rules()
                    results[step] = await load_bans(db, read_bans(EXPORT_BANS_FILE, rules), rules)
                else:
                    results[step] = await load_demo(db, read_demo(DEMO_FILE))
                    results["events"] = await load_demo_events(db, read_events(EVENTS_FILE))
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


async def _feasibility(settings: Settings) -> str:
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    database = Database(settings.worker_database_url)
    try:
        async with database.sessions() as db, db.begin():
            result = await feasibility.run(db)
            runs = (
                await db.execute(
                    text(
                        "SELECT dataset_id, status, counts, started_at FROM pipeline_runs r "
                        "WHERE NOT dry_run AND dataset_id IN (SELECT id FROM datasets WHERE NOT "
                        "is_demo) "
                        "ORDER BY dataset_id, started_at"
                    )
                )
            ).all()
    finally:
        await database.dispose()
    evidence: list[tuple[str, str, str]] = [
        (
            "Second run is a no-op",
            "tests/integration/test_pipelines.py::test_first_load_rerun_and_revision",
            "",
        ),
        (
            "A revised value creates a new vintage; point-in-time reads return the old value",
            "same test",
            "revision 1 current, revision 0 kept",
        ),
        (
            "A config change is applied even if the source bytes are unchanged",
            "test_config_change_is_applied_even_when_source_bytes_are_unchanged",
            "",
        ),
    ]
    for r in runs:
        counts = r.counts or {}
        evidence.append(
            (
                f"`{r.dataset_id}` run {r.started_at:%Y-%m-%d %H:%M}",
                "pipeline_runs (live)",
                f"{r.status}: new {counts.get('new', 0)}, revised {counts.get('revised', 0)}, "
                f"unchanged {counts.get('unchanged', 0)}",
            )
        )
    discovered = sum(r.status == "discovered" for r in result.relationships)
    print(f"{len(result.series)} series, {result.pairs_tested} pairs, {discovered} discovered")
    return feasibility.render(result, idempotency=evidence)


RELATIONSHIPS_SCHEDULE = "30 3 * * *"  # daily, after the overnight loads


async def _relationships(settings: Settings) -> str:
    """Rescan every pair of visible series and store the results ("Moves with")."""
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    database = Database(settings.worker_database_url)
    try:
        async with database.sessions() as db, db.begin():
            result = await feasibility.run(db)
            candidates = await causal.suggest_candidates(db)
    finally:
        await database.dispose()
    discovered = sum(r.status == "discovered" for r in result.relationships)
    return (
        f"{len(result.series)} series, {result.pairs_tested} pairs, {discovered} discovered, "
        f"{candidates} causal candidates for review"
    )


async def _alerts(settings: Settings) -> watchlists.EvaluationReport:
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    database = Database(settings.worker_database_url)
    try:
        async with database.sessions() as db, db.begin():
            return await watchlists.evaluate(db)
    finally:
        await database.dispose()


EVIDENCE_SCHEDULE = "0 4 * * 1"  # weekly: are the cited quotes still at their URLs?
EVENTS_SCHEDULE = "30 7,17 * * *"  # after the daily GFW sync (06:40), and PortWatch on Tuesdays
NEWS_SCHEDULE = "20 1 * * *"  # daily, once GDELT has the whole UTC day before
EXPOSURE_SCHEDULE = "0 9 11 * *"  # monthly, the day after the Comtrade sync


async def _exposure(settings: Settings) -> dict[str, int]:
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    database = Database(settings.worker_database_url)
    try:
        async with database.sessions() as db, db.begin():
            return await exposure.compute(db, read_ports(PORTS_FILE))
    finally:
        await database.dispose()


async def _events(settings: Settings) -> dict[str, int]:
    """PortWatch's disruptions, then ATLAS's traffic-drop checks (PortWatch tankers, GFW ships)."""
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}) as client:
        found = await disruptions.fetch_disruptions(client)
    database = Database(settings.worker_database_url)
    try:
        async with database.sessions() as db, db.begin():
            drops = [
                d
                for check in disruptions.CHECKS
                for d in await disruptions.detect_transit_drops(db, check=check)
            ]
            stored = await disruptions.store(db, found + drops)
    finally:
        await database.dispose()
    return {"portwatch_disruptions": len(found), "transit_drops": len(drops), **stored}


async def _news(
    settings: Settings,
    days: int = NEWS_DAYS,
    start: date | None = None,
    end: date | None = None,
    recount: bool = False,
) -> dict[str, int]:
    """GDELT news watches: count the days not yet counted, then flag spikes (plan E18)."""
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    database = Database(settings.worker_database_url)
    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT}, follow_redirects=True
        ) as client:
            return await news_service.sync(
                database,
                client,
                read_watches(),
                days=days,
                today=datetime.now(UTC).date(),
                start=start,
                end=end,
                recount=recount,
            )
    finally:
        await database.dispose()


async def _publish_news(database: Database) -> int:
    """Confirmed news alerts become events (the API records the decision; the worker writes)."""
    async with database.sessions() as db, db.begin():
        return await news_service.publish_confirmed(db, read_watches())


async def _publish_news_cli(settings: Settings) -> int:
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    database = Database(settings.worker_database_url)
    try:
        return await _publish_news(database)
    finally:
        await database.dispose()


async def _verify_evidence(settings: Settings) -> str:
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    rules = load_rules()
    checks = await verify_evidence(rules)
    database = Database(settings.worker_database_url)
    try:
        async with database.sessions() as db, db.begin():
            await causal.record_checks(db, checks)
    finally:
        await database.dispose()
    return evidence_report(checks)


async def _signals(settings: Settings) -> signals.ComputeReport:
    if not settings.worker_database_url:
        raise SystemExit("ATLAS_WORKER_DATABASE_URL is not set (the atlas_worker connection).")
    database = Database(settings.worker_database_url)
    try:
        async with database.sessions() as db, db.begin():
            return await signals.compute(db)
    finally:
        await database.dispose()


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
                report = await _alerts(settings)  # every minute: new signals become alerts
                if published := await _publish_news(database):
                    logging.getLogger("atlas.worker").info("news events: %d", published)
                if report.notified:
                    logging.getLogger("atlas.worker").info("alerts: %s", report)
                if matches(EVIDENCE_SCHEDULE, now):
                    logging.getLogger("atlas.worker").info(
                        "evidence: %s", await _verify_evidence(settings)
                    )
                if matches(EXPOSURE_SCHEDULE, now):
                    logging.getLogger("atlas.worker").info(
                        "exposure: %s", await _exposure(settings)
                    )
                if matches(NEWS_SCHEDULE, now):
                    logging.getLogger("atlas.worker").info("news: %s", await _news(settings))
                if matches(EVENTS_SCHEDULE, now):
                    logging.getLogger("atlas.worker").info("events: %s", await _events(settings))
                if matches(RELATIONSHIPS_SCHEDULE, now):
                    logging.getLogger("atlas.worker").info(
                        "relationships: %s", await _relationships(settings)
                    )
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
    seed.add_argument(
        "target",
        choices=[
            "reference",
            "geography",
            "facilities",
            "refineries",
            "lng",
            "chokepoints",
            "ports",
            "pipelines",
            "owners",
            "fields",
            "companies",
            "causal",
            "export_bans",
            "demo",
            "all",
        ],
    )
    pipeline = commands.add_parser("pipeline", help="run or inspect dataset pipelines")
    pipeline.add_argument("action", choices=["list", "run", "backfill", "reprocess"])
    pipeline.add_argument("dataset", nargs="?")
    pipeline.add_argument("--from", dest="start", type=date.fromisoformat)
    pipeline.add_argument("--to", dest="end", type=date.fromisoformat)
    pipeline.add_argument("--dry-run", action="store_true")
    sig = commands.add_parser("signals", help="recompute signals and clusters")
    sig.add_argument("action", choices=["compute"])
    analyze = commands.add_parser("analyze", help="statistical analyses")
    analyze.add_argument("analysis", choices=["feasibility", "relationships"])
    analyze.add_argument(
        "--out", type=Path, default=REPO / "docs" / "validation" / "feasibility.md"
    )
    alerts_cmd = commands.add_parser("alerts", help="evaluate watchlist alert rules")
    alerts_cmd.add_argument("action", choices=["evaluate"])
    causal_cmd = commands.add_parser("causal", help="the curated causal graph")
    causal_cmd.add_argument("action", choices=["verify"])
    events_cmd = commands.add_parser("events", help="disruption events at ports and chokepoints")
    events_cmd.add_argument("action", choices=["sync"])
    news_cmd = commands.add_parser("news", help="GDELT news watches")
    news_cmd.add_argument("action", choices=["sync", "publish"])
    news_cmd.add_argument("--days", type=int, default=NEWS_DAYS, help="days back to count")
    news_cmd.add_argument("--start", type=date.fromisoformat, help="first day (YYYY-MM-DD)")
    news_cmd.add_argument("--end", type=date.fromisoformat, help="last day (YYYY-MM-DD)")
    news_cmd.add_argument(
        "--recount", action="store_true", help="count the days again after a watch changes"
    )
    routes_cmd = commands.add_parser("routes", help="maritime route analyses")
    routes_cmd.add_argument("action", choices=["exposure"])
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
    if args.command == "signals":
        print(asyncio.run(_signals(settings)).model_dump_json(indent=2))
        return 0
    if args.command == "analyze" and args.analysis == "relationships":
        print(asyncio.run(_relationships(settings)))
        return 0
    if args.command == "analyze":
        report = asyncio.run(_feasibility(settings))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report, encoding="utf-8")
        print(f"report written to {args.out}")
        return 0
    if args.command == "alerts":
        print(asyncio.run(_alerts(settings)).model_dump_json())
        return 0
    if args.command == "causal":
        print(asyncio.run(_verify_evidence(settings)))
        return 0
    if args.command == "routes":
        print(json.dumps(asyncio.run(_exposure(settings))))
        return 0
    if args.command == "events":
        print(json.dumps(asyncio.run(_events(settings))))
        return 0
    if args.command == "news" and args.action == "publish":
        print(json.dumps({"published": asyncio.run(_publish_news_cli(settings))}))
        return 0
    if args.command == "news":
        print(
            json.dumps(asyncio.run(_news(settings, args.days, args.start, args.end, args.recount)))
        )
        return 0
    if args.command == "worker":
        asyncio.run(_worker(settings, args.poll_seconds))
        return 0
    results = asyncio.run(_seed(args.target, settings))
    json.dump(results, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
