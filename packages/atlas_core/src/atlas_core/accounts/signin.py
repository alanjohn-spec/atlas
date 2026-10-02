# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""What happens after a provider has proven who someone is (Part 3).

1. The private-beta gate: allowlisted, or holding a pending invitation.
2. Upsert the user (only provider sub, email, name, avatar).
3. Accept pending invitations.
4. If still in no organization: auto-join by domain (off by default per org), else
   create one with this user as owner.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.accounts import audit, organizations
from atlas_core.accounts.allowlist import email_domain, is_allowlisted
from atlas_core.accounts.audit import RequestMeta
from atlas_core.accounts.policy import Role
from atlas_core.accounts.providers.base import IdentityClaims
from atlas_core.config import PUBLIC_EMAIL_DOMAINS, Settings
from atlas_core.db.models import Invitation, Membership, User
from atlas_core.db.tenant import set_org, set_user


class SignInResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    allowed: bool
    email: str
    user_id: UUID | None = None
    org_id: UUID | None = None


async def sign_in(
    db: AsyncSession, settings: Settings, claims: IdentityClaims, meta: RequestMeta
) -> SignInResult:
    email = str(claims.email).lower()
    invitations = (
        await db.execute(
            text("SELECT id, org_id, role FROM atlas_invitations_for_email(:e)"), {"e": email}
        )
    ).all()
    if not is_allowlisted(email, settings.allowlist_entries) and not invitations:
        await audit.record(
            db, "auth.sign_in_denied", org_id=None, metadata={"email": email}, meta=meta
        )
        return SignInResult(allowed=False, email=email)

    user_id = await _upsert_user(db, claims, email, is_operator=email in settings.operator_emails)
    await set_user(db, user_id)

    for inv in invitations:
        await set_org(db, inv.org_id)
        await db.execute(
            insert(Membership)
            .values(id=uuid4(), org_id=inv.org_id, user_id=user_id, role=inv.role)
            .on_conflict_do_nothing(index_elements=["org_id", "user_id"])
        )
        await db.execute(
            update(Invitation)
            .where(Invitation.id == inv.id)
            .values(accepted_at=datetime.now(UTC), accepted_by=user_id)
        )
        await audit.record(
            db,
            "invitation.accepted",
            org_id=inv.org_id,
            actor_user_id=user_id,
            target_type="invitation",
            target_id=str(inv.id),
            metadata={"role": inv.role},
            meta=meta,
        )

    memberships = await organizations.memberships_for_user(db, user_id)
    if memberships:
        org_id = memberships[0].org_id
    else:
        org_id = await _join_or_create(db, settings, user_id, claims, email, meta)

    await set_org(db, org_id)
    await audit.record(
        db,
        "auth.sign_in",
        org_id=org_id,
        actor_user_id=user_id,
        metadata={"provider": claims.provider},
        meta=meta,
    )
    return SignInResult(allowed=True, email=email, user_id=user_id, org_id=org_id)


async def _upsert_user(
    db: AsyncSession, claims: IdentityClaims, email: str, *, is_operator: bool
) -> UUID:
    values = insert(User).values(
        id=uuid4(),
        auth_provider=claims.provider,
        auth_subject=claims.subject,
        email=email,
        name=claims.name,
        avatar_url=claims.avatar_url,
        is_operator=is_operator,
        last_login_at=datetime.now(UTC),
    )
    upsert = values.on_conflict_do_update(
        index_elements=["auth_provider", "auth_subject"],
        set_={
            "email": values.excluded.email,
            "name": values.excluded.name,
            "avatar_url": values.excluded.avatar_url,
            "is_operator": values.excluded.is_operator,
            "last_login_at": values.excluded.last_login_at,
        },
    ).returning(User.id)
    user_id: UUID = (await db.execute(upsert)).scalar_one()
    return user_id


async def _join_or_create(
    db: AsyncSession,
    settings: Settings,
    user_id: UUID,
    claims: IdentityClaims,
    email: str,
    meta: RequestMeta,
) -> UUID:
    domain = email_domain(email)
    company_domain = None if domain in PUBLIC_EMAIL_DOMAINS else domain
    if company_domain:
        existing = await db.scalar(text("SELECT atlas_auto_join_org(:d)"), {"d": company_domain})
        if existing is not None:
            await set_org(db, existing)
            await db.execute(
                insert(Membership).values(
                    id=uuid4(), org_id=existing, user_id=user_id, role=Role.ANALYST.value
                )
            )
            await audit.record(
                db,
                "member.auto_joined",
                org_id=existing,
                actor_user_id=user_id,
                target_type="user",
                target_id=str(user_id),
                metadata={"domain": company_domain},
                meta=meta,
            )
            return UUID(str(existing))
    return await organizations.create_organization(
        db,
        owner_id=user_id,
        name=default_org_name(claims.name, email, company_domain),
        primary_domain=company_domain,
        plan_id=settings.default_plan,
        meta=meta,
    )


def default_org_name(name: str, email: str, company_domain: str | None) -> str:
    if company_domain:
        return company_domain.split(".")[0].replace("-", " ").title()
    first = name.split()[0] if name.strip() else email.split("@")[0]
    return f"{first}'s organization"


async def user_by_id(db: AsyncSession, user_id: UUID) -> User | None:
    return await db.scalar(select(User).where(User.id == user_id, User.deleted_at.is_(None)))
