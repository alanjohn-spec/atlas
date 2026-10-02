# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""What changed: the ranked signal feed, one signal's calculation, and events (Part 2)."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from atlas_api.deps import DB, requires
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.provenance import Envelope
from atlas_core.signals import events as events_service
from atlas_core.signals import service
from atlas_core.signals.events import EventOut
from atlas_core.signals.service import Cluster, SignalDetail

router = APIRouter(tags=["signals"])
DataRead = Annotated[Principal, Depends(requires(Permission.DATA_READ))]
Region = Literal["both", "us", "in"]
CommodityFilter = Literal["all", "crude", "products", "gas"]
Range = Literal["7d", "30d", "90d", "1y"]


@router.get("/signals")
async def signals(
    db: DB,
    _: DataRead,
    region: Region = "both",
    commodity: CommodityFilter = "all",
    range: Annotated[Range, Query(alias="range")] = "30d",
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> Envelope[list[Cluster]]:
    return await service.feed(db, region=region, commodity=commodity, range_=range, limit=limit)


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
