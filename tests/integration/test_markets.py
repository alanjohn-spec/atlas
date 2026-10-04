# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Personal-use market data (migration 0013) on a fresh database: the real Yahoo adapter and
runner load two indices from synthetic chart payloads; only an operator's own browser session
sees them. Customers, API keys (even the operator's), the relationship scan and the signal
engine never do."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta

import httpx
import numpy as np
import pytest
from fastapi import FastAPI

from atlas_core.correlations.feasibility import load_series
from atlas_core.db.engine import Database
from atlas_core.ontology.reference import load
from atlas_core.ontology.units import registry
from atlas_core.pipelines.adapters.markets.yahoo import YahooChartAdapter
from atlas_core.pipelines.framework.dataset_config import CONFIG_DIR, load_config
from atlas_core.pipelines.framework.http import SourceHttp
from atlas_core.pipelines.framework.raw_store import LocalRawStore
from atlas_core.pipelines.framework.runner import Runner, RunStatus
from atlas_core.signals import service as signals
from tests.integration.conftest import (
    Actor,
    ScratchDatabase,
    client_for,
    owner_sql,
    set_plan,
    sign_in,
)
from tests.integration.test_signals_feed import END, demo_world

__all__ = ["demo_world"]  # the DEMO world (Henry Hub daily) is the series compared

HENRY_HUB = "Henry Hub natural gas spot"


def _chart(symbol: str, closes: dict[date, float]) -> bytes:
    days = sorted(closes)
    return json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "meta": {"symbol": symbol, "gmtoffset": 0},
                        "timestamp": [
                            int(datetime(d.year, d.month, d.day, 14, tzinfo=UTC).timestamp())
                            for d in days
                        ],
                        "indicators": {"quote": [{"close": [closes[d] for d in days]}]},
                    }
                ],
                "error": None,
            }
        }
    ).encode()


@pytest.fixture(scope="module")
async def markets_loaded(
    test_database: ScratchDatabase, demo_world: None, tmp_path_factory: pytest.TempPathFactory
) -> dict[str, str]:
    hh = {
        d: float(v)
        for d, v in owner_sql(
            test_database,
            "SELECT o.period_start, o.value FROM observations_current o JOIN series x "
            "ON x.id = o.series_id WHERE x.name = %(n)s AND o.value IS NOT NULL",
            {"n": HENRY_HUB},
        )
    }
    rng = np.random.default_rng(11)
    # "S&P 500" follows Henry Hub (plus noise); "Nifty 50" is independent.
    twin = {d: v * 50 * float(np.exp(rng.normal(0, 0.002))) for d, v in hh.items()}
    walk = np.exp(np.cumsum(rng.normal(0, 0.01, len(hh))))
    other = {d: 20000 * float(w) for d, w in zip(sorted(hh), walk, strict=True)}
    payloads = {"^GSPC": _chart("^GSPC", twin), "^NSEI": _chart("^NSEI", other)}

    full = load_config(CONFIG_DIR / "yahoo_world_indices.yaml")
    config = full.model_copy(
        update={"series": [s for s in full.series if s.source_key in payloads]}
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=payloads[request.url.path.rsplit("/", 1)[-1]])

    database = Database(test_database.worker_url)
    runner = Runner(
        database=database,
        store=LocalRawStore(tmp_path_factory.mktemp("raw-markets")),
        reference=load(),
        units=registry(),
        adapter_factory=lambda c: YahooChartAdapter(
            c, {}, SourceHttp(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        ),
        derivers=(signals.derive,),
    )
    report = await runner.run(config, end=END, start=min(hh) - timedelta(days=1))
    assert report.status in {RunStatus.SUCCEEDED, RunStatus.NO_CHANGE}, report.error
    await database.dispose()
    ids = dict(
        owner_sql(
            test_database,
            "SELECT source_key, id::text FROM series WHERE dataset_id = 'yahoo_world_indices'",
        )
    )
    assert set(ids) == {"^GSPC", "^NSEI"}
    ids["hh"] = owner_sql(
        test_database, "SELECT id::text FROM series WHERE name = %(n)s", {"n": HENRY_HUB}
    )[0][0]
    return ids


@pytest.fixture(scope="module")
async def operator(app: FastAPI, markets_loaded: dict[str, str]) -> Actor:
    return await sign_in(app, "ops@acme-atlas.com")


async def test_operator_session_sees_world_markets(
    operator: Actor, markets_loaded: dict[str, str]
) -> None:
    assert operator.me["user"]["is_operator"] is True
    response = await operator.get(f"/api/v1/series/{markets_loaded['hh']}/markets")
    assert response.status_code == 200, response.text
    body = response.json()
    data = body["data"]
    assert data["personal_use"] is True
    assert data["relationship_class"] == "STATISTICAL"
    assert data["compared"] == 2
    assert data["most"][0]["market"] == "S&P 500"
    assert data["most"][0]["clear"] is True
    assert data["most"][0]["r_pearson"] > 0.8
    assert {s["id"] for s in body["meta"]["sources"]} >= {"yahoo_finance"}
    index = await operator.get(f"/api/v1/series/{markets_loaded['^GSPC']}")
    assert index.status_code == 200


async def test_customers_never_see_personal_use_data(
    app: FastAPI, markets_loaded: dict[str, str]
) -> None:
    member = await sign_in(app, "markets-member@bolt-atlas.com")
    assert (await member.get(f"/api/v1/series/{markets_loaded['hh']}/markets")).status_code == 403
    assert (await member.get(f"/api/v1/series/{markets_loaded['^GSPC']}")).status_code == 404
    listed = (await member.get("/api/v1/series", params={"metric": "equity_index_level"})).json()
    assert listed["data"] == []
    datasets = {d["id"] for d in (await member.get("/api/v1/datasets")).json()}
    assert "yahoo_world_indices" not in datasets


async def test_api_keys_never_see_it_even_the_operators(
    app: FastAPI, test_database: ScratchDatabase, operator: Actor, markets_loaded: dict[str, str]
) -> None:
    set_plan(test_database, operator.org_id, "team")
    created = await operator.send("POST", "/api/v1/api-keys", {"name": "m", "scopes": ["read"]})
    assert created.status_code == 201, created.text
    auth = {"Authorization": f"Bearer {created.json()['secret']}"}
    machine = client_for(app)
    gspc = markets_loaded["^GSPC"]
    assert (await machine.get(f"/api/v1/series/{gspc}", headers=auth)).status_code == 404
    hh = markets_loaded["hh"]
    assert (await machine.get(f"/api/v1/series/{hh}/markets", headers=auth)).status_code == 403


async def test_scan_and_signals_leave_it_out(
    test_database: ScratchDatabase, markets_loaded: dict[str, str]
) -> None:
    flagged = owner_sql(
        test_database,
        "SELECT count(*) FROM signals s JOIN series x ON x.id = s.series_id "
        "WHERE x.dataset_id = 'yahoo_world_indices'",
    )
    assert flagged[0][0] == 0

    async def scanned() -> set[str]:
        database = Database(test_database.worker_url)
        try:
            async with database.sessions() as db, db.begin():
                infos, _ = await load_series(db, as_of=datetime.now(UTC))
        finally:
            await database.dispose()
        return {i.dataset_id for i in infos}

    # The scan skips DEMO, so in this database only the flag decides: off, the indices would
    # be scanned; on, they are not.
    flag = "UPDATE licence_records SET personal_use = %(p)s WHERE id = 'yahoo-personal-use'"
    owner_sql(test_database, flag, {"p": False})
    try:
        assert "yahoo_world_indices" in await scanned()
    finally:
        owner_sql(test_database, flag, {"p": True})
    assert "yahoo_world_indices" not in await scanned()


async def test_compare_rebases_and_respects_visibility(
    app: FastAPI, operator: Actor, markets_loaded: dict[str, str]
) -> None:
    """Compare reads through the same visibility as the series page: the operator may overlay a
    personal-use index on a commodity; a customer asking for that index gets a 404."""
    hh, gspc = markets_loaded["hh"], markets_loaded["^GSPC"]
    mine = await operator.get("/api/v1/compare", params={"ids": [hh, gspc]})
    assert mine.status_code == 200, mine.text
    data = mine.json()["data"]
    assert [s["status"] for s in data["series"]] == ["ok", "ok"]
    for s in data["series"]:
        assert s["points"][0]["index"] == pytest.approx(100.0)
        assert s["base_period"] >= data["start"]
        last = s["points"][-1]
        assert last["index"] == pytest.approx(last["value"] / s["base_value"] * 100)
    member = await sign_in(app, "compare-member@bolt-atlas.com")
    assert (await member.get("/api/v1/compare", params={"ids": [hh]})).status_code == 200
    hidden = await member.get("/api/v1/compare", params={"ids": [hh, gspc]})
    assert hidden.status_code == 404
    too_many = await member.get("/api/v1/compare", params={"ids": [hh] * 7})
    assert too_many.status_code == 422
