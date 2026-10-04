# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Request dependencies: DB transaction, principal, and access markers.

Every route declares exactly one access marker — `public`, `signed_in`, `operator`, or
`requires(Permission.X)` — and `tests/gates/test_route_access.py` fails the build if
one is missing.
"""

from __future__ import annotations

import ipaddress
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated, Any

from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.accounts import principals
from atlas_core.accounts.audit import RequestMeta
from atlas_core.accounts.policy import Permission, Principal, allows
from atlas_core.accounts.sessions import ActiveSession
from atlas_core.accounts.tokens import csrf_valid
from atlas_core.config import Settings
from atlas_core.db.engine import Database
from atlas_core.entitlements.service import Feature, UsageKind, record_usage, require_feature
from atlas_core.errors import NotAuthenticatedError, PermissionDeniedError, RateLimitedError

SESSION_COOKIE = "atlas_session"
CSRF_COOKIE = "atlas_csrf"
CSRF_HEADER = "x-csrf-token"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def settings_of(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def database_of(request: Request) -> Database:
    database: Database = request.app.state.database
    return database


async def hide_demo_unless_enabled(db: AsyncSession, settings: Settings) -> None:
    """DEMO data leaves every customer read path at once when it is switched off (0010)."""
    if not settings.demo_visible:
        await db.execute(text("SELECT set_config('atlas.show_demo', 'off', true)"))


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """One transaction per request, committed before the response is sent."""
    async with database_of(request).sessions() as db, db.begin():
        await hide_demo_unless_enabled(db, settings_of(request))
        yield db


DB = Annotated[AsyncSession, Depends(get_db, scope="function")]


def client_ip(request: Request) -> str | None:
    peer = request.client.host if request.client else None
    forwarded = request.headers.get("x-forwarded-for")
    if peer and forwarded:
        try:
            trusted = (
                ipaddress.ip_address(peer).is_private or ipaddress.ip_address(peer).is_loopback
            )
        except ValueError:
            trusted = False
        if trusted:
            return forwarded.split(",")[-1].strip()
    return peer


def request_meta(request: Request) -> RequestMeta:
    return RequestMeta(ip=client_ip(request), user_agent=request.headers.get("user-agent"))


Meta = Annotated[RequestMeta, Depends(request_meta)]


async def _resolve(request: Request, db: AsyncSession) -> tuple[Principal, ActiveSession | None]:
    cached: tuple[Principal, ActiveSession | None] | None = getattr(
        request.state, "principal", None
    )
    if cached is not None:
        return cached
    settings = settings_of(request)
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        principal = await principals.from_api_key(db, authorization[7:].strip())
        recent = await db.scalar(
            text(
                "SELECT count(*) FROM usage_events WHERE api_key_id = :k "
                "AND occurred_at > now() - interval '1 minute'"
            ),
            {"k": principal.api_key_id},
        )
        if int(recent or 0) >= settings.api_key_rate_limit_per_minute:
            raise RateLimitedError("This API key is making too many requests; try again shortly.")
        # Product channels are plan features (Part 7): REST needs api_access, MCP mcp_access.
        mcp = request.url.path.rstrip("/").endswith("/mcp")
        await require_feature(
            db, principal.tenant, Feature.MCP_ACCESS if mcp else Feature.API_ACCESS
        )
        await record_usage(
            db,
            principal.tenant,
            UsageKind.MCP_CALL if mcp else UsageKind.API_CALL,
            api_key_id=principal.api_key_id,
        )
        result: tuple[Principal, ActiveSession | None] = (principal, None)
    else:
        token = request.cookies.get(SESSION_COOKIE)
        if not token:
            raise NotAuthenticatedError("Please sign in.")
        if request.method in UNSAFE_METHODS and not csrf_valid(
            settings.session_secret.get_secret_value(), token, request.headers.get(CSRF_HEADER)
        ):
            raise PermissionDeniedError("This request is missing a valid CSRF token.", code="csrf")
        principal, active = await principals.from_session(
            db, token, ttl_days=settings.session_ttl_days
        )
        if principal.is_operator:
            # Personal-use data (0013) is for the owner's own eyes: an operator's browser
            # session only. API keys and MCP never set this, whoever owns them.
            await db.execute(text("SELECT set_config('atlas.personal_data', 'on', true)"))
        result = (principal, active)
    request.state.principal = result
    return result


AccessDep = Callable[..., Awaitable[Any]]


def requires(permission: Permission) -> AccessDep:
    async def dependency(request: Request, db: DB) -> Principal:
        principal, _ = await _resolve(request, db)
        if not allows(principal, permission):
            raise PermissionDeniedError("Your role does not allow this action.")
        return principal

    dependency.atlas_access = permission.value  # type: ignore[attr-defined]
    return dependency


async def operator(request: Request, db: DB) -> Principal:
    """ATLAS staff who run the shared data platform (ADR-0007). Org roles never grant this."""
    principal, active = await _resolve(request, db)
    if active is None or not principal.is_operator:
        raise PermissionDeniedError("This area is for the ATLAS data operations team.")
    return principal


async def signed_in(request: Request, db: DB) -> tuple[Principal, ActiveSession]:
    """A person in a browser session (not an API key)."""
    principal, active = await _resolve(request, db)
    if active is None:
        raise PermissionDeniedError("This action needs a signed-in user, not an API key.")
    return principal, active


async def public() -> None:
    """Marker: no authentication. Used only for health and sign-in endpoints."""


signed_in.atlas_access = "signed_in"  # type: ignore[attr-defined]
operator.atlas_access = "operator"  # type: ignore[attr-defined]
public.atlas_access = "public"  # type: ignore[attr-defined]

SignedIn = Annotated[tuple[Principal, ActiveSession], Depends(signed_in)]
Operator = Annotated[Principal, Depends(operator)]
