# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Idempotent writes of entities (worker role only). Keyed by (source, natural_key), so a
re-run updates in place instead of duplicating."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from shapely import wkb
from shapely.geometry.base import BaseGeometry
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class EntityWrite(BaseModel):
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    source_id: str
    natural_key: str
    type_id: str
    name: str
    geometry: BaseGeometry | None = None
    country_id: UUID | None = None
    parent_id: UUID | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    aliases: list[tuple[str, str]] = Field(default_factory=list)  # (alias, kind)
    external_ids: list[tuple[str, str]] = Field(default_factory=list)  # (scheme, value)


_UPSERT = text(
    """
    INSERT INTO entities (type_id, name, country_id, parent_id, geom, label_point, metadata,
                          source_id, natural_key)
    VALUES (:type_id, :name, :country_id, :parent_id,
            ST_GeomFromWKB(CAST(:wkb AS bytea), 4326),
            atlas_label_point(ST_GeomFromWKB(CAST(:wkb AS bytea), 4326)),
            CAST(:metadata AS jsonb), :source_id, :natural_key)
    ON CONFLICT (source_id, natural_key) DO UPDATE SET
      type_id = EXCLUDED.type_id, name = EXCLUDED.name, country_id = EXCLUDED.country_id,
      parent_id = EXCLUDED.parent_id, geom = EXCLUDED.geom, label_point = EXCLUDED.label_point,
      metadata = EXCLUDED.metadata, updated_at = now()
    RETURNING id
    """
)


async def upsert_entity(db: AsyncSession, e: EntityWrite) -> UUID:
    entity_id: UUID = (
        await db.execute(
            _UPSERT,
            {
                "type_id": e.type_id,
                "name": e.name,
                "country_id": e.country_id,
                "parent_id": e.parent_id,
                "wkb": wkb.dumps(e.geometry) if e.geometry is not None else None,
                "metadata": json.dumps(e.metadata),
                "source_id": e.source_id,
                "natural_key": e.natural_key,
            },
        )
    ).scalar_one()
    await db.execute(text("DELETE FROM entity_aliases WHERE entity_id = :id"), {"id": entity_id})
    for alias, kind in dict.fromkeys(e.aliases):
        if alias.strip() and alias.strip().lower() != e.name.lower():
            await db.execute(
                text(
                    "INSERT INTO entity_aliases (entity_id, alias, kind) VALUES (:id, :a, :k) "
                    "ON CONFLICT DO NOTHING"
                ),
                {"id": entity_id, "a": alias.strip(), "k": kind},
            )
    for scheme, value in e.external_ids:
        await db.execute(
            text(
                "INSERT INTO entity_external_ids (entity_id, scheme, value) VALUES (:id, :s, :v) "
                "ON CONFLICT (scheme, value) DO UPDATE SET entity_id = EXCLUDED.entity_id"
            ),
            {"id": entity_id, "s": scheme, "v": value},
        )
    return entity_id


async def entity_id_by_external(db: AsyncSession, scheme: str, value: str) -> UUID | None:
    found: UUID | None = await db.scalar(
        text("SELECT entity_id FROM entity_external_ids WHERE scheme = :s AND value = :v"),
        {"s": scheme, "v": value},
    )
    return found
