# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Route exposure from both ends: an importer's crude by the chokepoints it passes (existing
rows), and an exporter's crude by the chokepoints it passes on the way out (new). The export
side covers only exports to the importers ATLAS routes."""

from __future__ import annotations

from alembic import op

revision = "0019"
down_revision = "0018"

UPGRADE = """
ALTER TABLE route_exposure RENAME COLUMN importer_id TO country_id;
ALTER TABLE route_exposure ADD COLUMN side text NOT NULL DEFAULT 'import'
  CHECK (side IN ('import', 'export'));
ALTER TABLE route_exposure DROP CONSTRAINT route_exposure_pkey;
ALTER TABLE route_exposure ADD PRIMARY KEY (country_id, side, passage);
"""

DOWNGRADE = """
DELETE FROM route_exposure WHERE side = 'export';
ALTER TABLE route_exposure DROP CONSTRAINT route_exposure_pkey;
ALTER TABLE route_exposure DROP COLUMN side;
ALTER TABLE route_exposure RENAME COLUMN country_id TO importer_id;
ALTER TABLE route_exposure ADD PRIMARY KEY (importer_id, passage);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
