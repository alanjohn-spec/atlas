# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Sea routes over IMF PortWatch ports and chokepoints (personal use): an operator's session
routes between ports and closes chokepoints; customers cannot see the places, so cannot route."""

from __future__ import annotations

from uuid import UUID

import pytest
from fastapi import FastAPI
from shapely.geometry import Point

from atlas_core.db.engine import Database
from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from tests.integration.conftest import ScratchDatabase, sign_in


@pytest.fixture(scope="module")
async def places(test_database: ScratchDatabase) -> dict[str, UUID]:
    database = Database(test_database.worker_url)
    out: dict[str, UUID] = {}
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
        for key, kind, name, lon, lat in [
            ("port1091", "port", "Ras Tanura", 50.1229, 26.6717),
            ("port824", "port", "Ningbo", 121.8818, 29.9208),
            ("port583", "port", "Cochin (Kochi)", 76.2592, 9.9694),
            ("chokepoint6", "chokepoint", "Strait of Hormuz", 56.8598, 26.2969),
            ("chokepoint5", "chokepoint", "Malacca Strait", 102.6651, 1.517),
            ("chokepoint19", "chokepoint", "Sunda Strait", 105.775, -5.967),
        ]:
            out[name] = await upsert_entity(
                db,
                EntityWrite(
                    source_id="imf_portwatch",
                    natural_key=key,
                    type_id=kind,
                    name=name,
                    geometry=Point(lon, lat),
                ),
            )
    await database.dispose()
    return out


async def test_operator_routes_and_closes_chokepoints(
    app: FastAPI, places: dict[str, UUID]
) -> None:
    operator = await sign_in(app, "ops@acme-atlas.com")
    assert operator.me["user"]["is_operator"] is True
    listed = (await operator.get("/api/v1/routes/chokepoints")).json()["data"]
    assert [c["name"] for c in listed] == ["Strait of Hormuz", "Malacca Strait", "Sunda Strait"]
    params = {"from": str(places["Ras Tanura"]), "to": str(places["Ningbo"])}
    normal = (await operator.get("/api/v1/routes/sea", params=params)).json()["data"]
    assert [p["name"] for p in normal["normal"]["passages"]] == [
        "Strait of Hormuz",
        "Malacca Strait",
    ]
    assert normal["affected"] is False

    closed = {**params, "closed": str(places["Malacca Strait"])}
    response = await operator.get("/api/v1/routes/sea", params=closed)
    assert response.status_code == 200, response.text
    body = response.json()
    data = body["data"]
    assert data["affected"] is True
    assert "Sunda Strait" in [p["name"] for p in data["rerouted"]["passages"]]
    assert 500 < data["added_nm"] < 800  # Sunda adds about 625 nautical miles
    assert {s["id"] for s in body["meta"]["sources"]} == {"imf_portwatch"}

    # Kochi's Gulf crude does not pass Malacca; closing Hormuz leaves it no sea route at all.
    kochi = {"from": str(places["Ras Tanura"]), "to": str(places["Cochin (Kochi)"])}
    malacca = (
        await operator.get(
            "/api/v1/routes/sea", params={**kochi, "closed": str(places["Malacca Strait"])}
        )
    ).json()["data"]
    assert malacca["affected"] is False
    hormuz = (
        await operator.get(
            "/api/v1/routes/sea", params={**kochi, "closed": str(places["Strait of Hormuz"])}
        )
    ).json()["data"]
    assert hormuz["affected"] is True
    assert hormuz["rerouted"] is None


async def test_only_chokepoints_can_be_closed(app: FastAPI, places: dict[str, UUID]) -> None:
    operator = await sign_in(app, "ops@acme-atlas.com")
    params = {
        "from": str(places["Ras Tanura"]),
        "to": str(places["Ningbo"]),
        "closed": str(places["Cochin (Kochi)"]),
    }
    assert (await operator.get("/api/v1/routes/sea", params=params)).status_code == 422


async def test_customers_cannot_route_over_personal_use_places(
    app: FastAPI, places: dict[str, UUID]
) -> None:
    member = await sign_in(app, "routes-member@bolt-atlas.com")
    params = {"from": str(places["Ras Tanura"]), "to": str(places["Ningbo"])}
    assert (await member.get("/api/v1/routes/sea", params=params)).status_code == 404
    assert (await member.get("/api/v1/routes/chokepoints")).json()["data"] == []


async def test_a_multi_part_line_gets_a_label_point(test_database: ScratchDatabase) -> None:
    """GEM maps some pipelines as separate parts that do not join; labelling must not fail."""
    from shapely.geometry import MultiLineString
    from sqlalchemy import text

    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
        eid = await upsert_entity(
            db,
            EntityWrite(
                source_id="global_energy_monitor",
                natural_key="gem:TEST",
                type_id="pipeline",
                name="Two-part pipeline (test)",
                geometry=MultiLineString([[(150, -40), (151, -40)], [(155, -35), (159, -35)]]),
            ),
        )
        x = await db.scalar(
            text("SELECT ST_X(label_point) FROM entities WHERE id = :i"), {"i": eid}
        )
    await database.dispose()
    assert x == 157  # the midpoint of the longer part
