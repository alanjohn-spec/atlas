# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Ownership through the API: an asset lists its owners and an owner its assets, largest share
first, with whether each holds it directly."""

from __future__ import annotations

from uuid import UUID

import pytest
from fastapi import FastAPI
from shapely.geometry import LineString

from atlas_core.db.engine import Database
from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from tests.integration.conftest import ScratchDatabase, owner_sql, sign_in


@pytest.fixture(scope="module")
async def owned(test_database: ScratchDatabase) -> dict[str, UUID]:
    database = Database(test_database.worker_url)
    ids: dict[str, UUID] = {}
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
        ids["pipe"] = await upsert_entity(
            db,
            EntityWrite(
                source_id="global_energy_monitor",
                natural_key="gem:TEST-OWNED",
                type_id="pipeline",
                name="Test crude pipeline",
                geometry=LineString([(120, -30), (121, -30)]),
            ),
        )
        for key, name in [("a", "Direct Owner Co"), ("b", "Holding Co")]:
            ids[key] = await upsert_entity(
                db,
                EntityWrite(
                    source_id="global_energy_monitor",
                    natural_key=f"gem:TEST-{key}",
                    type_id="company",
                    name=name,
                ),
            )
    await database.dispose()
    for owner, share, path in [
        ("a", 60.0, "Direct Owner Co -> Test crude pipeline [60.0%]"),
        ("b", 24.0, "Holding Co -> Other Co [60.0%] -> Test crude pipeline [40.0%]"),
    ]:
        owner_sql(
            test_database,
            "INSERT INTO entity_links (subject_id, object_id, relation, share, path, source_id) "
            "VALUES (%(a)s, %(b)s, 'owns', %(s)s, %(p)s, 'global_energy_monitor') "
            "ON CONFLICT DO NOTHING",
            {"a": ids[owner], "b": ids["pipe"], "s": share, "p": path},
        )
    return ids


async def test_an_asset_lists_its_owners_and_an_owner_its_assets(
    app: FastAPI, owned: dict[str, UUID]
) -> None:
    viewer = await sign_in(app, "owners-viewer@acme-atlas.com")
    asset = (await viewer.get(f"/api/v1/entities/{owned['pipe']}/ownership")).json()
    owners = asset["data"]["owners"]
    assert [o["name"] for o in owners] == ["Direct Owner Co", "Holding Co"]  # largest first
    assert [o["direct"] for o in owners] == [True, False]
    assert {s["id"] for s in asset["meta"]["sources"]} == {"global_energy_monitor"}
    company = (await viewer.get(f"/api/v1/entities/{owned['b']}/ownership")).json()["data"]
    assert [o["name"] for o in company["owns"]] == ["Test crude pipeline"]
    assert company["owns"][0]["share"] == 24.0
