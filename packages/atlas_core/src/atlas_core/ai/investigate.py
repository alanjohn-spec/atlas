# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The investigation flow (Part 7): understand → resolve → call tools → assemble the evidence
bundle → explain → validate (regenerate once, then a safe answer) → persist.

It yields progress events so the web app can stream the answer; the REST and MCP channels
run the same generator and keep only the result. Quotas come from the plan.
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.accounts.policy import Principal
from atlas_core.ai import tools as tool_layer
from atlas_core.ai.answer import Answer, Draft, render
from atlas_core.ai.provider import Provider, Understanding
from atlas_core.ai.tools import EvidenceItem, ToolResult
from atlas_core.ai.validate import Report, check, safe
from atlas_core.entitlements.service import (
    UsageKind,
    current_plan,
    record_usage,
    usage_this_month,
)
from atlas_core.errors import (
    EntitlementExceededError,
    InvalidInputError,
    NotFoundError,
    RateLimitedError,
)
from atlas_core.provenance import SourceRef

MAX_TOOL_CALLS = 6
Status = Literal["answered", "no_data", "clarify", "safe_fallback"]
Channel = Literal["web", "api", "mcp"]


class ToolCallLog(BaseModel):
    model_config = ConfigDict(frozen=True)
    tool: str
    args: dict[str, Any]
    found: int
    note: str | None


class Investigation(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    question: str
    intent: str
    status: Status
    answer: Answer
    tool_calls: list[ToolCallLog]
    evidence: list[EvidenceItem]
    sources: list[SourceRef]
    validation: Report
    corrected: list[str] = []  # problems found in earlier drafts and removed before answering
    provider: str
    is_demo: bool
    saved: bool
    title: str | None
    latency_ms: int
    created_at: datetime


class Event(BaseModel):
    model_config = ConfigDict(frozen=True)
    type: Literal["stage", "tool", "answer"]
    stage: str | None = None
    tool: ToolCallLog | None = None
    investigation: Investigation | None = None


async def check_quota(db: AsyncSession, principal: Principal, per_minute: int = 10) -> None:
    """The plan's monthly quota, and a per-minute rate limit per person or API key."""
    recent = await db.scalar(
        text(
            "SELECT count(*) FROM investigations WHERE org_id = :o "
            "AND user_id IS NOT DISTINCT FROM :u AND api_key_id IS NOT DISTINCT FROM :k "
            "AND created_at > now() - interval '1 minute'"
        ),
        {"o": principal.org_id, "u": principal.user_id, "k": principal.api_key_id},
    )
    if int(recent or 0) >= per_minute:
        raise RateLimitedError("Too many questions in a minute; try again shortly.")
    plan = await current_plan(db, principal.tenant)
    limit = plan.entitlements.ai_questions_per_month
    if limit is not None:
        used = (await usage_this_month(db, principal.tenant))[UsageKind.AI_QUESTION]
        if used >= limit:
            raise EntitlementExceededError(
                f"Your organization has used its {limit} questions for this month on the "
                f"{plan.plan_name} plan."
            )


async def run(
    db: AsyncSession,
    principal: Principal,
    question: str,
    provider: Provider,
    channel: Channel,
    per_minute: int = 10,
) -> AsyncIterator[Event]:
    question = question.strip()
    if not 3 <= len(question) <= 1000:
        raise InvalidInputError("Ask a question between 3 and 1000 characters long.")
    await check_quota(db, principal, per_minute)
    started = time.monotonic()
    yield Event(type="stage", stage="understanding")
    u = await provider.understand(question)
    results: list[ToolResult] = []
    logs: list[ToolCallLog] = []
    yield Event(type="stage", stage="looking up data")
    while len(results) < MAX_TOOL_CALLS:
        calls = await provider.next_calls(question, u, results)
        if not calls:
            break
        for c in calls[: MAX_TOOL_CALLS - len(results)]:
            result = await tool_layer.call(db, c.name, c.args)
            results.append(result)
            log = ToolCallLog(
                tool=c.name, args=result.args, found=len(result.items), note=result.note
            )
            logs.append(log)
            yield Event(type="tool", tool=log)
    yield Event(type="stage", stage="writing the answer")
    bundle: dict[str, EvidenceItem] = {}
    for r in results:
        for item in r.items:
            bundle.setdefault(item.id, item)
    draft = await provider.explain(question, u, results)
    report = check(draft, bundle)
    status: Status = "answered"
    corrected: list[str] = []
    if not report.ok:
        corrected = [f"{p.rule}: {p.detail}" for p in report.problems]
        draft = await provider.explain(
            question, u, results, feedback=[f"{p.rule}: {p.detail}" for p in report.problems]
        )
        report = check(draft, bundle)
        if not report.ok:
            draft = safe(draft, report)
            report = check(draft, bundle)
            status = "safe_fallback"
    if draft.clarify:
        status = "clarify"
    elif not any(s.kind == "fact" for s in draft.segments):
        status = "no_data"
    answer = render(draft, bundle)
    cited = {c.evidence_id for c in answer.citations}
    used = [bundle[c] for c in cited]
    sources = list({s.id: s for r in results for s in r.sources}.values())
    is_demo = any(i.is_demo for i in used)
    latency = int((time.monotonic() - started) * 1000)
    row = await _persist(
        db,
        principal,
        channel,
        question,
        u,
        status,
        answer,
        logs,
        list(bundle.values()),
        report,
        provider.name,
        is_demo,
        latency,
    )
    await record_usage(db, principal.tenant, UsageKind.AI_QUESTION, api_key_id=principal.api_key_id)
    yield Event(
        type="answer",
        investigation=Investigation(
            id=row[0],
            question=question,
            intent=u.intent,
            status=status,
            answer=answer,
            tool_calls=logs,
            evidence=list(bundle.values()),
            sources=sources,
            validation=report,
            corrected=corrected,
            provider=provider.name,
            is_demo=is_demo,
            saved=False,
            title=None,
            latency_ms=latency,
            created_at=row[1],
        ),
    )


async def _persist(
    db: AsyncSession,
    principal: Principal,
    channel: Channel,
    question: str,
    u: Understanding,
    status: Status,
    answer: Answer,
    logs: list[ToolCallLog],
    bundle: list[EvidenceItem],
    report: Report,
    provider: str,
    is_demo: bool,
    latency: int,
) -> tuple[UUID, datetime]:
    row = (
        await db.execute(
            text(
                """
                INSERT INTO investigations (org_id, user_id, api_key_id, channel, question,
                  intent, status, answer, tool_calls, bundle, validation, provider, is_demo,
                  latency_ms)
                VALUES (:org, :user, :key, :channel, :q, :intent, :status, CAST(:answer AS jsonb),
                  CAST(:calls AS jsonb), CAST(:bundle AS jsonb), CAST(:validation AS jsonb),
                  :provider, :demo, :latency)
                RETURNING id, created_at
                """
            ),
            {
                "org": principal.org_id,
                "user": principal.user_id,
                "key": principal.api_key_id,
                "channel": channel,
                "q": question,
                "intent": u.intent,
                "status": status,
                "answer": answer.model_dump_json(),
                "calls": "[" + ",".join(c.model_dump_json() for c in logs) + "]",
                "bundle": "[" + ",".join(i.model_dump_json() for i in bundle) + "]",
                "validation": report.model_dump_json(),
                "provider": provider,
                "demo": is_demo,
                "latency": latency,
            },
        )
    ).one()
    return row.id, row.created_at


async def answer_once(
    db: AsyncSession,
    principal: Principal,
    question: str,
    provider: Provider,
    channel: Channel,
    per_minute: int = 10,
) -> Investigation:
    """For channels without streaming (REST, MCP, the golden set)."""
    async for event in run(db, principal, question, provider, channel, per_minute):
        if event.investigation is not None:
            return event.investigation
    raise RuntimeError("the investigation produced no answer")


class InvestigationSummary(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    question: str
    title: str | None
    status: str
    saved: bool
    is_demo: bool
    created_at: datetime


async def list_investigations(
    db: AsyncSession, principal: Principal, *, saved: bool | None, limit: int
) -> list[InvestigationSummary]:
    rows = (
        await db.execute(
            text(
                "SELECT id, question, title, status, saved, is_demo, created_at "
                "FROM investigations WHERE org_id = :org "
                "AND (CAST(:saved AS boolean) IS NULL OR saved = :saved) "
                "ORDER BY created_at DESC LIMIT :limit"
            ),
            {"org": principal.org_id, "saved": saved, "limit": limit},
        )
    ).all()
    return [InvestigationSummary.model_validate(r._mapping) for r in rows]


async def get_investigation(
    db: AsyncSession, principal: Principal, investigation_id: UUID
) -> Investigation:
    r = (
        await db.execute(
            text("SELECT * FROM investigations WHERE id = :id AND org_id = :org"),
            {"id": investigation_id, "org": principal.org_id},
        )
    ).one_or_none()
    if r is None:
        raise NotFoundError("We could not find that investigation.")
    bundle = [EvidenceItem.model_validate(i) for i in r.bundle]
    answer = Answer.model_validate(r.answer)
    return Investigation(
        id=r.id,
        question=r.question,
        intent=r.intent,
        status=r.status,
        answer=answer,
        tool_calls=[ToolCallLog.model_validate(c) for c in r.tool_calls],
        evidence=bundle,
        sources=[],
        validation=Report.model_validate(r.validation),
        provider=r.provider,
        is_demo=r.is_demo,
        saved=r.saved,
        title=r.title,
        latency_ms=r.latency_ms,
        created_at=r.created_at,
    )


async def save(
    db: AsyncSession, principal: Principal, investigation_id: UUID, saved: bool, title: str | None
) -> None:
    done = await db.execute(
        text(
            "UPDATE investigations SET saved = :saved, title = :title "
            "WHERE id = :id AND org_id = :org"
        ),
        {"saved": saved, "title": title, "id": investigation_id, "org": principal.org_id},
    )
    if not done.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("We could not find that investigation.")


__all__ = ["Draft", "Event", "Investigation", "answer_once", "run"]
