# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Organization A cannot read or write organization B's data — through every endpoint,
and at the SQL layer with no WHERE clause (ADR-0006: enforced twice)."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from atlas_core.db.tenant import TenantContext, apply_rls
from tests.integration.conftest import Actor, ScratchDatabase, client_for, set_plan, sign_in


async def two_orgs(app: FastAPI, db: ScratchDatabase) -> tuple[Actor, Actor, dict[str, str]]:
    a = await sign_in(app, f"a-{uuid4().hex[:8]}@acme-atlas.com")
    b = await sign_in(app, f"b-{uuid4().hex[:8]}@bolt-atlas.com")
    for actor in (a, b):
        set_plan(db, actor.org_id, "team")
    invite = await a.send(
        "POST",
        "/api/v1/organizations/current/invitations",
        {"email": f"x{uuid4().hex[:6]}@acme-atlas.com"},
    )
    key = await a.send("POST", "/api/v1/api-keys", {"name": "a-key"})
    assert invite.status_code == 201
    assert key.status_code == 201
    return (
        a,
        b,
        {
            "invitation": invite.json()["id"],
            "key": key.json()["key"]["id"],
            "secret": key.json()["secret"],
            "a_owner": str(a.user_id),
        },
    )


async def test_org_b_cannot_see_or_touch_org_a_through_the_api(
    app: FastAPI, test_database: ScratchDatabase
) -> None:
    a, b, ids = await two_orgs(app, test_database)
    org = "/api/v1/organizations/current"

    assert (await b.get(org)).json()["id"] == str(b.org_id)
    assert ids["a_owner"] not in str((await b.get(f"{org}/members")).json())
    assert ids["invitation"] not in str((await b.get(f"{org}/invitations")).json())
    assert ids["key"] not in str((await b.get("/api/v1/api-keys")).json())
    b_audit = (await b.get("/api/v1/audit-log")).json()["items"]
    assert all(ids["key"] != e["target_id"] for e in b_audit)

    writes = [
        ("DELETE", f"{org}/invitations/{ids['invitation']}", None),
        ("DELETE", f"/api/v1/api-keys/{ids['key']}", None),
        ("PATCH", f"{org}/members/{ids['a_owner']}", {"role": "viewer"}),
        ("DELETE", f"{org}/members/{ids['a_owner']}", None),
        ("POST", "/api/v1/me/active-organization", {"org_id": str(a.org_id)}),
    ]
    for method, url, body in writes:
        response = await b.send(method, url, body)
        assert response.status_code == 404, f"{method} {url}: {response.status_code}"

    # Org A's data is untouched.
    assert ids["key"] in str((await a.get("/api/v1/api-keys")).json())
    assert ids["invitation"] in str((await a.get(f"{org}/invitations")).json())
    assert (await a.get(f"{org}/members")).json()[0]["role"] == "owner"


async def test_an_api_key_only_ever_sees_its_own_org(
    app: FastAPI, test_database: ScratchDatabase
) -> None:
    a, b, ids = await two_orgs(app, test_database)
    machine = client_for(app)
    org = await machine.get(
        "/api/v1/organizations/current", headers={"Authorization": f"Bearer {ids['secret']}"}
    )
    assert org.json()["id"] == str(a.org_id) != str(b.org_id)


async def _insert_key_as(conn: AsyncConnection, tenant: TenantContext, *, into_org: UUID) -> None:
    async with conn.begin():
        await apply_rls(conn, tenant)
        await conn.execute(
            text(
                "INSERT INTO api_keys (org_id, name, prefix, key_hash, scopes) "
                "VALUES (:o, 'x', 'p', '\\x00', '{read}')"
            ),
            {"o": into_org},
        )


async def test_rls_isolates_even_without_a_where_clause(
    app: FastAPI, test_database: ScratchDatabase
) -> None:
    a, b, _ids = await two_orgs(app, test_database)
    engine = create_async_engine(test_database.app_url)
    try:
        async with engine.connect() as conn, conn.begin():
            await apply_rls(conn, TenantContext(org_id=b.org_id, user_id=b.user_id))
            for table in ("api_keys", "invitations", "subscriptions", "usage_events", "audit_log"):
                orgs = (await conn.execute(text(f"SELECT DISTINCT org_id FROM {table}"))).scalars()  # noqa: S608
                assert set(orgs) <= {b.org_id}, table
            visible = (await conn.execute(text("SELECT id FROM organizations"))).scalars().all()
            assert a.org_id not in visible

        async with engine.connect() as conn:
            with pytest.raises(DBAPIError, match="row-level security"):
                await _insert_key_as(conn, TenantContext(b.org_id, b.user_id), into_org=a.org_id)

        async with engine.connect() as conn, conn.begin():
            # No tenant context at all: nothing org-scoped is visible.
            count = await conn.scalar(text("SELECT count(*) FROM api_keys"))
            assert count == 0
            gone = await conn.execute(text("DELETE FROM invitations"))
            assert gone.rowcount == 0
    finally:
        await engine.dispose()


async def test_append_only_tables_reject_updates_from_the_app_role(
    test_database: ScratchDatabase,
) -> None:
    engine = create_async_engine(test_database.app_url)
    try:
        for sql in ("UPDATE audit_log SET action = 'x'", "DELETE FROM usage_events"):
            async with engine.connect() as conn:
                with pytest.raises(DBAPIError, match="permission denied"):
                    async with conn.begin():
                        await conn.execute(text(sql))
    finally:
        await engine.dispose()
