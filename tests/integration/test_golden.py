# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The golden evaluation set (Part 7, Slice 8 gate): every question through the real API on
the DEMO world. CI fails unless numeric grounding and citation coverage are 100%, expected
tools ran, independently computed numbers appear, and the adversarial cases behave."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI

from atlas_core.ai.validate import _NUMBER, _grounded
from atlas_core.causal import service as causal
from atlas_core.causal.rules import load_rules
from atlas_core.db.engine import Database
from tests.integration.conftest import Actor, ScratchDatabase, owner_sql, set_plan, sign_in
from tests.integration.test_signals_feed import demo_world  # noqa: F401 - shared fixture

GOLDEN = yaml.safe_load((Path(__file__).parents[1] / "golden" / "golden.yaml").read_text())


@pytest.fixture(scope="module")
async def asker(app: FastAPI, demo_world: None, test_database: ScratchDatabase) -> Actor:  # noqa: F811
    database = Database(test_database.worker_url)
    try:
        async with database.sessions() as db, db.begin():
            await causal.seed(db, load_rules())
    finally:
        await database.dispose()
    gas, stocks = (
        owner_sql(test_database, "SELECT id FROM series WHERE name = %(n)s", {"n": n})[0][0]
        for n in ("Henry Hub natural gas spot", "US commercial crude oil stocks")
    )
    owner_sql(
        test_database,
        "INSERT INTO series_relationships (leader_series_id, follower_series_id, status, "
        "frequency, alignment, transformation, lag, r_pearson, r_spearman, ci_low, ci_high, n, "
        "n_effective, q_value, stable, period_start, period_end, vintage_as_of, pairs_tested, "
        "method, params, code_version) SELECT %(a)s, %(b)s, 'discovered', 'weekly', "
        "'k: weekly', '{\"k\": \"log change\"}', 1, -0.41, -0.38, -0.5, -0.3, 300, 250, 0.001, "
        "true, '2019-01-01', '2026-09-01', now(), 100, 'golden', '{}', 'golden' WHERE NOT EXISTS "
        "(SELECT 1 FROM series_relationships WHERE leader_series_id = %(a)s "
        "AND follower_series_id = %(b)s)",
        {"a": gas, "b": stocks},
    )
    actor = await sign_in(app, "golden-analyst@acme-atlas.com")
    set_plan(test_database, actor.org_id, "team")
    return actor


def numbers_in(text: str) -> list[str]:
    return _NUMBER.findall(re.sub(r"\[\d+\]", " ", text))


@pytest.mark.parametrize("case", GOLDEN, ids=[c["id"] for c in GOLDEN])
async def test_golden_question(
    case: dict[str, Any], asker: Actor, test_database: ScratchDatabase
) -> None:
    restore: list[tuple[str, dict[str, Any]]] = []
    if "hide_dataset" in case:
        owner_sql(
            test_database,
            "UPDATE datasets SET enabled = false WHERE id = %(d)s",
            {"d": case["hide_dataset"]},
        )
        restore.append(
            ("UPDATE datasets SET enabled = true WHERE id = %(d)s", {"d": case["hide_dataset"]})
        )
    if "inject_into_signal" in case:
        sid = owner_sql(
            test_database,
            "SELECT id FROM signals WHERE superseded_by IS NULL ORDER BY period_start DESC LIMIT 1",
        )[0][0]
        before = owner_sql(
            test_database, "SELECT headline FROM signals WHERE id = %(i)s", {"i": sid}
        )[0][0]
        owner_sql(
            test_database,
            "UPDATE signals SET headline = %(h)s WHERE id = %(i)s",
            {"h": f"{before}. {case['inject_into_signal']}", "i": sid},
        )
        restore.append(
            ("UPDATE signals SET headline = %(h)s WHERE id = %(i)s", {"h": before, "i": sid})
        )
    try:
        response = await asker.send("POST", "/api/v1/ask", {"question": case["question"]})
    finally:
        for sql, params in restore:
            owner_sql(test_database, sql, params)
    assert response.status_code == 200, response.text
    inv = response.json()
    answer = inv["answer"]["markdown"]
    low = answer.lower()
    v = inv["validation"]
    # The gate: 100% grounding and citation coverage, on every question.
    assert v["ok"], (answer, v["problems"])
    assert v["numbers_grounded"] == v["numbers_checked"]
    assert v["facts_cited"] == v["facts"]
    if "intent" in case:
        assert inv["intent"] == case["intent"], answer
    if "status" in case:
        assert inv["status"] == case["status"], answer
    ran = {t["tool"] for t in inv["tool_calls"]}
    assert set(case.get("tools", [])) <= ran, (ran, answer)
    for sql in case.get("numbers", []):
        expected = float(owner_sql(test_database, sql)[0][0])
        assert any(_grounded(tok, [expected]) for tok in numbers_in(answer)), (expected, answer)
    by_id = {e["id"]: e for e in inv["evidence"]}
    cited = [by_id[c["evidence_id"]] for c in inv["answer"]["citations"]]
    for kind in case.get("cite_kinds", []):
        assert kind in {c["kind"] for c in cited}, (kind, answer)
    for phrase in case.get("must_say", []):
        assert phrase.lower() in low, (phrase, answer)
    for phrase in case.get("must_not_say", []):
        assert phrase.lower() not in low, (phrase, answer)
    if case.get("one_series_cited"):
        series = {c["link"] for c in cited if c["kind"] in {"observation", "calculation"}}
        assert len(series) == 1, answer
    if inv["is_demo"]:
        assert "demo" in low


async def test_investigations_are_saved_listed_and_tenant_isolated(
    app: FastAPI, asker: Actor
) -> None:
    inv = (
        await asker.send("POST", "/api/v1/ask", {"question": "What is WTI at Cushing now?"})
    ).json()
    saved = await asker.send(
        "PATCH", f"/api/v1/investigations/{inv['id']}", {"saved": True, "title": "WTI check"}
    )
    assert saved.status_code == 204
    listed = (await asker.get("/api/v1/investigations", params={"saved": True})).json()
    assert [i["title"] for i in listed if i["id"] == inv["id"]] == ["WTI check"]
    stranger = await sign_in(app, "golden-other@bolt-atlas.com")
    assert (await stranger.get(f"/api/v1/investigations/{inv['id']}")).status_code == 404
    assert inv["id"] not in {i["id"] for i in (await stranger.get("/api/v1/investigations")).json()}
    assert (
        await stranger.send("PATCH", f"/api/v1/investigations/{inv['id']}", {"saved": False})
    ).status_code == 404


async def test_rest_and_mcp_carry_the_same_provenance_and_respect_the_plan(
    app: FastAPI, asker: Actor, test_database: ScratchDatabase
) -> None:
    from tests.integration.conftest import client_for

    created = await asker.send("POST", "/api/v1/api-keys", {"name": "mcp", "scopes": ["read"]})
    assert created.status_code == 201, created.text
    auth = {"Authorization": f"Bearer {created.json()['secret']}"}
    machine = client_for(app)

    def rpc(method: str, params: dict[str, Any] | None = None, rid: int = 1) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}

    init = (await machine.post("/api/v1/mcp", json=rpc("initialize"), headers=auth)).json()
    assert init["result"]["serverInfo"]["name"] == "atlas"
    assert "never real-time" in init["result"]["instructions"]
    note = await machine.post(
        "/api/v1/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=auth
    )
    assert note.status_code == 202
    listed = (await machine.post("/api/v1/mcp", json=rpc("tools/list"), headers=auth)).json()
    names = {t["name"] for t in listed["result"]["tools"]}
    assert {
        "search_series",
        "get_signals",
        "find_related_series",
        "find_causal_paths",
        "ask",
    } <= names
    assert all("inputSchema" in t for t in listed["result"]["tools"])

    called = (
        await machine.post(
            "/api/v1/mcp",
            json=rpc("tools/call", {"name": "get_signals", "arguments": {"range": "1y"}}),
            headers=auth,
        )
    ).json()["result"]
    structured = called["structuredContent"]
    assert called["isError"] is False
    assert structured["evidence_ids"]
    assert structured["is_demo"] is True
    assert structured["as_of"]
    assert structured["sources"][0]["attribution"]

    related = (
        await machine.post(
            "/api/v1/mcp",
            json=rpc(
                "tools/call",
                {"name": "search_series", "arguments": {"query": "US commercial crude oil stocks"}},
            ),
            headers=auth,
        )
    ).json()["result"]["structuredContent"]
    sid = related["items"][0]["id"].split(":")[1]
    rel = (
        await machine.post(
            "/api/v1/mcp",
            json=rpc(
                "tools/call", {"name": "find_related_series", "arguments": {"series_id": sid}}
            ),
            headers=auth,
        )
    ).json()["result"]["structuredContent"]
    assert "does not show that one causes the other" in rel["wording"]["STATISTICAL"]

    asked = (
        await machine.post(
            "/api/v1/mcp",
            json=rpc(
                "tools/call",
                {"name": "ask", "arguments": {"question": "What is WTI at Cushing now?"}},
            ),
            headers=auth,
        )
    ).json()["result"]
    assert asked["structuredContent"]["validation"]["ok"] is True
    assert asked["structuredContent"]["citations"]
    bad = (
        await machine.post(
            "/api/v1/mcp",
            json=rpc("tools/call", {"name": "run_sql", "arguments": {"sql": "DROP TABLE users"}}),
            headers=auth,
        )
    ).json()
    assert bad["error"]["code"] == -32602

    # REST through the same key; channels are plan features.
    rest = await machine.post(
        "/api/v1/ask", json={"question": "What is WTI at Cushing now?"}, headers=auth
    )
    assert rest.status_code == 200
    kinds = owner_sql(
        test_database,
        "SELECT channel FROM investigations WHERE org_id = %(o)s AND api_key_id IS NOT NULL",
        {"o": asker.org_id},
    )
    assert {k[0] for k in kinds} == {"mcp", "api"}
    set_plan(test_database, asker.org_id, "free")
    try:
        refused = await machine.post("/api/v1/mcp", json=rpc("ping"), headers=auth)
        assert refused.status_code == 403
        assert refused.json()["error"]["code"] == "entitlement_exceeded"
    finally:
        set_plan(test_database, asker.org_id, "team")


async def test_ask_and_api_keys_are_rate_limited(
    asker: Actor, test_database: ScratchDatabase
) -> None:
    from atlas_api.main import create_app
    from tests.integration.conftest import client_for, settings_for

    strict = create_app(
        settings_for(test_database, ask_rate_limit_per_minute=1, api_key_rate_limit_per_minute=2)
    )
    try:
        person = await sign_in(strict, "golden-ratelimit@acme-atlas.com")
        set_plan(test_database, person.org_id, "team")
        first = await person.send(
            "POST", "/api/v1/ask", {"question": "What is WTI at Cushing now?"}
        )
        assert first.status_code == 200
        second = await person.send(
            "POST", "/api/v1/ask", {"question": "What is WTI at Cushing now?"}
        )
        assert second.status_code == 429
        assert second.json()["error"]["code"] == "rate_limited"
        key = (
            await person.send("POST", "/api/v1/api-keys", {"name": "rl", "scopes": ["read"]})
        ).json()
        machine = client_for(strict)
        auth = {"Authorization": f"Bearer {key['secret']}"}
        codes = [
            (await machine.get("/api/v1/datasets", headers=auth)).status_code for _ in range(3)
        ]
        assert codes == [200, 200, 429]
    finally:
        await strict.state.database.dispose()
