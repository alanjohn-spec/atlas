# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""MCP server (Part 7): JSON-RPC 2.0 over HTTP POST (the Streamable HTTP transport, answering
each request with one JSON response). Read-only: it exposes the same typed tools as Ask, plus
`ask` itself, through the same service layer. Authenticated with an organization API key on a
plan that includes MCP access; every call is metered.

Every tool result carries the provenance the web app shows: `as_of`, sources with
attribution and licence, evidence ids, `is_demo`, and for relationships their class and the
wording-policy caveat.
"""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

from atlas_api.deps import DB, requires, settings_of
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.ai import investigate
from atlas_core.ai import tools as tool_layer
from atlas_core.ai.claude import provider_for
from atlas_core.ai.tools import ToolResult
from atlas_core.errors import DomainError
from atlas_core.relationships.wording import Confidence, RelationshipClass, phrase_for
from atlas_core.version import code_version

router = APIRouter(tags=["mcp"])
DataRead = Annotated[Principal, Depends(requires(Permission.DATA_READ))]
PROTOCOL = "2025-06-18"
INSTRUCTIONS = (
    "Read-only commodity intelligence for crude, products and gas in the US and India. Data is "
    "daily, weekly or monthly, never real-time. Statistical relationships are not causal; keep "
    "the wording each result provides."
)
ASK_TOOL = {
    "name": "ask",
    "description": "Ask a question in plain language; the answer is built only from ATLAS data, "
    "validated, and returned with numbered citations.",
    "inputSchema": {
        "type": "object",
        "properties": {"question": {"type": "string", "minLength": 3, "maxLength": 1000}},
        "required": ["question"],
        "additionalProperties": False,
    },
}


def _error(rid: Any, code: int, message: str) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})


def _ok(rid: Any, result: dict[str, Any]) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": result})


def provenance(result: ToolResult) -> dict[str, Any]:
    classes = sorted({i.relationship_class for i in result.items if i.relationship_class})
    wording = {
        c: phrase_for(RelationshipClass(c), Confidence.MEDIUM).caveat
        for c in classes
        if c in RelationshipClass.__members__
    }
    as_of = max((i.as_of for i in result.items if i.as_of), default=None)
    return {
        "as_of": as_of.isoformat() if as_of else None,
        "sources": [s.model_dump(mode="json") for s in result.sources],
        "evidence_ids": [i.id for i in result.items],
        "is_demo": any(i.is_demo for i in result.items),
        "wording": wording,
    }


@router.post("/mcp")
async def mcp(db: DB, principal: DataRead, request: Request) -> Response:
    try:
        message = json.loads(await request.body())
    except ValueError:
        return _error(None, -32700, "Parse error")
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _error(None, -32600, "Invalid request")
    rid, method, params = message.get("id"), message.get("method"), message.get("params") or {}
    if rid is None:  # a notification (for example notifications/initialized): no reply body
        return Response(status_code=202)
    if method == "initialize":
        return _ok(
            rid,
            {
                "protocolVersion": PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "atlas", "version": code_version()},
                "instructions": INSTRUCTIONS,
            },
        )
    if method == "ping":
        return _ok(rid, {})
    if method == "tools/list":
        return _ok(rid, {"tools": [*tool_layer.catalog(), ASK_TOOL]})
    if method != "tools/call":
        return _error(rid, -32601, f"Method not found: {method}")
    name, arguments = params.get("name"), params.get("arguments") or {}
    if name == "ask":
        try:
            inv = await investigate.answer_once(
                db,
                principal,
                str(arguments.get("question", "")),
                provider_for(settings_of(request)),
                "mcp",
                settings_of(request).ask_rate_limit_per_minute,
            )
        except DomainError as exc:
            return _ok(rid, {"content": [{"type": "text", "text": exc.message}], "isError": True})
        structured = {
            "answer": inv.answer.markdown,
            "citations": [c.model_dump(mode="json") for c in inv.answer.citations],
            "status": inv.status,
            "investigation_id": str(inv.id),
            "is_demo": inv.is_demo,
            "sources": [s.model_dump(mode="json") for s in inv.sources],
            "validation": {
                "ok": inv.validation.ok,
                "facts_cited": inv.validation.facts_cited,
                "numbers_grounded": inv.validation.numbers_grounded,
            },
        }
        return _ok(
            rid,
            {
                "content": [{"type": "text", "text": inv.answer.markdown}],
                "structuredContent": structured,
                "isError": False,
            },
        )
    if name not in tool_layer.TOOLS:
        return _error(rid, -32602, f"Unknown tool: {name}")
    try:
        result = await tool_layer.call(db, str(name), arguments)
    except (ValidationError, DomainError) as exc:
        detail = exc.message if isinstance(exc, DomainError) else str(exc.errors()[:3])
        return _ok(
            rid,
            {
                "content": [{"type": "text", "text": f"Invalid arguments: {detail}"}],
                "isError": True,
            },
        )
    structured = {
        "items": [i.model_dump(mode="json", exclude={"names", "data"}) for i in result.items],
        "note": result.note,
        **provenance(result),
    }
    text = json.dumps(structured, default=str)
    return _ok(
        rid,
        {
            "content": [{"type": "text", "text": text}],
            "structuredContent": structured,
            "isError": False,
        },
    )
