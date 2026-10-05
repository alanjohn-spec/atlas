# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""World model on real PostGIS with small, hand-made geometry (offline, deterministic):
search, hierarchy, radius, containment, map layers, tiles, the licence gate, DEMO flags,
and the read-only boundary for the API role."""

from __future__ import annotations

from uuid import UUID

import pytest
from fastapi import FastAPI
from shapely.geometry import LineString, Point, box
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from atlas_core.db.engine import Database
from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from tests.integration.conftest import Actor, ScratchDatabase, sign_in

W: dict[str, UUID] = {}


@pytest.fixture(scope="module")
async def world(test_database: ScratchDatabase) -> dict[str, UUID]:
    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
        await db.execute(
            text(
                """
                INSERT INTO licence_records (id, name, url, tier, commercial_use, display,
                  derived_use, redistribution, attribution, reviewed_on, reviewer)
                VALUES ('test-open', 'Test open', 'https://example.org', 'A', true, true, true,
                        true, 'Test boundaries', '2026-10-01', 'test'),
                       ('test-incomplete', 'Unreviewed', NULL, NULL, NULL, NULL, NULL, NULL,
                        NULL, NULL, NULL)
                ON CONFLICT DO NOTHING
                """
            )
        )
        await db.execute(
            text(
                """
                INSERT INTO data_sources (id, name, publisher, licence_id) VALUES
                  ('test_geo', 'Test geography', 'Tests', 'test-open'),
                  ('test_unlicensed', 'Unlicensed vendor', 'Tests', 'test-incomplete')
                ON CONFLICT DO NOTHING
                """
            )
        )

        async def put(key: str, **kw: object) -> UUID:
            W[key] = await upsert_entity(db, EntityWrite(natural_key=key, **kw))
            return W[key]

        country = await put(
            "testland",
            source_id="test_geo",
            type_id="country",
            name="Testland",
            geometry=box(0, 0, 10, 10),
            external_ids=[("iso3166_1_alpha2", "TL")],
        )
        west = await put(
            "west",
            source_id="test_geo",
            type_id="state",
            name="West Province",
            geometry=box(0, 0, 5, 10),
            country_id=country,
            parent_id=country,
        )
        east = await put(
            "east",
            source_id="test_geo",
            type_id="state",
            name="East Province",
            geometry=box(5, 0, 10, 10),
            country_id=country,
            parent_id=country,
        )
        await put(
            "r1",
            source_id="atlas_demo",
            type_id="refinery",
            name="Alpha refinery",
            geometry=Point(2, 2),
            country_id=country,
            parent_id=west,
            aliases=[("Alpha works", "name")],
        )
        await put(
            "p1",
            source_id="atlas_demo",
            type_id="port",
            name="Alpha port",
            geometry=Point(2.5, 2),
            country_id=country,
            parent_id=west,
        )
        await put(
            "r2",
            source_id="atlas_demo",
            type_id="refinery",
            name="Beta refinery",
            geometry=Point(8, 8),
            country_id=country,
            parent_id=east,
        )
        await put(
            "hidden",
            source_id="test_unlicensed",
            type_id="refinery",
            name="Hidden refinery",
            geometry=Point(2.1, 2.1),
            country_id=country,
            parent_id=west,
        )
        await put(
            "line",
            source_id="atlas_demo",
            type_id="pipeline",
            name="Alpha-Beta pipeline",
            geometry=LineString([(2, 2), (8, 8)]),
            country_id=country,
            parent_id=country,
        )
    await database.dispose()
    return W


@pytest.fixture(scope="module")
async def viewer(app: FastAPI, world: dict[str, UUID]) -> Actor:
    return await sign_in(app, "world-viewer@acme-atlas.com")


async def test_search_finds_names_and_aliases_but_never_unlicensed_rows(viewer: Actor) -> None:
    body = (await viewer.get("/api/v1/search", params={"q": "refinery"})).json()
    names = [h["name"] for h in body["data"]]
    assert "Alpha refinery" in names
    assert "Beta refinery" in names
    assert "Hidden refinery" not in names
    assert body["meta"]["is_demo"] is True
    by_alias = (await viewer.get("/api/v1/search", params={"q": "alpha works"})).json()["data"]
    assert by_alias[0]["name"] == "Alpha refinery"
    assert by_alias[0]["matched_alias"] == "Alpha works"
    assert by_alias[0]["context"] == "West Province, Testland"


async def test_entity_detail_has_hierarchy_children_and_provenance(viewer: Actor) -> None:
    r1 = (await viewer.get(f"/api/v1/entities/{W['r1']}")).json()
    assert [a["name"] for a in r1["data"]["ancestors"]] == ["West Province", "Testland"]
    assert r1["data"]["is_demo"] is True
    assert r1["data"]["location"] == [2.0, 2.0]
    line = (await viewer.get(f"/api/v1/entities/{W['line']}")).json()["data"]
    assert line["location"] == [5.0, 5.0]  # labelled halfway along, not at an end
    assert r1["meta"]["sources"][0]["id"] == "atlas_demo"
    assert "DEMO" in r1["meta"]["sources"][0]["attribution"]

    country = (await viewer.get(f"/api/v1/entities/{W['testland']}")).json()["data"]
    counts = {c["type"]: c["count"] for c in country["children"]}
    assert counts == {"state": 2, "port": 1, "refinery": 2, "pipeline": 1}  # hidden one excluded
    assert country["external_ids"] == {"iso3166_1_alpha2": "TL"}


async def test_unlicensed_rows_are_not_reachable_by_id(viewer: Actor) -> None:
    response = await viewer.get(f"/api/v1/entities/{W['hidden']}")
    assert response.status_code == 404


async def test_radius_uses_real_distances(viewer: Actor) -> None:
    near = (
        await viewer.get(f"/api/v1/entities/{W['r1']}/nearby", params={"radius_km": 100})
    ).json()
    hits = {h["name"]: h["distance_km"] for h in near["data"]}
    # 0.5 degrees of longitude at 2 degrees N is about 55.6 km on the WGS84 spheroid; the
    # pipeline starts at the refinery, so it is 0 km away.
    assert hits == {"Alpha port": pytest.approx(55.6, abs=0.3), "Alpha-Beta pipeline": 0.0}
    close = (await viewer.get(f"/api/v1/entities/{W['r1']}/nearby", params={"radius_km": 1})).json()
    assert [h["name"] for h in close["data"]] == ["Alpha-Beta pipeline"]
    far = (await viewer.get(f"/api/v1/entities/{W['r2']}/nearby", params={"radius_km": 1})).json()
    assert [h["name"] for h in far["data"]] == ["Alpha-Beta pipeline"]  # it ends at Beta too
    too_far = await viewer.get(f"/api/v1/entities/{W['r1']}/nearby", params={"radius_km": 5000})
    assert too_far.status_code == 422


async def test_containment_is_spatial(viewer: Actor) -> None:
    west = (await viewer.get(f"/api/v1/entities/{W['west']}/within")).json()["data"]
    # Points inside, plus the pipeline that crosses the province.
    assert sorted(h["name"] for h in west) == [
        "Alpha port",
        "Alpha refinery",
        "Alpha-Beta pipeline",
    ]
    only = (
        await viewer.get(f"/api/v1/entities/{W['west']}/within", params={"type": "port"})
    ).json()["data"]
    assert [h["name"] for h in only] == ["Alpha port"]
    point = await viewer.get(f"/api/v1/entities/{W['r1']}/within")
    assert point.status_code == 422


async def test_map_layers_count_only_visible_rows_and_flag_demo(viewer: Actor) -> None:
    layers = {lay["id"]: lay for lay in (await viewer.get("/api/v1/map/layers")).json()["data"]}
    assert layers["refinery"]["count"] == 2
    assert layers["refinery"]["is_demo"] is True
    assert 0 < layers["refinery"]["demo_count"] <= layers["refinery"]["count"]
    assert {"port", "refinery", "pipeline"} <= set(layers)  # other modules may add more types


async def test_vector_tiles(viewer: Actor) -> None:
    tile = await viewer.get("/api/v1/map/tiles/refinery/0/0/0.mvt")
    assert tile.status_code == 200
    assert tile.headers["content-type"] == "application/vnd.mapbox-vector-tile"
    assert b"Alpha refinery" in tile.content
    assert b"Hidden refinery" not in tile.content
    again = await viewer.get(
        "/api/v1/map/tiles/refinery/0/0/0.mvt", headers={"if-none-match": tile.headers["etag"]}
    )
    assert again.status_code == 304
    basemap = await viewer.get("/api/v1/map/tiles/countries/2/2/1.mvt")
    assert basemap.status_code == 200
    assert b"Testland" in basemap.content
    assert (await viewer.get("/api/v1/map/tiles/nope/0/0/0.mvt")).status_code == 404
    assert (await viewer.get("/api/v1/map/tiles/refinery/2/9/0.mvt")).status_code == 422


async def test_hierarchy_follows_reparenting_and_refuses_cycles(
    test_database: ScratchDatabase, world: dict[str, UUID]
) -> None:
    engine = create_async_engine(test_database.worker_url)
    try:
        async with engine.connect() as conn, conn.begin():
            await conn.execute(
                text("UPDATE entities SET parent_id = :p WHERE id = :id"),
                {"p": world["east"], "id": world["r1"]},
            )
            ancestors = (
                (
                    await conn.execute(
                        text(
                            "SELECT a.name FROM entity_hierarchy h "
                            "JOIN entities a ON a.id = h.ancestor_id "
                            "WHERE h.descendant_id = :id AND h.depth > 0 ORDER BY h.depth"
                        ),
                        {"id": world["r1"]},
                    )
                )
                .scalars()
                .all()
            )
            assert ancestors == ["East Province", "Testland"]
            await conn.rollback()
        async with engine.connect() as conn:
            with pytest.raises(DBAPIError, match="own ancestor"):
                async with conn.begin():
                    await conn.execute(
                        text("UPDATE entities SET parent_id = :p WHERE id = :id"),
                        {"p": world["r1"], "id": world["testland"]},
                    )
    finally:
        await engine.dispose()


async def test_the_api_role_cannot_write_global_data(
    test_database: ScratchDatabase, world: dict[str, UUID]
) -> None:
    engine = create_async_engine(test_database.app_url)
    try:
        async with engine.connect() as conn:
            with pytest.raises(DBAPIError, match="permission denied"):
                async with conn.begin():
                    await conn.execute(
                        text("UPDATE entities SET name = 'x' WHERE id = :id"), {"id": world["r1"]}
                    )
    finally:
        await engine.dispose()


async def test_unit_conversion_endpoint_labels_approximate_factors(viewer: Actor) -> None:
    result = (
        await viewer.get(
            "/api/v1/units/convert",
            params={"value": 10, "from": "kt", "to": "kbbl", "commodity": "crude_oil"},
        )
    ).json()
    assert result["value"] == pytest.approx(73.3)
    assert result["approximate"] is True
    assert result["citations"]
    bad = await viewer.get("/api/v1/units/convert", params={"value": 1, "from": "t", "to": "bbl"})
    assert bad.status_code == 422


async def test_commodities_and_metrics_are_data(viewer: Actor) -> None:
    commodities = {c["key"]: c for c in (await viewer.get("/api/v1/commodities")).json()}
    assert commodities["wti"]["parent_key"] == "crude_oil"
    assert commodities["diesel"]["commodity_class"] == "refined_product"
    metrics = {m["id"] for m in (await viewer.get("/api/v1/metrics")).json()}
    assert {"crude_spot_price", "refinery_utilization", "crude_imports_volume"} <= metrics
