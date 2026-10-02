# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Customer data endpoints: Data health, series, observations (point-in-time) and lineage.
Only licence-complete or demo datasets are reachable (datasets_visible)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from atlas_api.deps import DB, requires
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.pipelines import reads
from atlas_core.pipelines.reads import DatasetHealth, Lineage, SeriesData, SeriesSummary
from atlas_core.provenance import Envelope

router = APIRouter(tags=["data"])
DataRead = Annotated[Principal, Depends(requires(Permission.DATA_READ))]


@router.get("/datasets")
async def datasets(db: DB, _: DataRead) -> list[DatasetHealth]:
    return await reads.data_health(db)


@router.get("/series")
async def list_series(
    db: DB,
    _: DataRead,
    entity_id: UUID | None = None,
    metric: str | None = None,
) -> Envelope[list[SeriesSummary]]:
    return await reads.list_series(db, entity_id=entity_id, metric_id=metric)


@router.get("/series/{series_id}/observations")
async def observations(
    db: DB,
    _: DataRead,
    series_id: UUID,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
    as_of: Annotated[
        datetime | None, Query(description="Return the values as they were known at this time")
    ] = None,
) -> Envelope[SeriesData]:
    return await reads.series_data(db, series_id, start=start, end=end, as_of=as_of)


@router.get("/series/{series_id}/observations/{period}/lineage")
async def lineage(db: DB, _: DataRead, series_id: UUID, period: date) -> Envelope[Lineage]:
    return await reads.lineage(db, series_id, period)
