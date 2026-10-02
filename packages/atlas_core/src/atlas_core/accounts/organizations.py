# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Organizations, members and invitations. Every function is tenant-scoped (ADR-0006)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from atlas_core.accounts import audit
from atlas_core.accounts.audit import RequestMeta
from atlas_core.accounts.policy import Principal, Role, may_assign_role
from atlas_core.accounts.schemas import (
    InvitationCreate,
    InvitationOut,
    MemberOut,
    MembershipSummary,
    OrganizationOut,
    OrganizationUpdate,
)
from atlas_core.db.models import Invitation, Membership, Organization, Subscription, User
from atlas_core.db.tenant import TenantContext, set_org
from atlas_core.entitlements.service import current_plan, seats_in_use
from atlas_core.errors import (
    ConflictError,
    EntitlementExceededError,
    NotFoundError,
    PermissionDeniedError,
)

INVITATION_TTL = timedelta(days=14)


def _org_out(org: Organization) -> OrganizationOut:
    return OrganizationOut(
        id=org.id,
        name=org.name,
        primary_domain=org.primary_domain,
        auto_join_domain=org.auto_join_domain,
    )


async def create_organization(
    db: AsyncSession,
    *,
    owner_id: UUID,
    name: str,
    primary_domain: str | None,
    plan_id: str,
    meta: RequestMeta,
) -> UUID:
    """Create an org with its owner membership and a stub subscription (Stripe seam)."""
    org_id = uuid4()
    await set_org(db, org_id)  # RLS: the new row must belong to the current org
    await db.execute(
        insert(Organization).values(
            id=org_id, name=name, primary_domain=primary_domain, created_by=owner_id
        )
    )
    await db.execute(
        insert(Membership).values(
            id=uuid4(), org_id=org_id, user_id=owner_id, role=Role.OWNER.value
        )
    )
    await db.execute(
        insert(Subscription).values(
            id=uuid4(), org_id=org_id, plan_id=plan_id, status="active", provider="none"
        )
    )
    await audit.record(
        db,
        "organization.created",
        org_id=org_id,
        actor_user_id=owner_id,
        target_type="organization",
        target_id=str(org_id),
        metadata={"name": name, "plan": plan_id},
        meta=meta,
    )
    return org_id


async def get_current(db: AsyncSession, tenant: TenantContext) -> OrganizationOut:
    org = await db.scalar(select(Organization).where(Organization.id == tenant.org_id))
    if org is None:
        raise NotFoundError("Organization not found.")
    return _org_out(org)


async def update_current(
    db: AsyncSession, principal: Principal, changes: OrganizationUpdate, meta: RequestMeta
) -> OrganizationOut:
    values = changes.model_dump(exclude_none=True)
    if values:
        await db.execute(
            update(Organization).where(Organization.id == principal.org_id).values(**values)
        )
        await audit.record(
            db,
            "organization.updated",
            org_id=principal.org_id,
            actor_user_id=principal.user_id,
            target_type="organization",
            target_id=str(principal.org_id),
            metadata=values,
            meta=meta,
        )
    return await get_current(db, principal.tenant)


async def memberships_for_user(db: AsyncSession, user_id: UUID) -> list[MembershipSummary]:
    """Needs `app.user_id` set: RLS shows a user their own memberships across orgs."""
    rows = await db.execute(
        select(Membership.org_id, Organization.name, Membership.role)
        .join(Organization, Organization.id == Membership.org_id)
        .where(Membership.user_id == user_id)
        .order_by(Membership.created_at)
    )
    return [MembershipSummary(org_id=o, org_name=n, role=Role(r)) for o, n, r in rows.all()]


async def role_in(db: AsyncSession, *, org_id: UUID, user_id: UUID) -> Role | None:
    role = await db.scalar(
        select(Membership.role).where(Membership.org_id == org_id, Membership.user_id == user_id)
    )
    return Role(role) if role else None


async def list_members(db: AsyncSession, tenant: TenantContext) -> list[MemberOut]:
    rows = await db.execute(
        select(User, Membership.role, Membership.created_at)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.org_id == tenant.org_id)
        .order_by(Membership.created_at)
    )
    return [
        MemberOut(
            user_id=u.id,
            email=u.email,
            name=u.name,
            avatar_url=u.avatar_url,
            role=Role(role),
            joined_at=joined,
        )
        for u, role, joined in rows.all()
    ]


async def _owner_count(db: AsyncSession, tenant: TenantContext) -> int:
    count = await db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.org_id == tenant.org_id, Membership.role == Role.OWNER.value)
    )
    return int(count or 0)


async def change_role(
    db: AsyncSession, principal: Principal, user_id: UUID, new_role: Role, meta: RequestMeta
) -> MemberOut:
    current = await role_in(db, org_id=principal.org_id, user_id=user_id)
    if current is None:
        raise NotFoundError("That person is not a member of this organization.")
    if not may_assign_role(principal.role, current, new_role):
        raise PermissionDeniedError("Only an owner can grant or remove the owner role.")
    demoting_owner = current is Role.OWNER and new_role is not Role.OWNER
    if demoting_owner and await _owner_count(db, principal.tenant) <= 1:
        raise ConflictError("An organization needs at least one owner.")
    await db.execute(
        update(Membership)
        .where(Membership.org_id == principal.org_id, Membership.user_id == user_id)
        .values(role=new_role.value)
    )
    await audit.record(
        db,
        "member.role_changed",
        org_id=principal.org_id,
        actor_user_id=principal.user_id,
        target_type="user",
        target_id=str(user_id),
        metadata={"from": current.value, "to": new_role.value},
        meta=meta,
    )
    members = await list_members(db, principal.tenant)
    return next(m for m in members if m.user_id == user_id)


async def remove_member(
    db: AsyncSession, principal: Principal, user_id: UUID, meta: RequestMeta
) -> None:
    current = await role_in(db, org_id=principal.org_id, user_id=user_id)
    if current is None:
        raise NotFoundError("That person is not a member of this organization.")
    if current is Role.OWNER:
        if principal.role is not Role.OWNER:
            raise PermissionDeniedError("Only an owner can remove an owner.")
        if await _owner_count(db, principal.tenant) <= 1:
            raise ConflictError("An organization needs at least one owner.")
    await db.execute(
        delete(Membership).where(
            Membership.org_id == principal.org_id, Membership.user_id == user_id
        )
    )
    await audit.record(
        db,
        "member.removed",
        org_id=principal.org_id,
        actor_user_id=principal.user_id,
        target_type="user",
        target_id=str(user_id),
        metadata={"role": current.value},
        meta=meta,
    )


def _invitation_out(inv: Invitation) -> InvitationOut:
    return InvitationOut(
        id=inv.id,
        email=inv.email,
        role=Role(inv.role),
        created_at=inv.created_at,
        expires_at=inv.expires_at,
    )


def _pending() -> list[ColumnElement[bool]]:
    return [
        Invitation.accepted_at.is_(None),
        Invitation.revoked_at.is_(None),
        Invitation.expires_at > func.now(),
    ]


async def list_invitations(db: AsyncSession, tenant: TenantContext) -> list[InvitationOut]:
    rows = await db.scalars(
        select(Invitation)
        .where(Invitation.org_id == tenant.org_id, *_pending())
        .order_by(Invitation.created_at)
    )
    return [_invitation_out(i) for i in rows.all()]


async def create_invitation(
    db: AsyncSession, principal: Principal, body: InvitationCreate, meta: RequestMeta
) -> InvitationOut:
    email = str(body.email).lower()
    tenant = principal.tenant
    already = await db.scalar(
        select(func.count())
        .select_from(Membership)
        .join(User, User.id == Membership.user_id)
        .where(Membership.org_id == tenant.org_id, User.email == email)
    )
    if already:
        raise ConflictError(f"{email} is already a member.")
    plan = await current_plan(db, tenant)
    seats = plan.entitlements.seats
    if seats is not None:
        pending = len(await list_invitations(db, tenant))
        if await seats_in_use(db, tenant) + pending >= seats:
            raise EntitlementExceededError(
                f"The {plan.plan_name} plan includes {seats} seats, and all are taken or invited."
            )
    # A previous pending invite for the same address is replaced, not duplicated.
    await db.execute(
        update(Invitation)
        .where(Invitation.org_id == tenant.org_id, Invitation.email == email, *_pending())
        .values(revoked_at=func.now())
    )
    inv_id = uuid4()
    await db.execute(
        insert(Invitation).values(
            id=inv_id,
            org_id=tenant.org_id,
            email=email,
            role=body.role,
            invited_by=principal.user_id,
            expires_at=datetime.now(UTC) + INVITATION_TTL,
        )
    )
    await audit.record(
        db,
        "invitation.created",
        org_id=tenant.org_id,
        actor_user_id=principal.user_id,
        target_type="invitation",
        target_id=str(inv_id),
        metadata={"email": email, "role": body.role},
        meta=meta,
    )
    inv = await db.scalar(select(Invitation).where(Invitation.id == inv_id))
    assert inv is not None  # noqa: S101 - inserted in this transaction
    return _invitation_out(inv)


async def revoke_invitation(
    db: AsyncSession, principal: Principal, invitation_id: UUID, meta: RequestMeta
) -> None:
    result = await db.execute(
        update(Invitation)
        .where(
            Invitation.id == invitation_id,
            Invitation.org_id == principal.org_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
        .values(revoked_at=func.now())
        .returning(Invitation.email)
    )
    email = result.scalar_one_or_none()
    if email is None:
        raise NotFoundError("Invitation not found.")
    await audit.record(
        db,
        "invitation.revoked",
        org_id=principal.org_id,
        actor_user_id=principal.user_id,
        target_type="invitation",
        target_id=str(invitation_id),
        metadata={"email": email},
        meta=meta,
    )
