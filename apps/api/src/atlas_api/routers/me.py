# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The signed-in person: who they are, where they are, what they may do."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from atlas_api.deps import DB, Meta, SignedIn
from atlas_core.accounts import audit, organizations, sessions
from atlas_core.accounts.policy import Principal, permissions_for
from atlas_core.accounts.schemas import MeOut, UserOut
from atlas_core.accounts.signin import user_by_id
from atlas_core.db.tenant import set_org
from atlas_core.errors import NotAuthenticatedError, NotFoundError

router = APIRouter(prefix="/me", tags=["me"])


class ActiveOrganization(BaseModel):
    model_config = ConfigDict(extra="forbid")

    org_id: UUID


async def _me(db: DB, principal: Principal) -> MeOut:
    assert principal.user_id is not None  # noqa: S101 - SignedIn guarantees a user
    user = await user_by_id(db, principal.user_id)
    if user is None:
        raise NotAuthenticatedError("Your account is no longer active.")
    return MeOut(
        user=UserOut(
            id=user.id,
            email=user.email,
            name=user.name,
            avatar_url=user.avatar_url,
            is_operator=user.is_operator,
        ),
        organization=await organizations.get_current(db, principal.tenant),
        role=principal.role,
        permissions=permissions_for(principal),
        memberships=await organizations.memberships_for_user(db, principal.user_id),
    )


@router.get("")
async def get_me(db: DB, who: SignedIn) -> MeOut:
    principal, _ = who
    return await _me(db, principal)


@router.post("/active-organization")
async def switch_organization(db: DB, who: SignedIn, body: ActiveOrganization, meta: Meta) -> MeOut:
    principal, active = who
    assert principal.user_id is not None  # noqa: S101 - SignedIn guarantees a user
    role = await organizations.role_in(db, org_id=body.org_id, user_id=principal.user_id)
    if role is None:
        raise NotFoundError("You are not a member of that organization.")
    await sessions.switch_org(db, active.id, body.org_id)
    await set_org(db, body.org_id)
    await audit.record(
        db,
        "session.organization_switched",
        org_id=body.org_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    switched = Principal(
        org_id=body.org_id, role=role, user_id=principal.user_id, is_operator=principal.is_operator
    )
    return await _me(db, switched)
