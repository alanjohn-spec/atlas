# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""API keys, usage, entitlements and the audit log for the current organization."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict

from atlas_api.deps import DB, Meta, requires
from atlas_core.accounts import api_keys, audit
from atlas_core.accounts.audit import AuditRecord
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.accounts.schemas import ApiKeyCreate, ApiKeyCreated, ApiKeyOut
from atlas_core.entitlements.service import (
    CurrentPlan,
    UsageKind,
    current_plan,
    month_start,
    seats_in_use,
    usage_this_month,
)

router = APIRouter(tags=["account"])

KeysManage = Annotated[Principal, Depends(requires(Permission.API_KEYS_MANAGE))]
UsageRead = Annotated[Principal, Depends(requires(Permission.USAGE_READ))]
AuditRead = Annotated[Principal, Depends(requires(Permission.AUDIT_READ))]
OrgRead = Annotated[Principal, Depends(requires(Permission.ORG_READ))]


class UsageLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: UsageKind
    used: int
    limit: int | None


class UsageOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    period_start: str
    plan: CurrentPlan
    seats_used: int
    lines: list[UsageLine]


class AuditPage(BaseModel):
    model_config = ConfigDict(frozen=True)

    items: list[AuditRecord]
    next_cursor: str | None


@router.get("/api-keys")
async def list_api_keys(db: DB, principal: KeysManage) -> list[ApiKeyOut]:
    return await api_keys.list_keys(db, principal.tenant)


@router.post("/api-keys", status_code=201)
async def create_api_key(
    db: DB, principal: KeysManage, body: ApiKeyCreate, meta: Meta
) -> ApiKeyCreated:
    return await api_keys.create_key(db, principal, body, meta)


@router.delete("/api-keys/{key_id}", status_code=204)
async def revoke_api_key(db: DB, principal: KeysManage, key_id: UUID, meta: Meta) -> Response:
    await api_keys.revoke_key(db, principal, key_id, meta)
    return Response(status_code=204)


@router.get("/entitlements")
async def get_entitlements(db: DB, principal: OrgRead) -> CurrentPlan:
    return await current_plan(db, principal.tenant)


@router.get("/usage")
async def get_usage(db: DB, principal: UsageRead) -> UsageOut:
    plan = await current_plan(db, principal.tenant)
    used = await usage_this_month(db, principal.tenant)
    limits: dict[UsageKind, int | None] = {
        UsageKind.AI_QUESTION: plan.entitlements.ai_questions_per_month
    }
    return UsageOut(
        period_start=month_start().date().isoformat(),
        plan=plan,
        seats_used=await seats_in_use(db, principal.tenant),
        lines=[UsageLine(kind=k, used=v, limit=limits.get(k)) for k, v in used.items()],
    )


@router.get("/audit-log")
async def get_audit_log(
    db: DB,
    principal: AuditRead,
    cursor: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AuditPage:
    items = await audit.list_entries(db, principal.tenant, before_id=cursor, limit=limit + 1)
    more = len(items) > limit
    items = items[:limit]
    return AuditPage(items=items, next_cursor=str(items[-1].id) if more and items else None)
