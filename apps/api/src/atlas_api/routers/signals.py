# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""What changed: the ranked signal feed, one signal's calculation, and events (Part 2)."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from atlas_api.deps import DB, Meta, requires
from atlas_core import exports
from atlas_core.accounts import audit
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.entitlements.service import Feature, UsageKind, record_usage, require_feature
from atlas_core.provenance import Envelope
from atlas_core.signals import events as events_service
from atlas_core.signals import service
from atlas_core.signals.events import EventOut
from atlas_core.signals.service import Cluster, SignalDetail
from atlas_core.watchlists.service import watched_series

router = APIRouter(tags=["signals"])
DataRead = Annotated[Principal, Depends(requires(Permission.DATA_READ))]
Region = Literal["both", "us", "in"]
CommodityFilter = Literal["all", "crude", "products", "gas", "metals", "agriculture"]
Range = Literal["7d", "30d", "90d", "1y"]


@router.get("/signals")
async def signals(
    db: DB,
    principal: DataRead,
    region: Region = "both",
    commodity: CommodityFilter = "all",
    range: Annotated[Range, Query(alias="range")] = "30d",
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    entity_id: Annotated[
        UUID | None, Query(description="Only signals about this entity or places inside it")
    ] = None,
) -> Envelope[list[Cluster]]:
    return await service.feed(
        db,
        region=region,
        commodity=commodity,
        range_=range,
        limit=limit,
        entity_id=entity_id,
        watched=await watched_series(db, principal),
    )


@router.get(
    "/signals/export",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "The feed as CSV"}},
)
async def export_signals(
    db: DB,
    principal: DataRead,
    meta: Meta,
    region: Region = "both",
    commodity: CommodityFilter = "all",
    range: Annotated[Range, Query(alias="range")] = "30d",
) -> Response:
    """The feed with the same filters, as CSV (derived figures; licences allowing derived use)."""
    await require_feature(db, principal.tenant, Feature.EXPORTS)
    feed = await service.feed(db, region=region, commodity=commodity, range_=range, limit=500)
    body, rows = await exports.signals_csv(db, feed.data)
    await record_usage(db, principal.tenant, UsageKind.EXPORT, api_key_id=principal.api_key_id)
    await audit.record(
        db,
        "signals.exported",
        org_id=principal.org_id,
        actor_user_id=principal.user_id,
        actor_api_key_id=principal.api_key_id,
        metadata={"rows": rows, "region": region, "commodity": commodity, "range": range},
        meta=meta,
    )
    return Response(
        body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="atlas-signals-{range}.csv"'},
    )


@router.get("/signals/{signal_id}")
async def signal(db: DB, _: DataRead, signal_id: UUID) -> Envelope[SignalDetail]:
    return await service.detail(db, signal_id)


@router.get("/events")
async def events(
    db: DB,
    _: DataRead,
    region: Region = "both",
    range: Annotated[Range, Query(alias="range")] = "30d",
) -> Envelope[list[EventOut]]:
    return await events_service.list_events(db, region=region, range_=range)
