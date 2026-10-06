# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Operator endpoints (ADR-0007): pipelines, runs, quarantine, licence records and the causal
candidate review queue."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import text

from atlas_api.deps import DB, Meta, Operator
from atlas_core.accounts import audit
from atlas_core.causal import service as causal
from atlas_core.causal.service import CandidateOut
from atlas_core.errors import ConflictError, InvalidInputError, NotFoundError
from atlas_core.pipelines import reads
from atlas_core.pipelines.reads import (
    LicenceRow,
    PipelineAdminRow,
    QuarantineRow,
    RunDetail,
    RunRow,
)
from atlas_core.routes import news_service
from atlas_core.routes.news import read_watches
from atlas_core.routes.news_service import NewsWatchesOut

router = APIRouter(prefix="/admin", tags=["admin"])


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["incremental", "backfill"] = "incremental"
    dry_run: bool = False
    start: date | None = None
    end: date | None = None


class Queued(BaseModel):
    job_id: int
    dataset_id: str


@router.get("/pipelines")
async def pipelines(db: DB, _: Operator) -> list[PipelineAdminRow]:
    return await reads.admin_pipelines(db)


@router.post("/pipelines/{dataset_id}/runs", status_code=202)
async def request_run(
    db: DB, principal: Operator, dataset_id: str, body: RunRequest, meta: Meta
) -> Queued:
    """ "Refresh now": queue a job for the worker. The API never runs pipelines itself
    (ADR-0008); one pending job per dataset."""
    if body.mode == "backfill" and body.start is None:
        raise InvalidInputError("A backfill needs a start date.")
    exists = await db.scalar(text("SELECT 1 FROM datasets WHERE id = :d"), {"d": dataset_id})
    if not exists:
        raise NotFoundError("There is no dataset with that id.")
    job_id = await db.scalar(
        text(
            "INSERT INTO pipeline_jobs (dataset_id, mode, window_start, window_end, dry_run, "
            "requested_by) VALUES (:d, :m, :a, :b, :dry, :by) ON CONFLICT DO NOTHING RETURNING id"
        ),
        {
            "d": dataset_id,
            "m": body.mode,
            "a": body.start,
            "b": body.end,
            "dry": body.dry_run,
            "by": f"user:{principal.user_id}",
        },
    )
    if job_id is None:
        raise ConflictError("A run for this dataset is already queued.")
    await audit.record(
        db,
        "operator.pipeline_run_requested",
        org_id=None,
        actor_user_id=principal.user_id,
        target_type="dataset",
        target_id=dataset_id,
        metadata=body.model_dump(mode="json"),
        meta=meta,
    )
    return Queued(job_id=job_id, dataset_id=dataset_id)


@router.get("/pipelines/{dataset_id}/runs")
async def runs(
    db: DB, _: Operator, dataset_id: str, limit: Annotated[int, Query(ge=1, le=100)] = 20
) -> list[RunRow]:
    return await reads.runs_for(db, dataset_id, limit)


@router.get("/runs/{run_id}")
async def run_detail(db: DB, _: Operator, run_id: UUID) -> RunDetail:
    return await reads.run_detail(db, run_id)


@router.get("/quarantine")
async def quarantine(
    db: DB,
    _: Operator,
    dataset_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[QuarantineRow]:
    return await reads.quarantine(db, dataset_id, limit)


@router.get("/licences")
async def licences(db: DB, _: Operator) -> list[LicenceRow]:
    return await reads.licences(db)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accepted_for_curation", "rejected"]
    note: str | None = None


@router.get("/relationship-candidates")
async def relationship_candidates(
    db: DB,
    _: Operator,
    status: Literal["pending", "accepted_for_curation", "rejected"] | None = None,
) -> list[CandidateOut]:
    """Statistical links between impact nodes with no curated edge, for a curator to review."""
    return await causal.candidates(db, status)


@router.post("/relationship-candidates/{candidate_id}/decision", status_code=204)
async def decide_candidate(
    db: DB, principal: Operator, candidate_id: UUID, body: Decision, meta: Meta
) -> None:
    """Accepting marks the pair for curation; it never creates a causal edge. Edges are added
    only by editing data/causal/rules.yaml with evidence, reviewed like code."""
    await causal.decide(db, candidate_id, body.decision, body.note, principal.user_id)
    await audit.record(
        db,
        "operator.causal_candidate_decided",
        org_id=None,
        actor_user_id=principal.user_id,
        target_type="relationship_candidate",
        target_id=str(candidate_id),
        metadata=body.model_dump(mode="json"),
        meta=meta,
    )


class NewsDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["confirmed", "dismissed"]
    title: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=140)]
        | None
    ) = None
    note: Annotated[str, StringConstraints(max_length=1000)] | None = None


@router.get("/news-watches")
async def news_watches(db: DB, _: Operator) -> NewsWatchesOut:
    """GDELT news watches: daily conflict mentions near each watched place, and the spikes found
    in them waiting for the operator."""
    return await news_service.watches_view(db, read_watches())


@router.post("/news-alerts/{alert_id}/decision", status_code=204)
async def decide_news_alert(
    db: DB, principal: Operator, alert_id: UUID, body: NewsDecision, meta: Meta
) -> None:
    """Confirming queues the alert to be published as an event (by the worker, or the next
    `atlas news sync`); dismissing keeps it out. Either is final."""
    await news_service.decide(db, alert_id, body.decision, body.title, body.note, principal.user_id)
    await audit.record(
        db,
        "operator.news_alert_decided",
        org_id=None,
        actor_user_id=principal.user_id,
        target_type="news_alert",
        target_id=str(alert_id),
        metadata=body.model_dump(mode="json"),
        meta=meta,
    )
