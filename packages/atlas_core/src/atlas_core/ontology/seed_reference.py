# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Load reference YAML into the database (idempotent): licences, sources, entity types,
units, conversions, commodities (as entities with a taxonomy) and metrics."""

from __future__ import annotations

import json
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.reference import Reference

REFERENCE_SOURCE = "atlas_reference"


async def seed_reference(db: AsyncSession, ref: Reference) -> dict[str, int]:
    for lic in ref.sources.licences:
        await db.execute(
            text(
                """
                INSERT INTO licence_records (id, name, url, tier, commercial_use, display,
                  derived_use, redistribution, attribution, reviewed_on, reviewer, personal_use,
                  notes)
                VALUES (:id, :name, :url, :tier, :commercial_use, :display, :derived_use,
                  :redistribution, :attribution, :reviewed_on, :reviewer, :personal_use, :notes)
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, url = EXCLUDED.url,
                  tier = EXCLUDED.tier, commercial_use = EXCLUDED.commercial_use,
                  display = EXCLUDED.display, derived_use = EXCLUDED.derived_use,
                  redistribution = EXCLUDED.redistribution, attribution = EXCLUDED.attribution,
                  reviewed_on = EXCLUDED.reviewed_on, reviewer = EXCLUDED.reviewer,
                  personal_use = EXCLUDED.personal_use,
                  notes = EXCLUDED.notes, updated_at = now()
                """
            ),
            lic.model_dump(),
        )
    for src in ref.sources.sources:
        await db.execute(
            text(
                """
                INSERT INTO data_sources (id, name, publisher, homepage_url, licence_id, is_demo,
                  description)
                VALUES (:id, :name, :publisher, :homepage_url, :licence, :is_demo, :description)
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name,
                  publisher = EXCLUDED.publisher, homepage_url = EXCLUDED.homepage_url,
                  licence_id = EXCLUDED.licence_id, is_demo = EXCLUDED.is_demo,
                  description = EXCLUDED.description
                """
            ),
            src.model_dump(),
        )
    # A licence renamed or removed in the YAML must not linger in Admin as a stale record.
    # One still referenced (a dataset not yet re-synced) stays until the next seed.
    await db.execute(
        text(
            """
            DELETE FROM licence_records l
             WHERE NOT (l.id = ANY(:ids))
               AND NOT EXISTS (SELECT 1 FROM data_sources s WHERE s.licence_id = l.id)
               AND NOT EXISTS (SELECT 1 FROM datasets d WHERE d.licence_id = l.id)
            """
        ),
        {"ids": [lic.id for lic in ref.sources.licences]},
    )
    for t in ref.entity_types:
        await db.execute(
            text(
                """
                INSERT INTO entity_types (id, name, plural, description, geometry_kind,
                  allowed_attributes, is_geography, map_layer, sort_order)
                VALUES (:id, :name, :plural, :description, :geometry_kind,
                  CAST(:allowed_attributes AS jsonb), :is_geography, :map_layer, :sort_order)
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, plural = EXCLUDED.plural,
                  description = EXCLUDED.description, geometry_kind = EXCLUDED.geometry_kind,
                  allowed_attributes = EXCLUDED.allowed_attributes,
                  is_geography = EXCLUDED.is_geography, map_layer = EXCLUDED.map_layer,
                  sort_order = EXCLUDED.sort_order
                """
            ),
            {**t.model_dump(), "allowed_attributes": json.dumps(t.allowed_attributes)},
        )
    for u in ref.units.units:
        await db.execute(
            text(
                "INSERT INTO units (id, name, dimension, symbol) VALUES (:id, :name, :dimension, "
                ":symbol) ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, "
                "dimension = EXCLUDED.dimension, symbol = EXCLUDED.symbol"
            ),
            u.model_dump(),
        )

    for region in ref.market_regions:
        await upsert_entity(
            db,
            EntityWrite(
                source_id=REFERENCE_SOURCE,
                natural_key=f"market:{region.key}",
                type_id="instrument",
                name=region.name,
                metadata={"key": region.key},
                external_ids=[("atlas_market", region.key)],
            ),
        )

    commodity_ids: dict[str, UUID] = {}
    for c in sorted(ref.commodities, key=lambda c: c.parent is not None):
        commodity_ids[c.key] = await upsert_entity(
            db,
            EntityWrite(
                source_id=REFERENCE_SOURCE,
                natural_key=f"commodity:{c.key}",
                type_id="commodity",
                name=c.name,
                parent_id=commodity_ids.get(c.parent) if c.parent else None,
                metadata={"key": c.key, **({"market": c.market} if c.market else {})},
                aliases=[(a, "name") for a in c.aliases],
                external_ids=[("atlas_commodity", c.key)],
            ),
        )
        await db.execute(
            text(
                "INSERT INTO commodity_taxonomy (entity_id, class, parent_commodity_id, "
                "canonical_unit) VALUES (:id, :cls, :parent, :unit) ON CONFLICT (entity_id) DO "
                "UPDATE SET class = EXCLUDED.class, parent_commodity_id = "
                "EXCLUDED.parent_commodity_id, canonical_unit = EXCLUDED.canonical_unit"
            ),
            {
                "id": commodity_ids[c.key],
                "cls": c.class_,
                "parent": commodity_ids.get(c.parent) if c.parent else None,
                "unit": c.unit,
            },
        )

    await db.execute(text("DELETE FROM unit_conversions"))
    for conv in ref.units.conversions:
        await db.execute(
            text(
                "INSERT INTO unit_conversions (from_unit, to_unit, factor, commodity_id, citation, "
                "approximate) VALUES (:f, :t, :factor, :commodity, :citation, :approximate)"
            ),
            {
                "f": conv.from_,
                "t": conv.to,
                "factor": conv.factor,
                "commodity": commodity_ids[conv.commodity] if conv.commodity else None,
                "citation": conv.citation,
                "approximate": conv.approximate,
            },
        )

    for m in ref.metrics:
        await db.execute(
            text(
                """
                INSERT INTO metrics (id, name, description, domain, kind, unit_id, frequency,
                  aggregation, geography_level, methodology, good_direction, importance,
                  commodity_id)
                VALUES (:id, :name, :description, :domain, :kind, :unit, :frequency, :aggregation,
                  :geography_level, :methodology, :good_direction, :importance, :commodity_id)
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name,
                  description = EXCLUDED.description, domain = EXCLUDED.domain,
                  kind = EXCLUDED.kind, unit_id = EXCLUDED.unit_id,
                  frequency = EXCLUDED.frequency, aggregation = EXCLUDED.aggregation,
                  geography_level = EXCLUDED.geography_level,
                  methodology = EXCLUDED.methodology, good_direction = EXCLUDED.good_direction,
                  importance = EXCLUDED.importance, commodity_id = EXCLUDED.commodity_id
                """
            ),
            {
                **m.model_dump(exclude={"commodity"}),
                "commodity_id": commodity_ids[m.commodity] if m.commodity else None,
            },
        )
    return {
        "licences": len(ref.sources.licences),
        "sources": len(ref.sources.sources),
        "entity_types": len(ref.entity_types),
        "units": len(ref.units.units),
        "conversions": len(ref.units.conversions),
        "commodities": len(ref.commodities),
        "market_regions": len(ref.market_regions),
        "metrics": len(ref.metrics),
    }
