# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Append-only audit log (Part 3). The table rejects UPDATE/DELETE at the database level."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.db.models import AuditEntry
from atlas_core.db.tenant import TenantContext


class RequestMeta(BaseModel):
    """Where a request came from, for the audit trail."""

    model_config = ConfigDict(frozen=True)

    ip: str | None = None
    user_agent: str | None = None


class AuditRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int
    action: str
    actor_user_id: UUID | None
    actor_api_key_id: UUID | None
    target_type: str | None
    target_id: str | None
    metadata: dict[str, Any]
    occurred_at: datetime


async def record(
    db: AsyncSession,
    action: str,
    *,
    org_id: UUID | None,
    actor_user_id: UUID | None = None,
    actor_api_key_id: UUID | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    meta: RequestMeta | None = None,
) -> None:
    await db.execute(
        insert(AuditEntry)
        .inline()
        .values(
            org_id=org_id,
            actor_user_id=actor_user_id,
            actor_api_key_id=actor_api_key_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            metadata=metadata or {},
            ip=meta.ip if meta else None,
            user_agent=meta.user_agent[:500] if meta and meta.user_agent else None,
        )
    )


async def list_entries(
    db: AsyncSession, tenant: TenantContext, *, before_id: int | None, limit: int
) -> list[AuditRecord]:
    query = select(AuditEntry).where(AuditEntry.org_id == tenant.org_id)
    if before_id is not None:
        query = query.where(AuditEntry.id < before_id)
    rows = (await db.scalars(query.order_by(AuditEntry.id.desc()).limit(limit))).all()
    return [
        AuditRecord(
            id=r.id,
            action=r.action,
            actor_user_id=r.actor_user_id,
            actor_api_key_id=r.actor_api_key_id,
            target_type=r.target_type,
            target_id=r.target_id,
            metadata=r.metadata_,
            occurred_at=r.occurred_at,
        )
        for r in rows
    ]
