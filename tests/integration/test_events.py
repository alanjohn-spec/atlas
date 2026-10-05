# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Events through the API: an event with no end date is still going on, so it shows in every
recent window; one that ended long ago does not."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi import FastAPI

from atlas_core.db.engine import Database
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from tests.integration.conftest import ScratchDatabase, owner_sql, sign_in


@pytest.fixture(scope="module")
async def events_seeded(test_database: ScratchDatabase) -> None:
    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
    await database.dispose()
    long_ago = date.today() - timedelta(days=200)
    for key, title, ends in [
        ("ongoing", "Ongoing closure (test)", None),
        ("ended", "Ended disruption (test)", long_ago + timedelta(days=5)),
    ]:
        owner_sql(
            test_database,
            "INSERT INTO events (event_type, title, summary, starts_on, ends_on, source_id, "
            "natural_key) VALUES ('test', %(t)s, 'test', %(a)s, %(b)s, 'eia', %(k)s) "
            "ON CONFLICT DO NOTHING",
            {"t": title, "a": long_ago, "b": ends, "k": f"test-event-{key}"},
        )


async def test_an_open_ended_event_is_ongoing(app: FastAPI, events_seeded: None) -> None:
    viewer = await sign_in(app, "events-viewer@acme-atlas.com")
    body = (await viewer.get("/api/v1/events", params={"region": "both", "range": "30d"})).json()
    titles = {e["title"] for e in body["data"]}
    assert "Ongoing closure (test)" in titles
    assert "Ended disruption (test)" not in titles
