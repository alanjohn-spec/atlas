# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Every role against every endpoint (Part 3). The rows come from tests/route_matrix.py,
which the gate test keeps in lock-step with the app's real routes."""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import FastAPI

from atlas_core.accounts.policy import Permission, Role, role_allows
from tests.integration.conftest import Actor, ScratchDatabase, set_plan, sign_in
from tests.route_matrix import CASES, Case

PERMISSION_CASES = [c for c in CASES if isinstance(c.access, Permission)]
_actors: dict[Role, Actor] = {}


async def actor_for(app: FastAPI, db: ScratchDatabase, role: Role) -> Actor:
    """One shared team-plan org with one person in each role."""
    if not _actors:
        tag = uuid4().hex[:8]
        owner = await sign_in(app, f"owner-{tag}@roles-atlas.com")
        set_plan(db, owner.org_id, "team")
        _actors[Role.OWNER] = owner
        for r in (Role.ADMIN, Role.ANALYST, Role.VIEWER):
            email = f"{r.value}-{tag}@roles-atlas.com"
            invited = await owner.send(
                "POST",
                "/api/v1/organizations/current/invitations",
                {"email": email, "role": r.value},
            )
            assert invited.status_code == 201, invited.text
            member = await sign_in(app, email)
            assert member.org_id == owner.org_id
            assert member.me["role"] == r.value
            _actors[r] = member
    return _actors[role]


@pytest.mark.parametrize("role", list(Role), ids=lambda r: r.value)
@pytest.mark.parametrize("case", PERMISSION_CASES, ids=lambda c: f"{c.method} {c.path}")
async def test_role_against_endpoint(
    app: FastAPI, test_database: ScratchDatabase, role: Role, case: Case
) -> None:
    actor = await actor_for(app, test_database, role)
    assert isinstance(case.access, Permission)
    body = dict(case.body) if case.body else None
    if body and "email" in body:
        body["email"] = f"{role.value}-{uuid4().hex[:6]}-{body['email']}"
    response = await actor.send(case.method, case.url(), body)
    if role_allows(role, case.access):
        assert response.status_code not in (401, 403), response.text
    else:
        assert response.status_code == 403, response.text
        assert response.json()["error"]["code"] == "permission_denied"


async def test_signed_out_requests_are_rejected(app: FastAPI) -> None:
    from tests.integration.conftest import client_for

    anonymous = client_for(app)
    for case in CASES:
        if case.access in ("public",):
            continue
        response = await anonymous.request(case.method, case.url(), json=case.body)
        assert response.status_code == 401, f"{case.method} {case.path}: {response.status_code}"


OPERATOR_CASES = [c for c in CASES if c.access == "operator"]


@pytest.mark.parametrize("case", OPERATOR_CASES, ids=lambda c: f"{c.method} {c.path}")
async def test_operator_routes_refuse_every_org_role(
    app: FastAPI, test_database: ScratchDatabase, case: Case
) -> None:
    """Platform administration is never granted by an organization role (ADR-0007)."""
    owner = await actor_for(app, test_database, Role.OWNER)
    refused = await owner.send(case.method, case.url(), case.body)
    assert refused.status_code == 403, refused.text
    ops = await sign_in(app, "ops@acme-atlas.com")
    allowed = await ops.send(case.method, case.url(), case.body)
    assert allowed.status_code not in (401, 403), allowed.text
