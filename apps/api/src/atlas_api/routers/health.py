# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Liveness and readiness."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text

from atlas_api.deps import DB, public

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: str
    migration: str | None = None


@router.get("/health", dependencies=[Depends(public)])
async def health() -> Health:
    return Health(status="ok")


@router.get("/ready", dependencies=[Depends(public)])
async def ready(db: DB) -> Health:
    version = await db.scalar(text("SELECT version_num FROM alembic_version"))
    return Health(status="ready", migration=version)
