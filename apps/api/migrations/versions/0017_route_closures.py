# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""What closing each chokepoint does to the routed crude flows (plan D15, transit closures).

Computed with the route exposure (`atlas routes exposure`): of the crude that normally passes
a chokepoint, how much can reroute and how many days longer it sails, and how much has no sea
route at all. Derived from personal-use data, so read through `sources_visible`."""

from __future__ import annotations

from alembic import op

revision = "0017"
down_revision = "0016"

UPGRADE = """
CREATE TABLE route_closures (
  passage        text PRIMARY KEY,  -- chokepoint key, e.g. chokepoint5 (Malacca)
  crude_kt       double precision NOT NULL CHECK (crude_kt >= 0),  -- 12 months through it
  rerouted_kt    double precision NOT NULL CHECK (rerouted_kt >= 0),
  blocked_kt     double precision NOT NULL CHECK (blocked_kt >= 0),
  added_days     double precision NOT NULL CHECK (added_days >= 0),  -- tonne-weighted, rerouted
  importers      integer NOT NULL,
  period_from    date NOT NULL,
  period_to      date NOT NULL,
  source_id      text NOT NULL REFERENCES data_sources (id),
  computed_at    timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT ON route_closures TO atlas_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON route_closures TO atlas_worker;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS route_closures")
