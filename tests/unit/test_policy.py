# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
from __future__ import annotations

from uuid import uuid4

import pytest

from atlas_core.accounts.policy import (
    MIN_ROLE,
    Permission,
    Principal,
    Role,
    allows,
    may_assign_role,
    role_allows,
)


def test_every_permission_has_a_minimum_role() -> None:
    assert set(MIN_ROLE) == set(Permission)


@pytest.mark.parametrize("permission", list(Permission))
def test_roles_are_cumulative(permission: Permission) -> None:
    held = [role_allows(r, permission) for r in (Role.VIEWER, Role.ANALYST, Role.ADMIN, Role.OWNER)]
    assert held == sorted(held), "a higher role must never hold less than a lower one"
    assert role_allows(Role.OWNER, permission)


def test_viewer_cannot_manage_and_admin_cannot_rename_org() -> None:
    assert not role_allows(Role.VIEWER, Permission.MEMBERS_MANAGE)
    assert role_allows(Role.ADMIN, Permission.MEMBERS_MANAGE)
    assert not role_allows(Role.ADMIN, Permission.ORG_MANAGE)


def test_api_keys_never_reach_account_administration() -> None:
    key = Principal(org_id=uuid4(), role=Role.OWNER, api_key_id=uuid4())
    assert allows(key, Permission.ORG_READ)
    for p in Permission:
        if p is not Permission.ORG_READ:
            assert not allows(key, p), p


@pytest.mark.parametrize(
    ("actor", "current", "new", "ok"),
    [
        (Role.ADMIN, Role.VIEWER, Role.ANALYST, True),
        (Role.ADMIN, Role.VIEWER, Role.OWNER, False),
        (Role.ADMIN, Role.OWNER, Role.ADMIN, False),
        (Role.OWNER, Role.ADMIN, Role.OWNER, True),
        (Role.ANALYST, Role.VIEWER, Role.ANALYST, False),
    ],
)
def test_only_owners_touch_the_owner_role(actor: Role, current: Role, new: Role, ok: bool) -> None:
    assert may_assign_role(actor, current, new) is ok
