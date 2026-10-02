# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""One answer to "may this organization do X?" (Part 3). Plans are rows in `plans`."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.db.models import Membership, Plan, Subscription, UsageEvent
from atlas_core.db.tenant import TenantContext
from atlas_core.errors import EntitlementExceededError

LIVE_STATUSES = ("active", "trialing", "past_due")


class PlanEntitlements(BaseModel):
    """Validated shape of `plans.entitlements`. `None` means unlimited."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    seats: int | None
    watchlists: int | None
    alert_rules: int | None
    ai_questions_per_month: int | None
    history_years: int | None
    exports: bool
    api_access: bool
    mcp_access: bool
    licence_tiers: list[Literal["A", "B", "C"]]


class Feature(StrEnum):
    EXPORTS = "exports"
    API_ACCESS = "api_access"
    MCP_ACCESS = "mcp_access"


class UsageKind(StrEnum):
    AI_QUESTION = "ai_question"
    ALERT_DELIVERY = "alert_delivery"
    EXPORT = "export"
    API_CALL = "api_call"
    MCP_CALL = "mcp_call"


class CurrentPlan(BaseModel):
    model_config = ConfigDict(frozen=True)

    plan_id: str
    plan_name: str
    status: str
    entitlements: PlanEntitlements


async def current_plan(db: AsyncSession, tenant: TenantContext) -> CurrentPlan:
    row = (
        await db.execute(
            select(Plan.id, Plan.name, Plan.entitlements, Subscription.status)
            .join(Subscription, Subscription.plan_id == Plan.id)
            .where(Subscription.org_id == tenant.org_id, Subscription.status.in_(LIVE_STATUSES))
        )
    ).one_or_none()
    if row is None:
        raise EntitlementExceededError("This organization has no active plan.")
    return CurrentPlan(
        plan_id=row.id,
        plan_name=row.name,
        status=row.status,
        entitlements=PlanEntitlements.model_validate(row.entitlements),
    )


async def require_feature(db: AsyncSession, tenant: TenantContext, feature: Feature) -> None:
    plan = await current_plan(db, tenant)
    if not getattr(plan.entitlements, feature.value):
        raise EntitlementExceededError(
            f"The {plan.plan_name} plan does not include {feature.value.replace('_', ' ')}."
        )


async def seats_in_use(db: AsyncSession, tenant: TenantContext) -> int:
    count = await db.scalar(
        select(func.count()).select_from(Membership).where(Membership.org_id == tenant.org_id)
    )
    return int(count or 0)


def month_start(now: datetime | None = None) -> datetime:
    at = now or datetime.now(UTC)
    return at.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


async def record_usage(
    db: AsyncSession,
    tenant: TenantContext,
    kind: UsageKind,
    *,
    quantity: int = 1,
    api_key_id: UUID | None = None,
) -> None:
    await db.execute(
        insert(UsageEvent)
        .inline()
        .values(
            org_id=tenant.org_id,
            user_id=tenant.user_id,
            api_key_id=api_key_id,
            kind=kind.value,
            quantity=quantity,
        )
    )


async def usage_this_month(db: AsyncSession, tenant: TenantContext) -> dict[UsageKind, int]:
    rows = await db.execute(
        select(UsageEvent.kind, func.sum(UsageEvent.quantity))
        .where(UsageEvent.org_id == tenant.org_id, UsageEvent.occurred_at >= month_start())
        .group_by(UsageEvent.kind)
    )
    totals = {UsageKind(kind): int(total) for kind, total in rows.all()}
    return {kind: totals.get(kind, 0) for kind in UsageKind}
