# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Route closures carry the normal voyage days of what passes (completion plan E13): the
tonne-weighted days at sea of the flows through each chokepoint, and a 'fleet' row for all
routed flows, so a detour's extra tanker-days can be set against the normal total."""

from __future__ import annotations

from alembic import op

revision = "0022"
down_revision = "0021"

UPGRADE = """
ALTER TABLE route_closures ADD COLUMN base_days double precision NOT NULL DEFAULT 0
  CHECK (base_days >= 0);
"""

DOWNGRADE = """
DELETE FROM route_closures WHERE passage = 'fleet';
ALTER TABLE route_closures DROP COLUMN base_days;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
