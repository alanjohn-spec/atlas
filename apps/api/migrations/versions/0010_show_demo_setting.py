# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""DEMO visibility follows a per-transaction setting (`atlas.show_demo`). The API sets it to
'off' when ATLAS_SHOW_DEMO is false (the default outside local development), so every read path
that goes through the visibility views drops DEMO data at once. Unset means shown, which keeps
the worker and the test suite unchanged."""

from __future__ import annotations

from alembic import op

revision = "0010"
down_revision = "0009"

DEMO_SHOWN = "coalesce(current_setting('atlas.show_demo', true), 'on') <> 'off'"

UPGRADE = f"""
CREATE OR REPLACE VIEW sources_visible AS
  SELECT s.id, s.name, s.publisher, s.homepage_url, s.licence_id, s.is_demo, s.description,
         s.created_at
    FROM data_sources s
   WHERE CASE WHEN s.is_demo THEN {DEMO_SHOWN}
              ELSE s.licence_id IN (SELECT id FROM licence_publishable) END;

CREATE OR REPLACE VIEW datasets_visible AS
  SELECT d.id, d.name, d.source_id, d.licence_id, d.cadence, d.frequency, d.country, d.is_demo,
         d.schedule, d.freshness, d.config_sha256, d.enabled, d.created_at, d.updated_at
    FROM datasets d
   WHERE d.enabled
     AND CASE WHEN d.is_demo THEN {DEMO_SHOWN}
              ELSE d.licence_id IN (SELECT id FROM licence_publishable) END;
"""

DOWNGRADE = """
CREATE OR REPLACE VIEW sources_visible AS
  SELECT s.id, s.name, s.publisher, s.homepage_url, s.licence_id, s.is_demo, s.description,
         s.created_at
    FROM data_sources s
   WHERE s.is_demo OR s.licence_id IN (SELECT id FROM licence_publishable);

CREATE OR REPLACE VIEW datasets_visible AS
  SELECT d.id, d.name, d.source_id, d.licence_id, d.cadence, d.frequency, d.country, d.is_demo,
         d.schedule, d.freshness, d.config_sha256, d.enabled, d.created_at, d.updated_at
    FROM datasets d
   WHERE d.enabled AND (d.is_demo OR d.licence_id IN (SELECT id FROM licence_publishable));
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
