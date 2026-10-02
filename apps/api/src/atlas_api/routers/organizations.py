# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The current organization, its members and invitations."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response

from atlas_api.deps import DB, Meta, requires
from atlas_core.accounts import organizations
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.accounts.schemas import (
    InvitationCreate,
    InvitationOut,
    MemberOut,
    OrganizationOut,
    OrganizationUpdate,
    RoleChange,
)

router = APIRouter(prefix="/organizations/current", tags=["organizations"])

OrgRead = Annotated[Principal, Depends(requires(Permission.ORG_READ))]
OrgManage = Annotated[Principal, Depends(requires(Permission.ORG_MANAGE))]
MembersRead = Annotated[Principal, Depends(requires(Permission.MEMBERS_READ))]
MembersManage = Annotated[Principal, Depends(requires(Permission.MEMBERS_MANAGE))]
InvitesManage = Annotated[Principal, Depends(requires(Permission.INVITATIONS_MANAGE))]


@router.get("")
async def get_organization(db: DB, principal: OrgRead) -> OrganizationOut:
    return await organizations.get_current(db, principal.tenant)


@router.patch("")
async def update_organization(
    db: DB, principal: OrgManage, body: OrganizationUpdate, meta: Meta
) -> OrganizationOut:
    return await organizations.update_current(db, principal, body, meta)


@router.get("/members")
async def list_members(db: DB, principal: MembersRead) -> list[MemberOut]:
    return await organizations.list_members(db, principal.tenant)


@router.patch("/members/{user_id}")
async def change_member_role(
    db: DB, principal: MembersManage, user_id: UUID, body: RoleChange, meta: Meta
) -> MemberOut:
    return await organizations.change_role(db, principal, user_id, body.role, meta)


@router.delete("/members/{user_id}", status_code=204)
async def remove_member(db: DB, principal: MembersManage, user_id: UUID, meta: Meta) -> Response:
    await organizations.remove_member(db, principal, user_id, meta)
    return Response(status_code=204)


@router.get("/invitations")
async def list_invitations(db: DB, principal: InvitesManage) -> list[InvitationOut]:
    return await organizations.list_invitations(db, principal.tenant)


@router.post("/invitations", status_code=201)
async def create_invitation(
    db: DB, principal: InvitesManage, body: InvitationCreate, meta: Meta
) -> InvitationOut:
    return await organizations.create_invitation(db, principal, body, meta)


@router.delete("/invitations/{invitation_id}", status_code=204)
async def revoke_invitation(
    db: DB, principal: InvitesManage, invitation_id: UUID, meta: Meta
) -> Response:
    await organizations.revoke_invitation(db, principal, invitation_id, meta)
    return Response(status_code=204)
