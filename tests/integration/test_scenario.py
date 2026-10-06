# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The closure scenario through the API on the published rule set: ranges, citations, and
refusals for what the engine cannot model."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI

from atlas_core.causal import service as causal
from atlas_core.causal.rules import load_rules
from atlas_core.db.engine import Database
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from tests.integration.conftest import ScratchDatabase, owner_sql, sign_in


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


async def test_everywhere_ranks_who_is_hit_and_who_gains(
    app: FastAPI, test_database: ScratchDatabase, rules_seeded: None
) -> None:
    from atlas_core.ontology.entities_write import EntityWrite, upsert_entity

    database = Database(test_database.worker_url)
    ids = {}
    async with database.sessions() as db, db.begin():
        for key, name in [("IMP", "Importland"), ("GLF", "Gulfland"), ("FAR", "Farland")]:
            ids[key] = await upsert_entity(
                db,
                EntityWrite(
                    source_id="atlas_reference",
                    natural_key=f"test-everywhere-{key}",
                    type_id="country",
                    name=name,
                ),
            )
    await database.dispose()
    rows = [
        # Importland: 10,000 kt; 60% through Hormuz.
        (ids["IMP"], "import", "chokepoint6", 6000.0, 0.6),
        (ids["IMP"], "import", "chokepoint5", 4000.0, 0.4),
        # Gulfland exports all through Hormuz; Farland's never pass it.
        (ids["GLF"], "export", "chokepoint6", 6000.0, 1.0),
        (ids["GLF"], "export", "total", 6000.0, 1.0),
        (ids["FAR"], "export", "total", 4000.0, 1.0),
    ]
    for country, side, passage, kt, share in rows:
        owner_sql(
            test_database,
            "INSERT INTO route_exposure (country_id, side, passage, period_from, period_to, "
            "crude_kt, share, source_id) VALUES (%(c)s, %(s)s, %(p)s, '2025-03-01', "
            "'2026-02-01', %(kt)s, %(sh)s, 'un_comtrade') ON CONFLICT DO NOTHING",
            {"c": country, "s": side, "p": passage, "kt": kt, "sh": share},
        )
    operator = await sign_in(app, "ops@acme-atlas.com")
    body = (
        await operator.get("/api/v1/impact/scenario", params={"closed": "hormuz", "brent": 70.9})
    ).json()
    e = body["everywhere"]
    assert [(h["name"], h["share"]) for h in e["cut_off_importers"]] == [("Importland", 0.6)]
    assert [h["name"] for h in e["stranded_exporters"]] == ["Gulfland"]
    assert [h["name"] for h in e["gaining_exporters"]] == ["Farland"]
    low, high = e["gaining_exporters"][0]["usd_m_month"]
    assert 0 < low < high
    member = await sign_in(app, "everywhere-member@bolt-atlas.com")
    hidden = (
        await member.get("/api/v1/impact/scenario", params={"closed": "hormuz", "brent": 70.9})
    ).json()
    assert hidden["everywhere"] is None  # routed flows are personal-use data


async def test_lng_is_routed_apart_from_crude(
    app: FastAPI, test_database: ScratchDatabase, rules_seeded: None
) -> None:
    from atlas_core.ontology.entities_write import EntityWrite, upsert_entity

    database = Database(test_database.worker_url)
    ids = {}
    async with database.sessions() as db, db.begin():
        for key, name in [("BUY", "Gasbuyland"), ("QAT", "Gasgulfland"), ("TNY", "Tinyland")]:
            ids[key] = await upsert_entity(
                db,
                EntityWrite(
                    source_id="atlas_reference",
                    natural_key=f"test-lng-{key}",
                    type_id="country",
                    name=name,
                ),
            )
    await database.dispose()
    rows = [
        # Gasbuyland: 8 Mt of LNG a year, half through Hormuz.
        (ids["BUY"], "import", "chokepoint6", 4000.0, 0.5),
        (ids["BUY"], "import", "chokepoint5", 4000.0, 0.5),
        # Gasgulfland ships 4 Mt, all through Hormuz; Tinyland's 0.2 Mt is too small to list.
        (ids["QAT"], "export", "chokepoint6", 4000.0, 1.0),
        (ids["QAT"], "export", "total", 4000.0, 1.0),
        (ids["TNY"], "export", "chokepoint6", 200.0, 1.0),
        (ids["TNY"], "export", "total", 200.0, 1.0),
    ]
    for country, side, passage, kt, share in rows:
        owner_sql(
            test_database,
            "INSERT INTO route_exposure (country_id, commodity, side, passage, period_from, "
            "period_to, crude_kt, share, source_id) VALUES (%(c)s, 'lng', %(s)s, %(p)s, "
            "'2025-03-01', '2026-02-01', %(kt)s, %(sh)s, 'un_comtrade') ON CONFLICT DO NOTHING",
            {"c": country, "s": side, "p": passage, "kt": kt, "sh": share},
        )
    operator = await sign_in(app, "ops@acme-atlas.com")
    body = (
        await operator.get("/api/v1/impact/scenario", params={"closed": "hormuz", "brent": 70.9})
    ).json()
    lng = body["lng"]
    assert lng["trapped_mt_year"] == 4.2
    assert [(h["name"], h["share"], h["mt_year"]) for h in lng["cut_off_importers"]] == [
        ("Gasbuyland", 0.5, 8.0)
    ]
    assert [h["name"] for h in lng["stranded_exporters"]] == ["Gasgulfland"]
    crude = body["everywhere"]
    assert "Gasbuyland" not in [h["name"] for h in crude["cut_off_importers"]]
    member = await sign_in(app, "lng-member@bolt-atlas.com")
    hidden = (
        await member.get("/api/v1/impact/scenario", params={"closed": "hormuz", "brent": 70.9})
    ).json()
    assert hidden["lng"] is None  # routed flows are personal-use data


async def test_one_place_says_how_a_closure_reaches_it(
    app: FastAPI, test_database: ScratchDatabase, rules_seeded: None
) -> None:
    from atlas_core.ontology.entities_write import EntityWrite, upsert_entity

    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        hit = await upsert_entity(
            db,
            EntityWrite(
                source_id="atlas_reference",
                natural_key="test-place-hit",
                type_id="country",
                name="Placeland",
            ),
        )
        clear = await upsert_entity(
            db,
            EntityWrite(
                source_id="atlas_reference",
                natural_key="test-place-clear",
                type_id="country",
                name="Clearland",
            ),
        )
    await database.dispose()
    for country, passage, kt, share in [
        (hit, "chokepoint6", 3000.0, 0.3),
        (hit, "chokepoint5", 7000.0, 0.7),
        (clear, "chokepoint5", 5000.0, 1.0),
    ]:
        owner_sql(
            test_database,
            "INSERT INTO route_exposure (country_id, side, passage, period_from, period_to, "
            "crude_kt, share, source_id) VALUES (%(c)s, 'import', %(p)s, '2025-03-01', "
            "'2026-02-01', %(kt)s, %(sh)s, 'un_comtrade') ON CONFLICT DO NOTHING",
            {"c": country, "p": passage, "kt": kt, "sh": share},
        )
    operator = await sign_in(app, "ops@acme-atlas.com")

    async def ask(place: object) -> Any:
        r = await operator.get(
            "/api/v1/impact/scenario",
            params={"closed": "hormuz", "brent": 70.9, "place": str(place)},
        )
        assert r.status_code == 200, r.text
        return r.json()

    body = await ask(hit)
    assert {"Placeland", "Clearland"} <= {p["name"] for p in body["places"]}
    place = body["place"]
    assert place["verdict"][0].startswith("Physically cut off: 30%")
    assert place["flows"][0]["cut_share"] == 0.3
    clear_place = (await ask(clear))["place"]
    assert clear_place["verdict"][0].startswith("No physical effect")
