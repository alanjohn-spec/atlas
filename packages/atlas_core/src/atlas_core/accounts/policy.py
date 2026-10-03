# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The one place permission decisions are made (Part 3).

Organization roles are cumulative: viewer < analyst < admin < owner. Each permission
names the lowest role that holds it. API keys hold only the permissions listed in
`API_KEY_PERMISSIONS`, whatever their organization's roles. Platform administration
(`/admin`) is gated by `is_operator`, never by an org role (ADR-0007).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from atlas_core.db.tenant import TenantContext


class Role(StrEnum):
    VIEWER = "viewer"
    ANALYST = "analyst"
    ADMIN = "admin"
    OWNER = "owner"

    @property
    def rank(self) -> int:
        return _RANK[self]


_RANK = {Role.VIEWER: 0, Role.ANALYST: 1, Role.ADMIN: 2, Role.OWNER: 3}


class Permission(StrEnum):
    ORG_READ = "org:read"
    ORG_MANAGE = "org:manage"
    MEMBERS_READ = "members:read"
    MEMBERS_MANAGE = "members:manage"
    INVITATIONS_MANAGE = "invitations:manage"
    API_KEYS_MANAGE = "api_keys:manage"
    USAGE_READ = "usage:read"
    AUDIT_READ = "audit:read"
    DATA_READ = "data:read"
    WATCHLISTS_MANAGE = "watchlists:manage"


MIN_ROLE: dict[Permission, Role] = {
    Permission.ORG_READ: Role.VIEWER,
    Permission.DATA_READ: Role.VIEWER,
    Permission.WATCHLISTS_MANAGE: Role.ANALYST,
    Permission.MEMBERS_READ: Role.VIEWER,
    Permission.MEMBERS_MANAGE: Role.ADMIN,
    Permission.INVITATIONS_MANAGE: Role.ADMIN,
    Permission.API_KEYS_MANAGE: Role.ADMIN,
    Permission.USAGE_READ: Role.ADMIN,
    Permission.AUDIT_READ: Role.ADMIN,
    Permission.ORG_MANAGE: Role.OWNER,
}

# Machine credentials reach data, never account administration.
API_KEY_PERMISSIONS: frozenset[Permission] = frozenset({Permission.ORG_READ, Permission.DATA_READ})


@dataclass(frozen=True, slots=True)
class Principal:
    """Who is calling, in which organization, with what role."""

    org_id: UUID
    role: Role
    user_id: UUID | None = None
    api_key_id: UUID | None = None
    is_operator: bool = False

    @property
    def tenant(self) -> TenantContext:
        return TenantContext(org_id=self.org_id, user_id=self.user_id)

    @property
    def is_api_key(self) -> bool:
        return self.api_key_id is not None


def role_allows(role: Role, permission: Permission) -> bool:
    return role.rank >= MIN_ROLE[permission].rank


def allows(principal: Principal, permission: Permission) -> bool:
    if principal.is_api_key:
        return permission in API_KEY_PERMISSIONS
    return role_allows(principal.role, permission)


def permissions_for(principal: Principal) -> list[Permission]:
    return [p for p in Permission if allows(principal, p)]


def may_assign_role(actor: Role, current: Role | None, new: Role) -> bool:
    """Only owners may create, grant or take away the owner role."""
    if Role.OWNER in (new, current):
        return actor is Role.OWNER
    return actor.rank >= Role.ADMIN.rank
