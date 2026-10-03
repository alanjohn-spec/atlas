# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Watchlists and alerts (Slice 9): plan limits, roles, tenant isolation, alerts that fire once
and only on new information, threshold rules, and watchlist-aware ranking."""

from __future__ import annotations

from fastapi import FastAPI

from atlas_core.db.engine import Database
from atlas_core.watchlists import service as watchlists
from tests.integration.conftest import ScratchDatabase, owner_sql, set_plan, sign_in
from tests.integration.test_signals_feed import demo_world  # noqa: F401 - shared fixture


async def evaluate(test_database: ScratchDatabase) -> int:
    database = Database(test_database.worker_url)
    try:
        async with database.sessions() as db, db.begin():
            return (await watchlists.evaluate(db)).notified
    finally:
        await database.dispose()


async def test_watchlists_and_alerts(
    app: FastAPI,
    demo_world: None,  # noqa: F811
    test_database: ScratchDatabase,
) -> None:
    owner = await sign_in(app, "watch-owner@core-atlas.com")
    free = await owner.send("POST", "/api/v1/watchlists", {"name": "Gas"})
    assert free.status_code == 201  # Free allows 3 watchlists ...
    gas = owner_sql(
        test_database, "SELECT id FROM series WHERE name = 'Henry Hub natural gas spot'"
    )[0][0]
    wid = free.json()["id"]
    assert (
        await owner.send("POST", f"/api/v1/watchlists/{wid}/items", {"series_id": str(gas)})
    ).status_code == 201
    no_rules = await owner.send(
        "POST", f"/api/v1/watchlists/{wid}/rules", {"name": "Moves", "kind": "signal"}
    )
    assert no_rules.status_code == 403  # ... but no alert rules
    set_plan(test_database, owner.org_id, "team")
    rule = await owner.send(
        "POST",
        f"/api/v1/watchlists/{wid}/rules",
        {"name": "Big gas moves", "kind": "signal", "min_severity": "high"},
    )
    assert rule.status_code == 201, rule.text

    # History never floods the inbox: existing signals predate the rule.
    await evaluate(test_database)
    assert (await owner.get("/api/v1/notifications")).json() == []

    # New information: a High signal on the watched series arrives after the rule.
    sig = owner_sql(
        test_database,
        "SELECT id FROM signals WHERE series_id = %(s)s AND severity = 'high' "
        "AND superseded_by IS NULL LIMIT 1",
        {"s": gas},
    )[0][0]
    owner_sql(
        test_database, "UPDATE signals SET data_known_at = now() WHERE id = %(i)s", {"i": sig}
    )
    assert await evaluate(test_database) >= 1
    assert await evaluate(test_database) == 0  # once per trigger
    inbox = (await owner.get("/api/v1/notifications")).json()
    mine = [n for n in inbox if n["link"] == f"/signals/{sig}"]
    assert len(mine) == 1
    assert mine[0]["email_status"] == "awaiting_email_service"  # no email service yet (Q2)
    assert mine[0]["is_demo"] is True
    assert (
        await owner.send("POST", f"/api/v1/notifications/{mine[0]['id']}/read", {})
    ).status_code == 204
    assert (await owner.get("/api/v1/notifications", params={"unread": True})).json() == []

    # A threshold rule needs the series on the watchlist, and fires on a new value past the level.
    latest = owner_sql(
        test_database,
        "SELECT period_start, value FROM observations_current WHERE series_id = %(s)s "
        "ORDER BY period_start DESC LIMIT 1",
        {"s": gas},
    )[0]
    level = await owner.send(
        "POST",
        f"/api/v1/watchlists/{wid}/rules",
        {
            "name": "Gas above",
            "kind": "threshold",
            "series_id": str(gas),
            "comparison": "above",
            "threshold": latest[1] - 0.5,
            "email": False,
        },
    )
    assert level.status_code == 201
    owner_sql(
        test_database,
        "UPDATE observations SET known_at = now() WHERE series_id = %(s)s AND period_start = %(p)s "
        "AND is_current",
        {"s": gas, "p": latest[0]},
    )
    assert await evaluate(test_database) == 1
    fired = [
        n
        for n in (await owner.get("/api/v1/notifications")).json()
        if n["rule_name"] == "Gas above"
    ]
    assert fired[0]["title"].startswith("Henry Hub natural gas spot is above")
    assert fired[0]["email_status"] == "not_requested"

    # The feed ranks and marks what the organization watches.
    feed = (await owner.get("/api/v1/signals", params={"range": "1y", "limit": 50})).json()
    watched = [s for c in feed["data"] for s in c["signals"] if s["watched"]]
    assert watched
    assert {s["series_name"] for s in watched} == {"Henry Hub natural gas spot"}

    # Viewers read, analysts manage; other organizations see nothing.
    viewer = await sign_in(app, "watch-viewer@roles-atlas.com")
    owner_sql(
        test_database,
        "UPDATE memberships SET role = 'viewer' WHERE user_id = %(u)s",
        {"u": viewer.user_id},
    )
    assert (await viewer.get("/api/v1/watchlists")).status_code == 200
    assert (await viewer.send("POST", "/api/v1/watchlists", {"name": "x"})).status_code == 403
    stranger = await sign_in(app, "watch-stranger@bolt-atlas.com")
    assert (await stranger.get(f"/api/v1/watchlists/{wid}")).status_code == 404
    assert (await stranger.get("/api/v1/notifications")).json() == []
    assert (await stranger.send("DELETE", f"/api/v1/watchlists/{wid}")).status_code in {403, 404}
