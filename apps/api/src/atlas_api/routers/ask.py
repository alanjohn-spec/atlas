# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Ask (Part 7): questions answered only from backend tools, validated, cited and saved as
investigations. The web app streams progress; REST callers get the finished investigation."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from atlas_api.deps import DB, database_of, hide_demo_unless_enabled, requires, settings_of
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.ai import investigate
from atlas_core.ai.claude import provider_for
from atlas_core.ai.investigate import Investigation, InvestigationSummary
from atlas_core.db.tenant import apply_rls

router = APIRouter(tags=["ask"])
DataRead = Annotated[Principal, Depends(requires(Permission.DATA_READ))]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=3, max_length=1000)


class SaveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    saved: bool
    title: str | None = Field(default=None, max_length=200)


@router.post("/ask")
async def ask(db: DB, principal: DataRead, request: Request, body: Question) -> Investigation:
    """Answer one question and return the saved investigation (answer, citations, the tools
    used and their evidence, and the validation report)."""
    settings = settings_of(request)
    return await investigate.answer_once(
        db,
        principal,
        body.question,
        provider_for(settings),
        "api" if principal.is_api_key else "web",
        settings.ask_rate_limit_per_minute,
    )


@router.post(
    "/ask/stream",
    response_class=StreamingResponse,
    responses={
        200: {"content": {"text/event-stream": {}}, "description": "Progress, then the answer"}
    },
)
async def ask_stream(
    db: DB, principal: DataRead, request: Request, body: Question
) -> StreamingResponse:
    """Server-sent events: `stage` and `tool` events while working, then `answer`."""
    database = database_of(request)
    settings = settings_of(request)
    # Refuse before streaming starts (quota and rate limit).
    await investigate.check_quota(db, principal, settings.ask_rate_limit_per_minute)
    provider = provider_for(settings)

    async def events() -> AsyncIterator[str]:
        async with database.sessions() as session, session.begin():
            await apply_rls(session, principal.tenant)
            await hide_demo_unless_enabled(session, settings)
            try:
                async for event in investigate.run(
                    session,
                    principal,
                    body.question,
                    provider,
                    "api" if principal.is_api_key else "web",
                    settings.ask_rate_limit_per_minute,
                ):
                    yield f"event: {event.type}\ndata: {event.model_dump_json()}\n\n"
            except Exception as exc:  # the stream has started: report, never leak internals
                message = getattr(exc, "message", "Something went wrong answering that.")
                yield f"event: error\ndata: {json.dumps({'message': message})}\n\n"
                raise

    return StreamingResponse(
        events(), media_type="text/event-stream", headers={"Cache-Control": "no-store"}
    )


@router.get("/investigations")
async def investigations(
    db: DB,
    principal: DataRead,
    saved: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[InvestigationSummary]:
    return await investigate.list_investigations(db, principal, saved=saved, limit=limit)


@router.get("/investigations/{investigation_id}")
async def investigation(db: DB, principal: DataRead, investigation_id: UUID) -> Investigation:
    return await investigate.get_investigation(db, principal, investigation_id)


@router.patch("/investigations/{investigation_id}", status_code=204)
async def save_investigation(
    db: DB, principal: DataRead, investigation_id: UUID, body: SaveBody
) -> None:
    await investigate.save(db, principal, investigation_id, body.saved, body.title)
