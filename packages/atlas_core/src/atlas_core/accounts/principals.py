# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Turn a session token or API key into a `Principal` and set the RLS context."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.accounts import api_keys, organizations, sessions
from atlas_core.accounts.policy import Principal
from atlas_core.accounts.signin import user_by_id
from atlas_core.db.tenant import apply_rls, set_user
from atlas_core.errors import NotAuthenticatedError


async def from_session(
    db: AsyncSession, token: str, *, ttl_days: int
) -> tuple[Principal, sessions.ActiveSession]:
    active = await sessions.resolve(db, token, ttl_days=ttl_days)
    if active is None:
        raise NotAuthenticatedError("Your session has ended. Please sign in again.")
    user = await user_by_id(db, active.user_id)
    if user is None:
        raise NotAuthenticatedError("Your account is no longer active.")
    await set_user(db, user.id)
    memberships = await organizations.memberships_for_user(db, user.id)
    chosen = next((m for m in memberships if m.org_id == active.org_id), None)
    if chosen is None:
        if not memberships:
            raise NotAuthenticatedError("You are not a member of any organization.")
        chosen = memberships[0]
        await sessions.switch_org(db, active.id, chosen.org_id)
    principal = Principal(
        org_id=chosen.org_id, role=chosen.role, user_id=user.id, is_operator=user.is_operator
    )
    await apply_rls(db, principal.tenant)
    return principal, active


async def from_api_key(db: AsyncSession, presented: str) -> Principal:
    principal = await api_keys.resolve(db, presented)
    if principal is None:
        raise NotAuthenticatedError("The API key is not valid or has been revoked.")
    await apply_rls(db, principal.tenant)
    return principal
