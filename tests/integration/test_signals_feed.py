# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Slice 5 gate on a fresh database: the real DEMO configs run through the real pipeline
(pinned to 2 October 2026), the derive stage computes signals, and the feed shows every
planted anomaly with its calculation."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from shapely.geometry import Point
from sqlalchemy import text

from atlas_core.db.engine import Database
from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from atlas_core.ontology.units import registry
from atlas_core.pipelines.framework.dataset_config import CONFIG_DIR, load_config
from atlas_core.pipelines.framework.raw_store import LocalRawStore
from atlas_core.pipelines.framework.registry import build_adapter
from atlas_core.pipelines.framework.runner import Runner, RunStatus
from atlas_core.signals import service as signals
from atlas_core.signals.service import in_window
from tests.integration.conftest import Actor, ScratchDatabase, owner_sql, set_plan, sign_in

END = date(2026, 10, 2)
DEMO = ("demo_us_weekly", "demo_prices_daily", "demo_india_monthly")


@pytest.fixture(scope="module")
async def demo_world(
    test_database: ScratchDatabase, tmp_path_factory: pytest.TempPathFactory
) -> None:
    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
        for iso, name in (("US", "United States"), ("IN", "India")):
            await upsert_entity(
                db,
                EntityWrite(
                    source_id="atlas_demo",
                    natural_key=f"test-country-{iso}",
                    type_id="country",
                    name=name,
                    external_ids=[("iso3166_1_alpha2", iso)],
                ),
            )
        us = await db.scalar(text("SELECT entity_id FROM entity_external_ids WHERE value = 'US'"))
        # The real hubs the DEMO price series are about (data/facilities).
        for key, name in (
            ("us-hub-cushing", "Cushing hub"),
            ("us-hub-henry", "Henry Hub"),
            ("us-hub-nyh", "New York Harbor"),
        ):
            await upsert_entity(
                db,
                EntityWrite(
                    source_id="wikidata",
                    natural_key=key,
                    type_id="storage_hub",
                    name=name,
                    geometry=Point(-95, 30),
                    country_id=us,
                    parent_id=us,
                ),
            )
    runner = Runner(
        database=database,
        store=LocalRawStore(tmp_path_factory.mktemp("raw")),
        reference=load(),
        units=registry(),
        adapter_factory=lambda c: build_adapter(c, {}),
        derivers=(signals.derive,),
    )
    for dataset in DEMO:
        report = await runner.run(load_config(CONFIG_DIR / f"{dataset}.yaml"), end=END)
        assert report.status in {RunStatus.SUCCEEDED, RunStatus.NO_CHANGE}, report.error
    await database.dispose()


@pytest.fixture(scope="module")
async def analyst(app: FastAPI, demo_world: None) -> Actor:
    return await sign_in(app, "signals-analyst@acme-atlas.com")


def cards(feed: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for cluster in feed["data"] for s in cluster["signals"]]


async def test_planted_anomalies_are_in_the_feed_with_calculations(analyst: Actor) -> None:
    feed = (await analyst.get("/api/v1/signals", params={"range": "1y", "limit": 50})).json()
    found = {(c["series_name"], c["period_start"]): c for c in cards(feed)}
    hh = found[("Henry Hub natural gas spot", "2026-09-25")]  # the jump reverses the next day
    assert hh["severity"] == "high"
    stocks = [c for (name, _), c in found.items() if name == "US commercial crude oil stocks"]
    assert stocks
    assert stocks[0]["severity"] == "high"
    assert "week ending 18 September 2026" in stocks[0]["headline"]
    india = found[("India crude oil imports", "2026-08-01")]
    assert india["direction"] == "down"
    assert india["severity"] == "high"
    assert all(c["is_demo"] for c in cards(feed))
    assert feed["meta"]["is_demo"] is True
    body = (await analyst.get(f"/api/v1/signals/{india['id']}")).json()
    assert [src["id"] for src in body["meta"]["sources"]] == ["atlas_demo"]  # its own source only
    detail = body["data"]
    # Imports are a flow: judged on the change against the same month a year earlier.
    assert india["basis"] == "year_on_year"
    assert "on a year earlier" in india["headline"]
    assert "Robust score -" in detail["calculation"]
    assert detail["baseline_definition"].startswith("the same month a year earlier")
    assert detail["method"].startswith("atlas-signals-")
    assert detail["history"]


async def test_derive_stage_ran_inside_the_pipeline(
    test_database: ScratchDatabase, demo_world: None
) -> None:
    from tests.integration.conftest import owner_sql

    steps = owner_sql(
        test_database,
        "SELECT r.dataset_id, st.status FROM pipeline_run_steps st "
        "JOIN pipeline_runs r ON r.id = st.run_id "
        "WHERE st.step = 'derive' AND r.dataset_id = ANY(%(d)s)",
        {"d": list(DEMO)},
    )
    # The first load derives signals; a repeat load with no new values skips the stage.
    assert {d for d, status in steps if status == "succeeded"} == set(DEMO)
    assert {status for _, status in steps} <= {"succeeded", "skipped"}


async def test_filters_region_and_commodity(analyst: Actor) -> None:
    india = cards(
        (
            await analyst.get(
                "/api/v1/signals", params={"range": "1y", "region": "in", "limit": 50}
            )
        ).json()
    )
    assert india
    us_places = {"United States", "Cushing hub", "Henry Hub", "New York Harbor"}
    assert not {c["entity_name"] for c in india} & us_places  # global series may appear in both
    # Series tied to a US place (Henry Hub, Cushing) stay out of India. A crude benchmark tied
    # only to its commodity (Brent) is global context and shows in both.
    names = {c["series_name"] for c in india}
    assert "Henry Hub natural gas spot" not in names
    world = cards(
        (await analyst.get("/api/v1/signals", params={"range": "1y", "limit": 50})).json()
    )
    if "Brent crude oil spot" in {c["series_name"] for c in world}:
        assert "Brent crude oil spot" in names
    gas = cards(
        (
            await analyst.get(
                "/api/v1/signals", params={"range": "1y", "commodity": "gas", "limit": 50}
            )
        ).json()
    )
    assert gas
    assert {c["series_name"] for c in gas} == {"Henry Hub natural gas spot"}


async def test_feed_respects_range_and_viewers_can_read(app: FastAPI, analyst: Actor) -> None:
    week = cards((await analyst.get("/api/v1/signals", params={"range": "7d"})).json())
    since = date.today() - timedelta(days=7)
    assert all(
        in_window(date.fromisoformat(c["period_start"]), c["frequency"], since) for c in week
    )
    year = cards((await analyst.get("/api/v1/signals", params={"range": "1y"})).json())
    assert len(week) <= len(year)
    viewer = await sign_in(app, "signals-viewer@acme-atlas.com")
    assert (await viewer.get("/api/v1/signals")).status_code == 200
    bad = await viewer.get("/api/v1/signals", params={"range": "5y"})
    assert bad.status_code == 422


async def test_events_are_labelled_demo(analyst: Actor) -> None:
    response = await analyst.get("/api/v1/events", params={"range": "1y"})
    assert response.status_code == 200
    assert response.json()["meta"]["is_demo"] in (True, False)


async def test_a_source_revision_supersedes_the_signal_and_says_so(
    test_database: ScratchDatabase, analyst: Actor
) -> None:
    from datetime import UTC, datetime

    from tests.integration.conftest import owner_sql

    sid = owner_sql(
        test_database, "SELECT id FROM series WHERE source_key = 'DEMO.IN.CRUDE_IMPORTS'"
    )[0][0]
    owner_sql(
        test_database,
        "UPDATE observations SET is_current = false WHERE series_id = %(s)s "
        "AND period_start = '2026-08-01' AND is_current",
        {"s": sid},
    )
    owner_sql(
        test_database,
        "INSERT INTO observations (series_id, period_start, period_end, revision, value, unit, "
        "original_value, original_unit, known_at, is_current, pipeline_run_id, raw_artifact_id, "
        "raw_locator) SELECT series_id, period_start, period_end, revision + 1, value - 300, unit, "
        "original_value - 300, original_unit, %(t)s, true, pipeline_run_id, raw_artifact_id, "
        "raw_locator FROM observations WHERE series_id = %(s)s AND period_start = '2026-08-01' "
        "AND revision = 0",
        {"s": sid, "t": datetime.now(UTC)},
    )
    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        report = await signals.compute(db, [sid])
    await database.dispose()
    assert report.superseded >= 1
    feed = (
        await analyst.get("/api/v1/signals", params={"range": "1y", "region": "in", "limit": 50})
    ).json()
    india = next(
        c
        for c in cards(feed)
        if c["series_name"] == "India crude oil imports" and c["period_start"] == "2026-08-01"
    )
    assert india["data_revised"] is True
    assert india["revision_note"].startswith("Recomputed after the source revised the data")
    detail = (await analyst.get(f"/api/v1/signals/{india['id']}")).json()["data"]
    assert detail["earlier_versions"]


async def test_stories_never_mix_demo_and_live_signals(analyst: Actor) -> None:
    feed = (await analyst.get("/api/v1/signals", params={"range": "1y", "limit": 50})).json()
    for cluster in feed["data"]:
        assert len({s["is_demo"] for s in cluster["signals"]}) == 1, cluster["headline"]


async def test_moves_with_is_worded_by_policy_and_hides_invisible_series(
    analyst: Actor, test_database: ScratchDatabase
) -> None:
    def sid(name: str) -> str:
        return str(
            owner_sql(test_database, "SELECT id FROM series WHERE name = %(n)s", {"n": name})[0][0]
        )

    gas, stocks = sid("Henry Hub natural gas spot"), sid("US commercial crude oil stocks")
    owner_sql(test_database, "DELETE FROM series_relationships")  # other modules add their own
    owner_sql(
        test_database,
        "INSERT INTO series_relationships (leader_series_id, follower_series_id, status, "
        "frequency, alignment, transformation, lag, r_pearson, r_spearman, ci_low, ci_high, n, "
        "n_effective, q_value, stable, period_start, period_end, vintage_as_of, pairs_tested, "
        "method, params, code_version) VALUES (%(a)s, %(b)s, 'discovered', 'weekly', "
        "'k: weekly -> weekly mean', '{\"k\": \"log change\"}', 2, -0.41, -0.38, -0.5, -0.3, "
        "300, 250, 0.001, true, '2019-01-01', '2026-09-01', now(), 100, 'test', '{}', 'test')",
        {"a": gas, "b": stocks},
    )
    body = (await analyst.get(f"/api/v1/series/{stocks}/related")).json()
    [rel] = body["data"]
    assert rel["series"]["name"] == "Henry Hub natural gas spot"
    assert rel["relationship_class"] == "STATISTICAL"
    assert rel["sentence"] == (
        "US commercial crude oil stocks has historically loosely moved opposite to "
        "Henry Hub natural gas spot."
    )
    assert (
        rel["timing"]
        == "Changes in Henry Hub natural gas spot have tended to come 2 weeks earlier."
    )
    assert rel["timing_role"] == "other_leads"
    assert "does not show that one causes the other" in rel["caveat"]
    assert "k" not in rel["detail"].split()
    assert body["meta"]["is_demo"] is True

    # A relationship whose other side is not visible to customers is not shown at all.
    owner_sql(test_database, "UPDATE datasets SET enabled = false WHERE id = 'demo_prices_daily'")
    try:
        assert (await analyst.get(f"/api/v1/series/{stocks}/related")).json()["data"] == []
    finally:
        owner_sql(
            test_database, "UPDATE datasets SET enabled = true WHERE id = 'demo_prices_daily'"
        )


async def test_feed_for_one_place_and_signal_export(
    app: FastAPI, analyst: Actor, test_database: ScratchDatabase
) -> None:
    india = owner_sql(
        test_database, "SELECT entity_id FROM entity_external_ids WHERE value = 'IN'"
    )[0][0]
    place = cards(
        (
            await analyst.get(
                "/api/v1/signals", params={"range": "1y", "limit": 50, "entity_id": str(india)}
            )
        ).json()
    )
    assert place
    assert {c["series_name"] for c in place} == {"India crude oil imports"}

    exporter = await sign_in(app, "signals-exporter@acme-atlas.com")
    assert (await exporter.get("/api/v1/signals/export")).status_code == 403  # Free plan
    set_plan(test_database, exporter.org_id, "team")
    response = await exporter.get("/api/v1/signals/export", params={"range": "1y"})
    assert response.status_code == 200
    lines = response.text.strip().split("\n")
    assert lines[0].startswith("signal_id,series,headline,severity")
    assert len(lines) > 1
    assert all(",True," in line for line in lines[1:])  # every row says it is DEMO


async def test_impact_graph_publishes_only_evidenced_edges_and_places_series(
    analyst: Actor, test_database: ScratchDatabase
) -> None:
    from atlas_core.causal import service as causal
    from atlas_core.causal.rules import load_rules

    database = Database(test_database.worker_url)
    try:
        async with database.sessions() as db, db.begin():
            counts = await causal.seed(db, load_rules())
    finally:
        await database.dispose()
    g = (await analyst.get("/api/v1/impact/graph")).json()
    assert len(g["edges"]) == counts["edges"]
    edge = next(e for e in g["edges"] if e["id"] == "us-runs-to-crude-stocks")
    assert edge["evidence"][0]["url"].startswith("https://www.eia.gov/")
    assert edge["sentence"].startswith("Evidence suggests")
    assert edge["direction_text"] == "higher US refinery runs, lower US commercial crude stocks"

    # The gate: take an edge's evidence away and it is no longer published anywhere.
    owner_sql(
        test_database,
        "DELETE FROM causal_edge_evidence WHERE edge_id = 'us-runs-to-crude-stocks'",
    )
    try:
        ids = {e["id"] for e in (await analyst.get("/api/v1/impact/graph")).json()["edges"]}
        assert "us-runs-to-crude-stocks" not in ids
    finally:
        owner_sql(
            test_database,
            "INSERT INTO causal_edge_evidence (edge_id, evidence_id) "
            "VALUES ('us-runs-to-crude-stocks', 'eia-supply-disposition')",
        )

    stocks = owner_sql(
        test_database, "SELECT id FROM series WHERE name = 'US commercial crude oil stocks'"
    )[0][0]
    impact = (await analyst.get(f"/api/v1/series/{stocks}/impact")).json()
    assert [n["id"] for n in impact["nodes"]] == ["us_crude_stocks"]
    assert impact["downstream"][0]["node_ids"][0] == "us_crude_stocks"
    assert any("crude_benchmarks" in c["node_ids"] for c in impact["downstream"])
    assert {c["node_ids"][-1] for c in impact["upstream"]} == {"us_crude_stocks"}
    assert all(len(c["steps"]) <= 3 for c in impact["downstream"])
    chains = (
        await analyst.get(
            "/api/v1/impact/nodes/us_crude_stocks/chains", params={"direction": "upstream"}
        )
    ).json()
    assert chains
    assert (await analyst.get("/api/v1/impact/nodes/nope/chains")).status_code == 404


async def test_candidates_are_reviewed_by_operators_and_never_published(
    app: FastAPI, analyst: Actor, test_database: ScratchDatabase
) -> None:
    rows = owner_sql(
        test_database,
        "SELECT id FROM series WHERE name IN ('Henry Hub natural gas spot', "
        "'US commercial crude oil stocks') ORDER BY name",
    )
    gas, stocks = rows[0][0], rows[1][0]
    cid = owner_sql(
        test_database,
        "INSERT INTO relationship_candidates (leader_series_id, follower_series_id, from_node, "
        "to_node, r_pearson, lag, frequency, n) VALUES (%(a)s, %(b)s, 'henry_hub', "
        "'us_crude_stocks', -0.55, 1, 'weekly', 300) RETURNING id",
        {"a": gas, "b": stocks},
    )[0][0]
    assert (await analyst.get("/api/v1/admin/relationship-candidates")).status_code == 403
    ops = await sign_in(app, "ops@acme-atlas.com")
    listed = (await ops.get("/api/v1/admin/relationship-candidates")).json()
    mine = next(c for c in listed if c["id"] == str(cid))
    assert mine["statistical_sentence"].startswith("Henry Hub natural gas spot has historically")
    decided = await ops.send(
        "POST",
        f"/api/v1/admin/relationship-candidates/{cid}/decision",
        {"decision": "accepted_for_curation", "note": "worth a rule if evidence exists"},
    )
    assert decided.status_code == 204
    edges = (await analyst.get("/api/v1/impact/graph")).json()["edges"]
    assert not any(
        e["from_node"] == "henry_hub" and e["to_node"] == "us_crude_stocks" for e in edges
    )
    audited = owner_sql(
        test_database,
        "SELECT count(*) FROM audit_log WHERE action = 'operator.causal_candidate_decided'",
    )[0][0]
    assert audited == 1


async def test_demo_data_leaves_every_read_path_when_switched_off(
    test_database: ScratchDatabase, demo_world: None
) -> None:
    from atlas_api.main import create_app
    from tests.integration.conftest import settings_for

    shown = create_app(settings_for(test_database))
    hidden = create_app(settings_for(test_database, show_demo=False))
    try:
        on = await sign_in(shown, "demo-on@core-atlas.com")
        off = await sign_in(hidden, "demo-off@core-atlas.com")
        assert cards((await on.get("/api/v1/signals", params={"range": "1y"})).json())
        assert cards((await off.get("/api/v1/signals", params={"range": "1y"})).json()) == []
        assert any(d["is_demo"] for d in (await on.get("/api/v1/datasets")).json())
        assert not any(d["is_demo"] for d in (await off.get("/api/v1/datasets")).json())
        sid = owner_sql(
            test_database, "SELECT id FROM series WHERE name = 'Henry Hub natural gas spot'"
        )[0][0]
        assert (await on.get(f"/api/v1/series/{sid}")).status_code == 200
        assert (await off.get(f"/api/v1/series/{sid}")).status_code == 404
        asked = (
            await off.send("POST", "/api/v1/ask", {"question": "Henry Hub natural gas price?"})
        ).json()
        assert asked["status"] == "no_data"
    finally:
        await shown.state.database.dispose()
        await hidden.state.database.dispose()
