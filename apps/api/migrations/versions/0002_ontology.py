# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Ontology: licences, sources, entity types, entities (PostGIS), aliases, external IDs,
hierarchy (closure table), units, unit conversions, commodity taxonomy, metrics.

Global data (no org_id). atlas_app may only read it; atlas_worker writes it.
Types, units, commodities and metrics are rows loaded from YAML (`atlas seed reference`),
never enums, so a new lens needs no migration (Part 4).
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"

UPGRADE = r"""
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'atlas_worker') THEN
    RAISE EXCEPTION 'role atlas_worker must exist before migrating (see infra/db/00-roles.sql)';
  END IF;
END $$;

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ------------------------------------------------------------------ licences, sources
CREATE TABLE licence_records (
  id               text PRIMARY KEY,
  name             text NOT NULL,
  url              text,
  tier             text CHECK (tier IN ('A', 'B', 'C')),
  commercial_use   boolean,
  display          boolean,
  derived_use      boolean,
  redistribution   boolean,
  attribution      text,
  reviewed_on      date,
  reviewer         text,
  notes            text NOT NULL DEFAULT '',
  updated_at       timestamptz NOT NULL DEFAULT now()
);

-- Part 5: "A dataset without a complete record cannot be published to customers."
-- Complete = every field answered, and display allowed.
CREATE VIEW licence_publishable AS
  SELECT id FROM licence_records
   WHERE url IS NOT NULL AND tier IS NOT NULL AND commercial_use IS NOT NULL
     AND display IS TRUE AND derived_use IS NOT NULL AND redistribution IS NOT NULL
     AND attribution IS NOT NULL AND reviewed_on IS NOT NULL AND reviewer IS NOT NULL;

CREATE TABLE data_sources (
  id            text PRIMARY KEY,
  name          text NOT NULL,
  publisher     text NOT NULL,
  homepage_url  text,
  licence_id    text REFERENCES licence_records (id),
  is_demo       boolean NOT NULL DEFAULT false,
  description   text NOT NULL DEFAULT '',
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- Sources whose rows may reach customers: demo sources are always shown (with a DEMO
-- badge); real sources only with a complete, display-allowed licence.
CREATE VIEW sources_visible AS
  SELECT s.* FROM data_sources s
   WHERE s.is_demo OR s.licence_id IN (SELECT id FROM licence_publishable);

-- ------------------------------------------------------------------------ ontology
CREATE TABLE entity_types (
  id                  text PRIMARY KEY,
  name                text NOT NULL,
  plural              text NOT NULL,
  description         text NOT NULL DEFAULT '',
  geometry_kind       text NOT NULL CHECK (geometry_kind IN ('point', 'line', 'polygon', 'none')),
  allowed_attributes  jsonb NOT NULL DEFAULT '{}',
  is_geography        boolean NOT NULL DEFAULT false,
  map_layer           boolean NOT NULL DEFAULT false,
  sort_order          integer NOT NULL DEFAULT 100
);

CREATE TABLE entities (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  type_id     text NOT NULL REFERENCES entity_types (id),
  name        text NOT NULL,
  country_id  uuid REFERENCES entities (id),
  parent_id   uuid REFERENCES entities (id),
  geom        geometry(Geometry, 4326),
  -- Simplified copy for low-zoom tiles; points and lines are kept as-is.
  geom_low    geometry(Geometry, 4326) GENERATED ALWAYS AS (
                CASE WHEN ST_Dimension(geom) = 2 THEN ST_SimplifyPreserveTopology(geom, 0.02)
                     ELSE geom END) STORED,
  label_point geometry(Point, 4326),
  metadata    jsonb NOT NULL DEFAULT '{}',
  source_id   text NOT NULL REFERENCES data_sources (id),
  natural_key text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (source_id, natural_key)
);
CREATE INDEX entities_type_idx ON entities (type_id);
CREATE INDEX entities_country_idx ON entities (country_id);
CREATE INDEX entities_parent_idx ON entities (parent_id);
CREATE INDEX entities_geom_idx ON entities USING gist (geom);
CREATE INDEX entities_geom_low_idx ON entities USING gist (geom_low);
CREATE INDEX entities_geog_idx ON entities USING gist ((label_point::geography));
-- Distance index for points and lines only: casting full-resolution country polygons to
-- geography is expensive and nearby queries never measure to areas.
CREATE INDEX entities_geom_geog_idx ON entities USING gist ((geom::geography))
  WHERE ST_Dimension(geom) < 2;

-- Where to put a label or measure from: inside a polygon, halfway along a line.
CREATE FUNCTION atlas_label_point(g geometry) RETURNS geometry LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE ST_Dimension(g)
           WHEN 1 THEN ST_LineInterpolatePoint(ST_LineMerge(g), 0.5)
           WHEN 2 THEN ST_PointOnSurface(g)
           ELSE g END
$$;
CREATE INDEX entities_name_trgm_idx ON entities USING gin (name gin_trgm_ops);

CREATE TABLE entity_aliases (
  entity_id  uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
  alias      citext NOT NULL,
  kind       text NOT NULL DEFAULT 'name' CHECK (kind IN ('name', 'abbreviation', 'local', 'code')),
  PRIMARY KEY (entity_id, alias)
);
CREATE INDEX entity_aliases_trgm_idx ON entity_aliases USING gin ((alias::text) gin_trgm_ops);
CREATE INDEX entity_aliases_alias_idx ON entity_aliases (alias);

CREATE TABLE entity_external_ids (
  entity_id  uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
  scheme     text NOT NULL,
  value      text NOT NULL,
  PRIMARY KEY (scheme, value)
);
CREATE INDEX entity_external_ids_entity_idx ON entity_external_ids (entity_id);

-- Closure table: every (ancestor, descendant) pair with its depth, kept by trigger.
CREATE TABLE entity_hierarchy (
  ancestor_id    uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
  descendant_id  uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
  depth          integer NOT NULL CHECK (depth >= 0),
  PRIMARY KEY (ancestor_id, descendant_id)
);
CREATE INDEX entity_hierarchy_desc_idx ON entity_hierarchy (descendant_id);

CREATE FUNCTION atlas_entity_hierarchy_sync() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.parent_id IS NOT DISTINCT FROM OLD.parent_id THEN
    RETURN NEW;
  END IF;
  IF NEW.parent_id = NEW.id OR NEW.parent_id IS NOT NULL AND EXISTS (
       SELECT 1 FROM entity_hierarchy WHERE ancestor_id = NEW.id AND descendant_id = NEW.parent_id) THEN
    RAISE EXCEPTION 'entity % cannot be its own ancestor', NEW.id;
  END IF;
  IF TG_OP = 'UPDATE' THEN
    -- Detach the subtree from its old ancestors.
    DELETE FROM entity_hierarchy h
     USING entity_hierarchy sub, entity_hierarchy sup
     WHERE sub.ancestor_id = NEW.id AND h.descendant_id = sub.descendant_id
       AND sup.descendant_id = NEW.id AND sup.depth > 0 AND h.ancestor_id = sup.ancestor_id;
  ELSE
    INSERT INTO entity_hierarchy VALUES (NEW.id, NEW.id, 0);
  END IF;
  IF NEW.parent_id IS NOT NULL THEN
    INSERT INTO entity_hierarchy (ancestor_id, descendant_id, depth)
      SELECT sup.ancestor_id, sub.descendant_id, sup.depth + sub.depth + 1
        FROM entity_hierarchy sup, entity_hierarchy sub
       WHERE sup.descendant_id = NEW.parent_id AND sub.ancestor_id = NEW.id;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER entities_hierarchy AFTER INSERT OR UPDATE OF parent_id ON entities
  FOR EACH ROW EXECUTE FUNCTION atlas_entity_hierarchy_sync();

-- --------------------------------------------------------------- units, commodities
CREATE TABLE units (
  id         text PRIMARY KEY,
  name       text NOT NULL,
  dimension  text NOT NULL,
  symbol     text NOT NULL
);

-- Directed conversion factors: value_in_to = value_in_from * factor. A commodity-specific
-- row (e.g. barrels to tonnes of crude) wins over a generic one.
CREATE TABLE unit_conversions (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  from_unit     text NOT NULL REFERENCES units (id),
  to_unit       text NOT NULL REFERENCES units (id),
  factor        double precision NOT NULL CHECK (factor > 0),
  commodity_id  uuid REFERENCES entities (id),
  citation      text NOT NULL,
  approximate   boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX unit_conversions_uq
  ON unit_conversions (from_unit, to_unit, coalesce(commodity_id, '00000000-0000-0000-0000-000000000000'));

CREATE TABLE commodity_taxonomy (
  entity_id            uuid PRIMARY KEY REFERENCES entities (id) ON DELETE CASCADE,
  class                text NOT NULL,
  parent_commodity_id  uuid REFERENCES entities (id),
  canonical_unit       text NOT NULL REFERENCES units (id)
);

-- ------------------------------------------------------------------------- metrics
CREATE TABLE metrics (
  id               text PRIMARY KEY,
  name             text NOT NULL,
  description      text NOT NULL,
  domain           text NOT NULL,
  kind             text NOT NULL
                   CHECK (kind IN ('physical_flow', 'stock', 'price', 'index', 'rate', 'activity')),
  unit_id          text NOT NULL REFERENCES units (id),
  frequency        text NOT NULL CHECK (frequency IN ('daily', 'weekly', 'monthly', 'quarterly', 'annual')),
  aggregation      text NOT NULL CHECK (aggregation IN ('sum', 'mean', 'last', 'max', 'min')),
  geography_level  text NOT NULL,
  methodology      text NOT NULL,
  good_direction   text NOT NULL CHECK (good_direction IN ('up', 'down', 'neutral')),
  importance       smallint NOT NULL CHECK (importance BETWEEN 1 AND 5),
  commodity_id     uuid REFERENCES entities (id)
);

-- --------------------------------------------------------------------------- grants
GRANT SELECT ON licence_records, data_sources, entity_types, entities, entity_aliases,
  entity_external_ids, entity_hierarchy, units, unit_conversions, commodity_taxonomy, metrics,
  licence_publishable, sources_visible TO atlas_app;
GRANT USAGE ON SCHEMA public TO atlas_worker;
GRANT SELECT ON alembic_version TO atlas_worker;
GRANT SELECT, INSERT, UPDATE, DELETE ON licence_records, data_sources, entity_types, entities,
  entity_aliases, entity_external_ids, units, unit_conversions, commodity_taxonomy, metrics
  TO atlas_worker;
GRANT SELECT ON entity_hierarchy, licence_publishable, sources_visible TO atlas_worker;
"""

DOWNGRADE = r"""
DROP TABLE IF EXISTS metrics, commodity_taxonomy, unit_conversions, units, entity_hierarchy,
  entity_external_ids, entity_aliases, entities, entity_types CASCADE;
DROP VIEW IF EXISTS sources_visible, licence_publishable;
DROP TABLE IF EXISTS data_sources, licence_records CASCADE;
DROP FUNCTION IF EXISTS atlas_entity_hierarchy_sync(), atlas_label_point(geometry);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
