# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI

from atlas_api import errors, middleware
from atlas_api.routers import (
    account,
    admin,
    ask,
    auth,
    data,
    health,
    impact,
    mcp,
    me,
    organizations,
    signals,
    watchlists,
    world,
)
from atlas_core.accounts.providers.base import AuthProvider
from atlas_core.accounts.providers.google import GoogleProvider
from atlas_core.config import Settings
from atlas_core.db.engine import Database

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None, *, google: AuthProvider | None = None) -> FastAPI:
    settings = settings or Settings()
    http = httpx.AsyncClient()
    if google is None and settings.google_enabled:
        google = GoogleProvider(
            settings.google_client_id, settings.google_client_secret.get_secret_value(), http
        )
    database = Database(settings.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await http.aclose()
        await database.dispose()

    local = settings.env == "local"
    app = FastAPI(
        title="ATLAS API",
        version="0.1.0",
        lifespan=lifespan,
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs" if local else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.database = database
    app.state.google = google

    errors.install(app)
    middleware.install(app, settings)

    api = APIRouter(prefix=API_PREFIX)
    routers = (
        health,
        auth,
        me,
        organizations,
        account,
        world,
        data,
        signals,
        impact,
        ask,
        mcp,
        watchlists,
        admin,
    )
    for module in routers:
        api.include_router(module.router)
    if settings.dev_login and local:  # Settings already refuses dev_login outside local
        api.include_router(auth.dev_router)
    app.include_router(api)
    return app


def app() -> FastAPI:
    r"""Entry point: \`uvicorn --factory atlas_api.main:app\`."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    return create_app()
