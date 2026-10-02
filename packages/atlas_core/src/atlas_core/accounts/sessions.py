# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Server-side sessions (ADR-0006). The cookie holds a random token; the DB holds its hash."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.accounts.audit import RequestMeta
from atlas_core.accounts.tokens import hash_token, new_token
from atlas_core.db.models import Session

SLIDE_AFTER = timedelta(hours=1)


class ActiveSession(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    user_id: UUID
    org_id: UUID | None


async def create(
    db: AsyncSession, *, user_id: UUID, org_id: UUID | None, ttl_days: int, meta: RequestMeta
) -> str:
    token = new_token()
    await db.execute(
        insert(Session).values(
            token_hash=hash_token(token),
            user_id=user_id,
            org_id=org_id,
            expires_at=datetime.now(UTC) + timedelta(days=ttl_days),
            ip=meta.ip,
            user_agent=meta.user_agent[:500] if meta.user_agent else None,
        )
    )
    return token


async def resolve(db: AsyncSession, token: str, *, ttl_days: int) -> ActiveSession | None:
    now = datetime.now(UTC)
    row = await db.scalar(
        select(Session).where(
            Session.token_hash == hash_token(token),
            Session.revoked_at.is_(None),
            Session.expires_at > now,
        )
    )
    if row is None:
        return None
    if now - row.last_seen_at > SLIDE_AFTER:
        await db.execute(
            update(Session)
            .where(Session.id == row.id)
            .values(last_seen_at=now, expires_at=now + timedelta(days=ttl_days))
        )
    return ActiveSession(id=row.id, user_id=row.user_id, org_id=row.org_id)


async def switch_org(db: AsyncSession, session_id: UUID, org_id: UUID) -> None:
    await db.execute(update(Session).where(Session.id == session_id).values(org_id=org_id))


async def revoke(db: AsyncSession, token: str) -> None:
    await db.execute(
        update(Session)
        .where(Session.token_hash == hash_token(token), Session.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
