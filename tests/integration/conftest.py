# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Integration tier (ADR-0005): a fresh PostGIS database per session, migrated to head,
with the app connected as the non-owner atlas_app role so row-level security is real."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from pydantic import SecretStr

from atlas_api.main import create_app
from atlas_core.config import Settings

ROOT = Path(__file__).resolve().parents[2]
ADMIN_URL = os.environ.get(
    "ATLAS_TEST_ADMIN_URL", "postgresql://atlas_owner:atlas_owner_local@localhost:5434/postgres"
)
APP_PASSWORD = "atlas_app_local"
WORKER_PASSWORD = "atlas_worker_local"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "tests/integration" in str(item.path):
            item.add_marker(pytest.mark.integration)


@dataclass(frozen=True)
class ScratchDatabase:
    owner_url: str  # psycopg URL, superuser/owner — bypasses RLS; test setup only
    app_url: str  # asyncpg URL as atlas_app
    worker_url: str  # asyncpg URL as atlas_worker (writes global data)


@pytest.fixture(scope="session")
def test_database() -> Iterator[ScratchDatabase]:
    name = f"atlas_test_{os.getpid()}"
    try:
        admin = psycopg.connect(ADMIN_URL, autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - environment problem
        pytest.fail(f"Integration tests need PostGIS: run 'make db' ({exc})")
    with admin:
        exists = admin.execute("SELECT 1 FROM pg_roles WHERE rolname = 'atlas_app'").fetchone()
        if not exists:
            admin.execute(f"CREATE ROLE atlas_app LOGIN PASSWORD '{APP_PASSWORD}' NOBYPASSRLS")
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.execute(f'CREATE DATABASE "{name}"')
    base = ADMIN_URL.rsplit("/", 1)[0]
    owner_url = f"{base}/{name}"
    cfg = Config(str(ROOT / "apps/api/alembic.ini"))
    cfg.attributes["url"] = owner_url.replace("postgresql://", "postgresql+psycopg://", 1)
    command.upgrade(cfg, "head")
    host = base.split("@", 1)[1]
    yield ScratchDatabase(
        owner_url=owner_url,
        app_url=f"postgresql+asyncpg://atlas_app:{APP_PASSWORD}@{host}/{name}",
        worker_url=f"postgresql+asyncpg://atlas_worker:{WORKER_PASSWORD}@{host}/{name}",
    )
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def owner_sql(db: ScratchDatabase, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
    """Run SQL as the owner (bypasses RLS) — for arranging state and inspecting it."""
    with psycopg.connect(db.owner_url, autocommit=True) as conn:
        cur = conn.execute(sql, params or {})
        return cur.fetchall() if cur.description else []


def settings_for(db: ScratchDatabase, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "env": "local",
        "public_origin": "https://testserver",
        "database_url": db.app_url,
        "dev_login": True,
        "allowlist": "@acme-atlas.com,@bolt-atlas.com,@core-atlas.com,@roles-atlas.com",
        "operators": "ops@acme-atlas.com",
        "session_secret": SecretStr("integration-test-secret-" + "x" * 20),
        "auth_rate_limit_per_minute": 10_000,
        "api_key_rate_limit_per_minute": 10_000,
        "ask_rate_limit_per_minute": 10_000,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture(scope="session")
async def app(test_database: ScratchDatabase) -> AsyncIterator[FastAPI]:
    application = create_app(settings_for(test_database))
    yield application
    await application.state.database.dispose()


@dataclass
class Actor:
    """A browser-like client for one signed-in person."""

    client: httpx.AsyncClient
    email: str
    me: dict[str, Any] = field(default_factory=dict)

    @property
    def user_id(self) -> UUID:
        return UUID(self.me["user"]["id"])

    @property
    def org_id(self) -> UUID:
        return UUID(self.me["organization"]["id"])

    def _headers(self) -> dict[str, str]:
        return {"x-csrf-token": self.client.cookies.get("atlas_csrf") or ""}

    async def get(self, url: str, **kw: Any) -> httpx.Response:
        return await self.client.get(url, **kw)

    async def send(self, method: str, url: str, json: Any = None) -> httpx.Response:
        return await self.client.request(method, url, json=json, headers=self._headers())

    async def refresh(self) -> None:
        response = await self.get("/api/v1/me")
        assert response.status_code == 200, response.text
        self.me = response.json()


def client_for(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://testserver")


async def sign_in(app: FastAPI, email: str, name: str = "") -> Actor:
    client = client_for(app)
    response = await client.post("/api/v1/auth/dev-login", json={"email": email, "name": name})
    assert response.status_code == 200, response.text
    assert response.json()["redirect"] == "/overview", response.text
    actor = Actor(client=client, email=email)
    await actor.refresh()
    return actor


def set_plan(db: ScratchDatabase, org_id: UUID, plan: str) -> None:
    owner_sql(
        db,
        "UPDATE subscriptions SET plan_id = %(p)s WHERE org_id = %(o)s AND status = 'active'",
        {"p": plan, "o": str(org_id)},
    )
