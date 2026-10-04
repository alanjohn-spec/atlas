# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Customer data endpoints: Data health, series, observations (point-in-time), lineage,
"Moves with" and CSV export. Only licence-complete or demo datasets are reachable
(datasets_visible); exports also need the licence to allow redistribution."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from atlas_api.deps import DB, Meta, Operator, requires
from atlas_core import compare as comparing
from atlas_core import exports
from atlas_core.accounts import audit
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.entitlements.service import Feature, UsageKind, record_usage, require_feature
from atlas_core.markets import sensitivity
from atlas_core.markets.sensitivity import MarketSensitivity
from atlas_core.pipelines import reads
from atlas_core.pipelines.reads import DatasetHealth, Lineage, SeriesData, SeriesSummary
from atlas_core.provenance import Envelope
from atlas_core.relationships import statistical
from atlas_core.relationships.statistical import RelatedSeries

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


@router.get("/series/{series_id}")
async def series(db: DB, _: DataRead, series_id: UUID) -> Envelope[SeriesSummary]:
    return await reads.series_summary(db, series_id)


@router.get("/compare")
async def compare(
    db: DB,
    _: DataRead,
    ids: Annotated[list[UUID], Query(min_length=1, max_length=comparing.MAX_SERIES)],
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
    reference: UUID | None = None,
) -> Envelope[comparing.Comparison]:
    """Several series on one axis, each rebased to 100 at a common start, and how each moved
    with the reference series (the first, unless `reference` names another)."""
    return await comparing.compare(db, ids, start=start, end=end, reference=reference)


@router.get("/series/{series_id}/related")
async def related(
    db: DB, _: DataRead, series_id: UUID, limit: Annotated[int, Query(ge=1, le=20)] = 8
) -> Envelope[list[RelatedSeries]]:
    """Moves with: discovered statistical relationships, worded by the wording policy."""
    return await statistical.related(db, series_id, limit=limit)


@router.get("/series/{series_id}/markets")
async def world_markets(db: DB, _: Operator, series_id: UUID) -> Envelope[MarketSensitivity]:
    """World markets that have moved most and least with this series. Operator-only: the
    market data is personal-use (migration 0013) and never reaches customers or API keys."""
    return await sensitivity.world_markets(db, series_id)


CSV: dict[int | str, dict[str, Any]] = {
    200: {"content": {"text/csv": {}}, "description": "CSV with provenance on every row"}
}


@router.get("/series/{series_id}/export", response_class=Response, responses=CSV)
async def export_series(db: DB, principal: DataRead, meta: Meta, series_id: UUID) -> Response:
    await require_feature(db, principal.tenant, Feature.EXPORTS)
    filename, body, rows = await exports.series_csv(db, series_id)
    await record_usage(db, principal.tenant, UsageKind.EXPORT, api_key_id=principal.api_key_id)
    await audit.record(
        db,
        "data.exported",
        org_id=principal.org_id,
        actor_user_id=principal.user_id,
        actor_api_key_id=principal.api_key_id,
        target_type="series",
        target_id=str(series_id),
        metadata={"rows": rows},
        meta=meta,
    )
    return Response(
        body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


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
