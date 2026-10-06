# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The closure scenario through the API on the published rule set: ranges, citations, and
refusals for what the engine cannot model."""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from atlas_core.causal import service as causal
from atlas_core.causal.rules import load_rules
from atlas_core.db.engine import Database
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from tests.integration.conftest import ScratchDatabase, sign_in


@pytest.fixture(scope="module")
async def rules_seeded(test_database: ScratchDatabase) -> None:
    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
        await causal.seed(db, load_rules())
    await database.dispose()


async def test_scenario_returns_cited_ranges(app: FastAPI, rules_seeded: None) -> None:
    viewer = await sign_in(app, "scenario-viewer@acme-atlas.com")
    response = await viewer.get(
        "/api/v1/impact/scenario", params={"closed": "hormuz", "brent": 70.9}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    steps = {s["node"]: s for s in body["result"]["steps"]}
    price = steps["crude_benchmarks"]["value"]
    assert price["p10"] < price["p50"] < price["p90"]
    assert body["base_brent_date"] is None  # the caller gave the starting price
    cited = {e["id"] for e in body["evidence"]}
    assert {"eia-hormuz-2025", "fed-ifdp-1173", "imf-wp-16-254"} <= cited
    assert all(set(s["evidence"]) <= cited for s in body["result"]["steps"])


async def test_scenario_replays_an_observed_loss(app: FastAPI, rules_seeded: None) -> None:
    viewer = await sign_in(app, "scenario-viewer@acme-atlas.com")
    body = (
        await viewer.get(
            "/api/v1/impact/scenario",
            params={"closed": "hormuz", "brent": 70.9, "observed_loss": 6.72},
        )
    ).json()
    lost = next(s for s in body["result"]["steps"] if s["node"] == "world_oil_supply")["value"]
    assert lost["p10"] == lost["p90"] == 6.7


async def test_scenario_refuses_what_it_cannot_model(app: FastAPI, rules_seeded: None) -> None:
    viewer = await sign_in(app, "scenario-viewer@acme-atlas.com")
    unknown = await viewer.get("/api/v1/impact/scenario", params={"closed": "panama"})
    assert unknown.status_code == 422
    # Malacca is modelled from routed flows; without them (none in this database) it says so.
    malacca = await viewer.get(
        "/api/v1/impact/scenario", params={"closed": "malacca", "brent": 70.9}
    )
    assert malacca.status_code == 422
    assert "routes exposure" in malacca.json()["error"]["message"]
    nothing = await viewer.get("/api/v1/impact/scenario", params={"closed": "hormuz"})
    assert nothing.status_code == 404  # no Brent loaded in this database to start from


async def test_a_place_shows_the_chains_through_it(
    app: FastAPI, test_database: ScratchDatabase, rules_seeded: None
) -> None:
    from shapely.geometry import Point

    from atlas_core.ontology.entities_write import EntityWrite, upsert_entity

    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        hormuz = await upsert_entity(
            db,
            EntityWrite(
                source_id="imf_portwatch",
                natural_key="chokepoint6",
                type_id="chokepoint",
                name="Strait of Hormuz",
                geometry=Point(56.86, 26.3),
                external_ids=[("portwatch", "chokepoint6")],
            ),
        )
        await causal.seed(db, load_rules())  # links the hormuz node to the entity
    await database.dispose()

    operator = await sign_in(app, "ops@acme-atlas.com")
    body = (await operator.get(f"/api/v1/impact/entities/{hormuz}")).json()
    assert [n["id"] for n in body["nodes"]] == ["hormuz"]
    reached = {n for c in body["downstream"] for n in c["node_ids"]}
    assert {"gulf_oil_exports", "world_oil_supply", "crude_benchmarks"} <= reached

    member = await sign_in(app, "places-member@bolt-atlas.com")
    hidden = (await member.get(f"/api/v1/impact/entities/{hormuz}")).json()
    assert hidden["nodes"] == []  # a personal-use place is invisible to customers
