# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Pydantic models that cross the accounts boundary."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from atlas_core.accounts.policy import Permission, Role

InvitableRole = Literal["admin", "analyst", "viewer"]
ApiKeyScope = Literal["read", "mcp"]


class _Out(BaseModel):
    model_config = ConfigDict(frozen=True)


class UserOut(_Out):
    id: UUID
    email: str
    name: str
    avatar_url: str | None
    is_operator: bool


class OrganizationOut(_Out):
    id: UUID
    name: str
    primary_domain: str | None
    auto_join_domain: bool


class MembershipSummary(_Out):
    org_id: UUID
    org_name: str
    role: Role


class MeOut(_Out):
    user: UserOut
    organization: OrganizationOut
    role: Role
    permissions: list[Permission]
    memberships: list[MembershipSummary]


class MemberOut(_Out):
    user_id: UUID
    email: str
    name: str
    avatar_url: str | None
    role: Role
    joined_at: datetime


class InvitationOut(_Out):
    id: UUID
    email: str
    role: Role
    created_at: datetime
    expires_at: datetime


class ApiKeyOut(_Out):
    id: UUID
    name: str
    prefix: str
    scopes: list[str]
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(_Out):
    key: ApiKeyOut
    secret: str = Field(description="Shown once. Store it now; ATLAS keeps only a hash.")


class OrganizationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    auto_join_domain: bool | None = None


class RoleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Role


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    role: InvitableRole = "analyst"


class ApiKeyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    scopes: list[ApiKeyScope] = Field(default=["read"], min_length=1)
