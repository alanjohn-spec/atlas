# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Sign-in and sign-out. The backend owns the OIDC flow (Part 3, ADR-0006)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import delete, insert
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_api.deps import (
    CSRF_COOKIE,
    DB,
    SESSION_COOKIE,
    Meta,
    SignedIn,
    client_ip,
    database_of,
    public,
    settings_of,
)
from atlas_core import ratelimit
from atlas_core.accounts import audit, sessions
from atlas_core.accounts.audit import RequestMeta
from atlas_core.accounts.providers.base import AuthProvider, IdentityClaims
from atlas_core.accounts.signin import sign_in
from atlas_core.accounts.tokens import csrf_token, hash_token
from atlas_core.config import Settings
from atlas_core.db.models import AuthFlow
from atlas_core.errors import DomainError, NotFoundError

router = APIRouter(prefix="/auth", tags=["auth"])
# Included by the app factory only when ATLAS_ENV=local and ATLAS_DEV_LOGIN=true.
dev_router = APIRouter(prefix="/auth", tags=["auth"])

FLOW_TTL = timedelta(minutes=10)
DEFAULT_NEXT = "/overview"


class Providers(BaseModel):
    google: bool
    dev: bool


class DevLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    name: str = Field(default="", max_length=120)


class SignedInOut(BaseModel):
    redirect: str


def safe_next(value: str | None) -> str:
    """Only same-site relative paths; anything else becomes the Overview."""
    if value and value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return DEFAULT_NEXT


def redirect_uri(settings: Settings) -> str:
    return f"{settings.public_origin}/api/v1/auth/google/callback"


def google_of(request: Request) -> AuthProvider:
    provider: AuthProvider | None = request.app.state.google
    if provider is None:
        raise NotFoundError("Google sign-in is not configured.")
    return provider


async def limit(request: Request) -> None:
    settings = settings_of(request)
    await ratelimit.hit(
        database_of(request),
        f"auth:{client_ip(request)}",
        limit=settings.auth_rate_limit_per_minute,
    )


def set_session_cookies(response: Response, settings: Settings, token: str) -> None:
    max_age = settings.session_ttl_days * 86400
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        secure=_secure(settings),
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token(settings.session_secret.get_secret_value(), token),
        max_age=max_age,
        httponly=False,
        secure=_secure(settings),
        samesite="lax",
        path="/",
    )


def _secure(settings: Settings) -> bool:
    """Secure cookies whenever the app is served over https (always outside local). Plain
    http://localhost needs them off: Safari drops Secure cookies on http even for localhost."""
    return settings.env != "local" or settings.public_origin.startswith("https://")


def clear_session_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        SESSION_COOKIE, path="/", secure=_secure(settings), httponly=True, samesite="lax"
    )
    response.delete_cookie(CSRF_COOKIE, path="/", secure=_secure(settings), samesite="lax")


async def _start_session(
    db: AsyncSession, settings: Settings, claims: IdentityClaims, meta: RequestMeta
) -> str | None:
    """Return a new session token, or None when the account is not allowed in."""
    result = await sign_in(db, settings, claims, meta)
    if not result.allowed or result.user_id is None:
        return None
    return await sessions.create(
        db,
        user_id=result.user_id,
        org_id=result.org_id,
        ttl_days=settings.session_ttl_days,
        meta=meta,
    )


@router.get("/providers", dependencies=[Depends(public)])
async def providers(request: Request) -> Providers:
    settings = settings_of(request)
    return Providers(google=settings.google_enabled, dev=settings.dev_login)


@router.get("/google/start", dependencies=[Depends(public), Depends(limit)])
async def google_start(
    request: Request, db: DB, next_: Annotated[str | None, Query(alias="next")] = None
) -> RedirectResponse:
    settings = settings_of(request)
    auth = google_of(request).authorization_request(redirect_uri(settings))
    await db.execute(
        insert(AuthFlow).values(
            state_hash=hash_token(auth.state),
            provider="google",
            code_verifier=auth.code_verifier,
            nonce=auth.nonce,
            redirect_after=safe_next(next_),
            expires_at=datetime.now(UTC) + FLOW_TTL,
        )
    )
    return RedirectResponse(auth.url, status_code=302)


@router.get("/google/callback", dependencies=[Depends(public), Depends(limit)])
async def google_callback(
    request: Request,
    db: DB,
    meta: Meta,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    settings = settings_of(request)
    if error or not code or not state:
        return RedirectResponse("/sign-in?error=cancelled", status_code=302)
    flow = (
        await db.execute(
            delete(AuthFlow)
            .where(
                AuthFlow.state_hash == hash_token(state), AuthFlow.expires_at > datetime.now(UTC)
            )
            .returning(AuthFlow.code_verifier, AuthFlow.nonce, AuthFlow.redirect_after)
        )
    ).one_or_none()
    if flow is None:
        return RedirectResponse("/sign-in?error=expired", status_code=302)
    try:
        claims = await google_of(request).complete(
            code=code,
            code_verifier=flow.code_verifier,
            nonce=flow.nonce,
            redirect_uri=redirect_uri(settings),
        )
    except DomainError:
        await audit.record(db, "auth.sign_in_failed", org_id=None, metadata={}, meta=meta)
        return RedirectResponse("/sign-in?error=failed", status_code=302)
    token = await _start_session(db, settings, claims, meta)
    if token is None:
        return RedirectResponse("/request-access", status_code=302)
    response = RedirectResponse(flow.redirect_after, status_code=302)
    set_session_cookies(response, settings, token)
    return response


@dev_router.post(
    "/dev-login", dependencies=[Depends(public), Depends(limit)], response_model=SignedInOut
)
async def dev_login(request: Request, db: DB, meta: Meta, body: DevLogin) -> Response:
    """Local-only sign-in. Registered only when ATLAS_ENV=local and ATLAS_DEV_LOGIN=true."""
    settings = settings_of(request)
    claims = IdentityClaims(
        provider="dev", subject=str(body.email).lower(), email=body.email, name=body.name
    )
    token = await _start_session(db, settings, claims, meta)
    if token is None:
        return JSONResponse(SignedInOut(redirect="/request-access").model_dump())
    response = Response(
        content=SignedInOut(redirect=DEFAULT_NEXT).model_dump_json(),
        media_type="application/json",
    )
    set_session_cookies(response, settings, token)
    return response


@router.post("/logout", status_code=204)
async def logout(request: Request, db: DB, who: SignedIn, meta: Meta) -> Response:
    principal, _ = who
    token = request.cookies.get(SESSION_COOKIE, "")
    await sessions.revoke(db, token)
    await audit.record(
        db, "auth.sign_out", org_id=principal.org_id, actor_user_id=principal.user_id, meta=meta
    )
    response = Response(status_code=204)
    clear_session_cookies(response, settings_of(request))
    return response
