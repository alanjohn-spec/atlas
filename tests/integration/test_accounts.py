# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Sign-in, organizations, invitations, API keys, sessions, CSRF and the audit log."""

from __future__ import annotations

from uuid import uuid4

import psycopg
import pytest
from fastapi import FastAPI

from tests.integration.conftest import (
    ScratchDatabase,
    client_for,
    owner_sql,
    set_plan,
    sign_in,
)


def fresh(domain: str = "acme-atlas.com") -> str:
    return f"u{uuid4().hex[:10]}@{domain}"


async def test_first_sign_in_creates_an_org_with_the_user_as_owner(app: FastAPI) -> None:
    actor = await sign_in(app, fresh(), "Pat Lee")
    assert actor.me["role"] == "owner"
    assert actor.me["organization"]["name"] == "Acme Atlas"  # from the company domain
    assert actor.me["organization"]["primary_domain"] == "acme-atlas.com"
    assert "org:manage" in actor.me["permissions"]
    plan = (await actor.get("/api/v1/entitlements")).json()
    assert plan["plan_id"] == "free"
    assert plan["entitlements"]["api_access"] is False


async def test_second_sign_in_reuses_user_and_org(app: FastAPI) -> None:
    email = fresh()
    first = await sign_in(app, email)
    again = await sign_in(app, email)
    assert (first.user_id, first.org_id) == (again.user_id, again.org_id)


async def test_not_allowlisted_and_not_invited_sees_request_access(
    app: FastAPI, test_database: ScratchDatabase
) -> None:
    client = client_for(app)
    email = fresh("outsider-atlas.com")
    response = await client.post("/api/v1/auth/dev-login", json={"email": email})
    assert response.json() == {"redirect": "/request-access"}
    assert "atlas_session" not in response.cookies
    assert (await client.get("/api/v1/me")).status_code == 401
    assert not owner_sql(test_database, "SELECT 1 FROM users WHERE email = %(e)s", {"e": email})
    denied = owner_sql(
        test_database,
        "SELECT 1 FROM audit_log "
        "WHERE action = 'auth.sign_in_denied' AND metadata->>'email' = %(e)s",
        {"e": email},
    )
    assert denied


async def test_invited_outsider_joins_the_inviting_org(app: FastAPI) -> None:
    owner = await sign_in(app, fresh())
    invitee = fresh("outsider-atlas.com")  # not allowlisted, but invited
    r = await owner.send(
        "POST", "/api/v1/organizations/current/invitations", {"email": invitee, "role": "analyst"}
    )
    assert r.status_code == 201, r.text
    joined = await sign_in(app, invitee)
    assert joined.org_id == owner.org_id
    assert joined.me["role"] == "analyst"
    pending = (await owner.get("/api/v1/organizations/current/invitations")).json()
    assert invitee not in [i["email"] for i in pending]


async def test_seat_limit_counts_members_and_pending_invites(app: FastAPI) -> None:
    owner = await sign_in(app, fresh())  # free plan: 3 seats
    url = "/api/v1/organizations/current/invitations"
    for _ in range(2):
        assert (await owner.send("POST", url, {"email": fresh()})).status_code == 201
    over = await owner.send("POST", url, {"email": fresh()})
    assert over.status_code == 403
    assert over.json()["error"]["code"] == "entitlement_exceeded"


async def test_api_keys_need_the_plan_and_are_shown_once(
    app: FastAPI, test_database: ScratchDatabase
) -> None:
    owner = await sign_in(app, fresh())
    blocked = await owner.send("POST", "/api/v1/api-keys", {"name": "ci"})
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "entitlement_exceeded"

    set_plan(test_database, owner.org_id, "team")
    created = await owner.send("POST", "/api/v1/api-keys", {"name": "ci", "scopes": ["read"]})
    assert created.status_code == 201, created.text
    secret = created.json()["secret"]
    key_id = created.json()["key"]["id"]
    listed = (await owner.get("/api/v1/api-keys")).json()
    assert secret not in str(listed)
    assert secret.startswith(listed[0]["prefix"] + "_")
    stored = owner_sql(
        test_database, "SELECT key_hash FROM api_keys WHERE id = %(i)s", {"i": key_id}
    )
    assert secret.encode() not in bytes(stored[0][0])

    machine = client_for(app)
    auth = {"Authorization": f"Bearer {secret}"}
    org = await machine.get("/api/v1/organizations/current", headers=auth)
    assert org.status_code == 200
    assert org.json()["id"] == str(owner.org_id)
    # Machine credentials never reach account administration or session endpoints.
    assert (await machine.get("/api/v1/api-keys", headers=auth)).status_code == 403
    assert (await machine.get("/api/v1/me", headers=auth)).status_code == 403
    usage = (await owner.get("/api/v1/usage")).json()
    assert {line["kind"]: line["used"] for line in usage["lines"]}["api_call"] >= 1

    assert (await owner.send("DELETE", f"/api/v1/api-keys/{key_id}")).status_code == 204
    revoked = await machine.get("/api/v1/organizations/current", headers=auth)
    assert revoked.status_code == 401


async def test_state_changes_need_the_csrf_token(app: FastAPI) -> None:
    owner = await sign_in(app, fresh())
    url = "/api/v1/organizations/current"
    missing = await owner.client.patch(url, json={"name": "No token"})
    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "csrf"
    forged = await owner.client.patch(
        url, json={"name": "Forged"}, headers={"x-csrf-token": "0" * 64}
    )
    assert forged.status_code == 403
    ok = await owner.send("PATCH", url, {"name": "With token"})
    assert ok.status_code == 200
    assert ok.json()["name"] == "With token"


async def test_session_cookie_flags(app: FastAPI) -> None:
    client = client_for(app)
    response = await client.post("/api/v1/auth/dev-login", json={"email": fresh()})
    cookies = response.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("atlas_session="))
    csrf = next(c for c in cookies if c.startswith("atlas_csrf="))
    for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
        assert flag.lower() in session.lower()
    assert "httponly" not in csrf.lower()  # the browser must read it to echo it back


async def test_logout_revokes_the_session(app: FastAPI) -> None:
    actor = await sign_in(app, fresh())
    stolen = actor.client.cookies.get("atlas_session")
    assert (await actor.send("POST", "/api/v1/auth/logout")).status_code == 204
    replay = client_for(app)
    replay.cookies.set("atlas_session", stolen or "", domain="testserver")
    assert (await replay.get("/api/v1/me")).status_code == 401


async def test_role_changes_and_last_owner_protection(app: FastAPI) -> None:
    owner = await sign_in(app, fresh())
    invitee = fresh()
    await owner.send(
        "POST", "/api/v1/organizations/current/invitations", {"email": invitee, "role": "admin"}
    )
    admin = await sign_in(app, invitee)
    members = "/api/v1/organizations/current/members"

    promote = await admin.send("PATCH", f"{members}/{admin.user_id}", {"role": "owner"})
    assert promote.status_code == 403  # admins cannot mint owners
    demote_owner = await admin.send("PATCH", f"{members}/{owner.user_id}", {"role": "viewer"})
    assert demote_owner.status_code == 403
    last = await owner.send("PATCH", f"{members}/{owner.user_id}", {"role": "admin"})
    assert last.status_code == 409
    assert (await owner.send("DELETE", f"{members}/{owner.user_id}")).status_code == 409

    ok = await owner.send("PATCH", f"{members}/{admin.user_id}", {"role": "viewer"})
    assert ok.status_code == 200
    assert ok.json()["role"] == "viewer"
    log = (await owner.get("/api/v1/audit-log")).json()["items"]
    assert any(e["action"] == "member.role_changed" for e in log)


async def test_switching_organization(app: FastAPI) -> None:
    a = await sign_in(app, fresh())
    b_owner = await sign_in(app, fresh("bolt-atlas.com"))
    await b_owner.send(
        "POST", "/api/v1/organizations/current/invitations", {"email": a.email, "role": "viewer"}
    )
    a = await sign_in(app, a.email)  # accepts the invitation on next sign-in
    assert {m["org_id"] for m in a.me["memberships"]} == {str(a.org_id), str(b_owner.org_id)}
    switched = await a.send(
        "POST", "/api/v1/me/active-organization", {"org_id": str(b_owner.org_id)}
    )
    assert switched.status_code == 200
    assert switched.json()["role"] == "viewer"
    await a.refresh()
    assert a.org_id == b_owner.org_id
    stranger = await sign_in(app, fresh("core-atlas.com"))
    nope = await a.send("POST", "/api/v1/me/active-organization", {"org_id": str(stranger.org_id)})
    assert nope.status_code == 404


async def test_audit_log_is_append_only_even_for_the_owner_role(
    test_database: ScratchDatabase,
) -> None:
    owner_sql(test_database, "INSERT INTO audit_log (action) VALUES ('test.append_only')")
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        owner_sql(test_database, "UPDATE audit_log SET action = 'tampered'")
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        owner_sql(test_database, "DELETE FROM audit_log")


async def test_operator_flag_comes_from_config(app: FastAPI) -> None:
    ops = await sign_in(app, "ops@acme-atlas.com")
    regular = await sign_in(app, fresh())
    assert ops.me["user"]["is_operator"] is True
    assert regular.me["user"]["is_operator"] is False


async def test_health_ready_and_headers(app: FastAPI) -> None:
    client = client_for(app)
    ready = await client.get("/api/v1/ready")
    assert ready.status_code == 200
    assert ready.json()["migration"] is not None
    assert ready.headers["x-content-type-options"] == "nosniff"
    assert ready.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in ready.headers["content-security-policy"]
    missing = await client.get("/api/v1/nope")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


async def test_local_http_drops_the_secure_flag_but_nothing_else(
    test_database: ScratchDatabase,
) -> None:
    from atlas_api.main import create_app
    from tests.integration.conftest import settings_for

    app = create_app(settings_for(test_database, public_origin="http://localhost:3100"))
    client = client_for(app)
    response = await client.post("/api/v1/auth/dev-login", json={"email": fresh()})
    session = next(
        c for c in response.headers.get_list("set-cookie") if c.startswith("atlas_session=")
    )
    assert "secure" not in session.lower()  # Safari rejects Secure cookies on http://localhost
    assert "httponly" in session.lower()
    assert "samesite=lax" in session.lower()
    await app.state.database.dispose()


async def test_sign_in_is_rate_limited_per_address(test_database: ScratchDatabase) -> None:
    import httpx

    from atlas_api.main import create_app
    from tests.integration.conftest import settings_for

    strict = create_app(settings_for(test_database, auth_rate_limit_per_minute=2))
    try:
        # Its own address (TEST-NET-2), so other tests' sign-ins do not share the counter.
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=strict, client=("198.51.100.77", 50000)),
            base_url="https://testserver",
        )
        body = {"email": "rate-limit@acme-atlas.com", "name": ""}
        codes = [
            (await client.post("/api/v1/auth/dev-login", json=body)).status_code for _ in range(3)
        ]
        assert codes[:2] == [200, 200]
        assert codes[2] == 429
    finally:
        await strict.state.database.dispose()
