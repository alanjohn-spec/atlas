# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Organization API keys: hashed at rest, shown once, scoped, revocable (Part 3)."""

from __future__ import annotations

from uuid import UUID, uuid4

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.accounts import audit
from atlas_core.accounts.audit import RequestMeta
from atlas_core.accounts.policy import Principal, Role
from atlas_core.accounts.schemas import ApiKeyCreate, ApiKeyCreated, ApiKeyOut
from atlas_core.accounts.tokens import API_KEY_PREFIX, hash_token, new_api_key
from atlas_core.db.models import ApiKey
from atlas_core.db.tenant import TenantContext
from atlas_core.entitlements.service import Feature, require_feature
from atlas_core.errors import NotFoundError


def _out(k: ApiKey) -> ApiKeyOut:
    return ApiKeyOut(
        id=k.id,
        name=k.name,
        prefix=k.prefix,
        scopes=list(k.scopes),
        created_at=k.created_at,
        last_used_at=k.last_used_at,
        revoked_at=k.revoked_at,
    )


async def list_keys(db: AsyncSession, tenant: TenantContext) -> list[ApiKeyOut]:
    rows = await db.scalars(
        select(ApiKey).where(ApiKey.org_id == tenant.org_id).order_by(ApiKey.created_at.desc())
    )
    return [_out(k) for k in rows.all()]


async def create_key(
    db: AsyncSession, principal: Principal, body: ApiKeyCreate, meta: RequestMeta
) -> ApiKeyCreated:
    tenant = principal.tenant
    await require_feature(db, tenant, Feature.API_ACCESS)
    if "mcp" in body.scopes:
        await require_feature(db, tenant, Feature.MCP_ACCESS)
    secret, prefix = new_api_key()
    key_id = uuid4()
    await db.execute(
        insert(ApiKey).values(
            id=key_id,
            org_id=tenant.org_id,
            name=body.name,
            prefix=prefix,
            key_hash=hash_token(secret),
            scopes=sorted(set(body.scopes)),
            created_by=principal.user_id,
        )
    )
    await audit.record(
        db,
        "api_key.created",
        org_id=tenant.org_id,
        actor_user_id=principal.user_id,
        target_type="api_key",
        target_id=str(key_id),
        metadata={"name": body.name, "prefix": prefix, "scopes": sorted(set(body.scopes))},
        meta=meta,
    )
    key = await db.scalar(select(ApiKey).where(ApiKey.id == key_id))
    assert key is not None  # noqa: S101 - inserted in this transaction
    return ApiKeyCreated(key=_out(key), secret=secret)


async def revoke_key(
    db: AsyncSession, principal: Principal, key_id: UUID, meta: RequestMeta
) -> None:
    result = await db.execute(
        update(ApiKey)
        .where(ApiKey.id == key_id, ApiKey.org_id == principal.org_id, ApiKey.revoked_at.is_(None))
        .values(revoked_at=func.now())
        .returning(ApiKey.prefix)
    )
    prefix = result.scalar_one_or_none()
    if prefix is None:
        raise NotFoundError("API key not found.")
    await audit.record(
        db,
        "api_key.revoked",
        org_id=principal.org_id,
        actor_user_id=principal.user_id,
        target_type="api_key",
        target_id=str(key_id),
        metadata={"prefix": prefix},
        meta=meta,
    )


async def resolve(db: AsyncSession, presented: str) -> Principal | None:
    """Pre-tenant lookup through the SECURITY DEFINER function (ADR-0006)."""
    if not presented.startswith(f"{API_KEY_PREFIX}_"):
        return None
    row = (
        await db.execute(
            text("SELECT id, org_id, scopes FROM atlas_resolve_api_key(:h)"),
            {"h": hash_token(presented)},
        )
    ).one_or_none()
    if row is None:
        return None
    return Principal(org_id=row.org_id, role=Role.VIEWER, api_key_id=row.id)
