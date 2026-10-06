# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Route exposure and closures by commodity: crude oil (existing rows) and LNG."""

from __future__ import annotations

from alembic import op

revision = "0020"
down_revision = "0019"

UPGRADE = """
ALTER TABLE route_exposure ADD COLUMN commodity text NOT NULL DEFAULT 'crude'
  CHECK (commodity IN ('crude', 'lng'));
ALTER TABLE route_exposure DROP CONSTRAINT route_exposure_pkey;
ALTER TABLE route_exposure ADD PRIMARY KEY (country_id, commodity, side, passage);

ALTER TABLE route_closures ADD COLUMN commodity text NOT NULL DEFAULT 'crude'
  CHECK (commodity IN ('crude', 'lng'));
ALTER TABLE route_closures DROP CONSTRAINT route_closures_pkey;
ALTER TABLE route_closures ADD PRIMARY KEY (commodity, passage);
"""

DOWNGRADE = """
DELETE FROM route_exposure WHERE commodity <> 'crude';
DELETE FROM route_closures WHERE commodity <> 'crude';
ALTER TABLE route_closures DROP CONSTRAINT route_closures_pkey;
ALTER TABLE route_closures DROP COLUMN commodity;
ALTER TABLE route_closures ADD PRIMARY KEY (passage);
ALTER TABLE route_exposure DROP CONSTRAINT route_exposure_pkey;
ALTER TABLE route_exposure DROP COLUMN commodity;
ALTER TABLE route_exposure ADD PRIMARY KEY (country_id, side, passage);
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
