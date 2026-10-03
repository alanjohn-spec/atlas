# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Watchlists, alert rules and notifications (Slice 9). Reading needs data:read; changing them
needs watchlists:manage (analysts and above). Limits come from the plan."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from atlas_api.deps import DB, Meta, requires
from atlas_core.accounts import audit
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.watchlists import service
from atlas_core.watchlists.service import NewItem, NewRule, NotificationOut, WatchlistOut

router = APIRouter(tags=["watchlists"])
DataRead = Annotated[Principal, Depends(requires(Permission.DATA_READ))]
Manage = Annotated[Principal, Depends(requires(Permission.WATCHLISTS_MANAGE))]


class NameBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)


class Created(BaseModel):
    id: UUID


class ActiveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool


@router.get("/watchlists")
async def watchlists(db: DB, principal: DataRead) -> list[WatchlistOut]:
    return await service.list_watchlists(db, principal)


@router.post("/watchlists", status_code=201)
async def create_watchlist(db: DB, principal: Manage, meta: Meta, body: NameBody) -> Created:
    wid = await service.create_watchlist(db, principal, body.name)
    await audit.record(
        db,
        "watchlist.created",
        org_id=principal.org_id,
        actor_user_id=principal.user_id,
        target_type="watchlist",
        target_id=str(wid),
        meta=meta,
    )
    return Created(id=wid)


@router.get("/watchlists/{watchlist_id}")
async def watchlist(db: DB, principal: DataRead, watchlist_id: UUID) -> WatchlistOut:
    return await service.get_watchlist(db, principal, watchlist_id)


@router.patch("/watchlists/{watchlist_id}", status_code=204)
async def rename_watchlist(db: DB, principal: Manage, watchlist_id: UUID, body: NameBody) -> None:
    await service.rename(db, principal, watchlist_id, body.name)


@router.delete("/watchlists/{watchlist_id}", status_code=204)
async def delete_watchlist(db: DB, principal: Manage, meta: Meta, watchlist_id: UUID) -> None:
    await service.delete_watchlist(db, principal, watchlist_id)
    await audit.record(
        db,
        "watchlist.deleted",
        org_id=principal.org_id,
        actor_user_id=principal.user_id,
        target_type="watchlist",
        target_id=str(watchlist_id),
        meta=meta,
    )


@router.post("/watchlists/{watchlist_id}/items", status_code=201)
async def add_item(db: DB, principal: Manage, watchlist_id: UUID, body: NewItem) -> Created:
    return Created(id=await service.add_item(db, principal, watchlist_id, body))


@router.delete("/watchlists/{watchlist_id}/items/{item_id}", status_code=204)
async def remove_item(db: DB, principal: Manage, watchlist_id: UUID, item_id: UUID) -> None:
    await service.remove_item(db, principal, watchlist_id, item_id)


@router.post("/watchlists/{watchlist_id}/rules", status_code=201)
async def add_rule(
    db: DB, principal: Manage, meta: Meta, watchlist_id: UUID, body: NewRule
) -> Created:
    rid = await service.add_rule(db, principal, watchlist_id, body)
    await audit.record(
        db,
        "alert_rule.created",
        org_id=principal.org_id,
        actor_user_id=principal.user_id,
        target_type="alert_rule",
        target_id=str(rid),
        metadata=body.model_dump(mode="json"),
        meta=meta,
    )
    return Created(id=rid)


@router.patch("/alert-rules/{rule_id}", status_code=204)
async def set_rule_active(db: DB, principal: Manage, rule_id: UUID, body: ActiveBody) -> None:
    await service.set_rule_active(db, principal, rule_id, body.active)


@router.delete("/alert-rules/{rule_id}", status_code=204)
async def delete_rule(db: DB, principal: Manage, rule_id: UUID) -> None:
    await service.delete_rule(db, principal, rule_id)


@router.get("/notifications")
async def notifications(
    db: DB,
    principal: DataRead,
    unread: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[NotificationOut]:
    return await service.notifications(db, principal, unread=unread, limit=limit)


@router.post("/notifications/{notification_id}/read", status_code=204)
async def mark_read(db: DB, principal: DataRead, notification_id: UUID) -> None:
    await service.mark_read(db, principal, notification_id)
