# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Tenant context: the first of the two isolation layers (ADR-0006).

Org-scoped repository functions take a `TenantContext`; `apply_rls` sets the
transaction-local settings the PostgreSQL policies read (the second layer).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

Executor = AsyncSession | AsyncConnection


@dataclass(frozen=True, slots=True)
class TenantContext:
    org_id: UUID
    user_id: UUID | None


async def set_user(db: Executor, user_id: UUID | None) -> None:
    await db.execute(
        text("SELECT set_config('app.user_id', :v, true)"),
        {"v": str(user_id) if user_id else ""},
    )


async def set_org(db: Executor, org_id: UUID | None) -> None:
    await db.execute(
        text("SELECT set_config('app.org_id', :v, true)"), {"v": str(org_id) if org_id else ""}
    )


async def apply_rls(db: Executor, tenant: TenantContext) -> None:
    await set_user(db, tenant.user_id)
    await set_org(db, tenant.org_id)
