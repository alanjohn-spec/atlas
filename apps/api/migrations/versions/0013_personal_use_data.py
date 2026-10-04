# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Personal-use data: sources the product owner may look at for their own analysis, which no
customer may see (world equity indices from Yahoo Finance until a licensed feed replaces them).

Their licence has display = false, so it is never in `licence_publishable`. The visibility views
admit it only when the transaction sets `atlas.personal_data` to 'on', which the API does for
an operator's own browser session and nothing else (not API keys, not MCP). Unset means hidden,
so the worker and every customer path are unchanged."""

from __future__ import annotations

from alembic import op

revision = "0013"
down_revision = "0012"

DEMO_SHOWN = "coalesce(current_setting('atlas.show_demo', true), 'on') <> 'off'"
PERSONAL = (
    "(coalesce(current_setting('atlas.personal_data', true), 'off') = 'on' "
    "AND {col} IN (SELECT id FROM licence_records WHERE personal_use))"
)

UPGRADE = f"""
ALTER TABLE licence_records ADD COLUMN personal_use boolean NOT NULL DEFAULT false;

CREATE OR REPLACE VIEW sources_visible AS
  SELECT s.id, s.name, s.publisher, s.homepage_url, s.licence_id, s.is_demo, s.description,
         s.created_at
    FROM data_sources s
   WHERE CASE WHEN s.is_demo THEN {DEMO_SHOWN}
              ELSE s.licence_id IN (SELECT id FROM licence_publishable)
                   OR {PERSONAL.format(col="s.licence_id")} END;

CREATE OR REPLACE VIEW datasets_visible AS
  SELECT d.id, d.name, d.source_id, d.licence_id, d.cadence, d.frequency, d.country, d.is_demo,
         d.schedule, d.freshness, d.config_sha256, d.enabled, d.created_at, d.updated_at
    FROM datasets d
   WHERE d.enabled
     AND CASE WHEN d.is_demo THEN {DEMO_SHOWN}
              ELSE d.licence_id IN (SELECT id FROM licence_publishable)
                   OR {PERSONAL.format(col="d.licence_id")} END;
"""

DOWNGRADE = f"""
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

ALTER TABLE licence_records DROP COLUMN personal_use;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
