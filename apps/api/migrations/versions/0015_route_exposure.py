# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Route exposure: each importer's crude imports by the chokepoints they pass (plan C12).

Computed by `atlas routes exposure` from UN Comtrade flows by origin, PortWatch port tonnage and
the sea router, and stored so the map can show it without routing on every request. It is
derived from personal-use data, so it carries that source and is read through
`sources_visible`: customers see nothing until those licences change."""

from __future__ import annotations

from alembic import op

revision = "0015"
down_revision = "0014"

UPGRADE = """
CREATE TABLE route_exposure (
  importer_id    uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,
  passage        text NOT NULL,  -- a chokepoint key (chokepoint6), or 'pipeline' / 'unrouted'
  period_from    date NOT NULL,
  period_to      date NOT NULL,
  crude_kt       double precision NOT NULL CHECK (crude_kt >= 0),
  share          double precision NOT NULL CHECK (share >= 0 AND share <= 1),
  source_id      text NOT NULL REFERENCES data_sources (id),
  computed_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (importer_id, passage)
);

GRANT SELECT ON route_exposure TO atlas_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON route_exposure TO atlas_worker;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS route_exposure")
