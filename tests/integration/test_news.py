# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""GDELT news watches end to end: counted days -> a spike -> the operator confirms -> the
worker publishes an event everyone can see (GDELT is open with citation)."""

from __future__ import annotations

import json
from datetime import date, timedelta

from fastapi import FastAPI

from atlas_core.db.engine import Database
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from atlas_core.routes import news_service
from atlas_core.routes.news import ALL, read_watches
from tests.integration.conftest import ScratchDatabase, owner_sql, sign_in


async def test_a_confirmed_spike_becomes_an_event(
    app: FastAPI, test_database: ScratchDatabase
) -> None:
    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
    start = date.today() - timedelta(days=40)
    for i, m in enumerate([10] * 31 + [150, 200, 180]):
        day = start + timedelta(days=i)
        for key, mentions in [("suez", m), (ALL, 10_000)]:
            owner_sql(
                test_database,
                "INSERT INTO news_watch_days (watch_key, day, events, mentions, top_urls, files) "
                "VALUES (%(k)s, %(d)s, 1, %(m)s, %(u)s, 96) ON CONFLICT DO NOTHING",
                {
                    "k": key,
                    "d": day,
                    "m": mentions,
                    "u": json.dumps(["https://news.example/suez"] if key == "suez" else []),
                },
            )
    watches = read_watches()
    async with database.sessions() as db, db.begin():
        assert (await news_service.detect(db, watches))["spikes"] >= 1

    operator = await sign_in(app, "ops@acme-atlas.com")
    view = (await operator.get("/api/v1/admin/news-watches")).json()
    alert = next(a for a in view["alerts"] if a["watch_key"] == "suez")
    assert alert["status"] == "pending"
    assert alert["starts_on"] == str(start + timedelta(days=31))
    assert alert["urls"] == ["https://news.example/suez"]
    suez = next(w for w in view["watches"] if w["key"] == "suez")
    assert suez["days"][-1]["share_pm"] == 18.0

    member = await sign_in(app, "news-member@bolt-atlas.com")
    denied = await member.get("/api/v1/admin/news-watches")
    assert denied.status_code in (403, 404)

    url = f"/api/v1/admin/news-alerts/{alert['id']}/decision"
    done = await operator.send(
        "POST", url, {"decision": "confirmed", "title": "Suez clashes (test)"}
    )
    assert done.status_code == 204, done.text
    again = await operator.send("POST", url, {"decision": "dismissed"})
    assert again.status_code == 409

    async with database.sessions() as db, db.begin():
        assert await news_service.publish_confirmed(db, watches) == 1
    await database.dispose()
    events = (await member.get("/api/v1/events", params={"region": "both", "range": "90d"})).json()
    ev = next(e for e in events["data"] if e["title"] == "Suez clashes (test)")
    assert ev["entity_names"] == []  # chokepoints are not seeded in this database
    assert "GDELT" in ev["summary"]
    assert any(s["id"] == "gdelt" for s in events["meta"]["sources"])
    linked = owner_sql(
        test_database, "SELECT event_id FROM news_alerts WHERE id = %(i)s", {"i": alert["id"]}
    )
    assert linked[0][0] is not None
