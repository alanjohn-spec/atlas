# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Typed causal edges and located nodes (causation-map plan, increment D13).

An edge gets a type that says what kind of link it is (a physical supply, a transit through a
chokepoint, price transmission, a policy gate, an exposure, a substitute) and `params`: named
ranges (low, high, unit, the evidence they come from) that the propagation engine draws from.
Existing edges become 'influences'. A node may point at a map entity (a chokepoint, country,
state or company) and gains kinds for places, assets, companies, consumer groups and gates."""

from __future__ import annotations

from alembic import op

revision = "0014"
down_revision = "0013"

EDGE_TYPES = (
    "'influences', 'supplies', 'transits', 'stores', 'prices_into', 'gated_by', 'exposes', "
    "'substitutes_for', 'grade_compatible'"
)
NODE_KINDS = (
    "'price', 'stock', 'flow', 'concept', 'event', 'place', 'asset', 'company', 'consumer', 'gate'"
)

UPGRADE = f"""
ALTER TABLE causal_nodes DROP CONSTRAINT causal_nodes_kind_check;
ALTER TABLE causal_nodes ADD CONSTRAINT causal_nodes_kind_check CHECK (kind IN ({NODE_KINDS}));
ALTER TABLE causal_nodes ADD COLUMN entity_id uuid REFERENCES entities (id) ON DELETE SET NULL;

ALTER TABLE causal_edges ADD COLUMN edge_type text NOT NULL DEFAULT 'influences'
  CHECK (edge_type IN ({EDGE_TYPES}));
ALTER TABLE causal_edges ADD COLUMN params jsonb NOT NULL DEFAULT '{{}}'::jsonb;

-- The published view was created with the old column list; rebuild it with the new ones.
DROP VIEW causal_edges_published;
CREATE VIEW causal_edges_published AS
  SELECT e.* FROM causal_edges e
   WHERE EXISTS (SELECT 1 FROM causal_edge_evidence x WHERE x.edge_id = e.id)
     AND (e.valid_from IS NULL OR e.valid_from <= current_date)
     AND (e.valid_to IS NULL OR e.valid_to >= current_date);
GRANT SELECT ON causal_edges_published TO atlas_app, atlas_worker;
"""

DOWNGRADE = """
DROP VIEW causal_edges_published;
ALTER TABLE causal_edges DROP COLUMN params, DROP COLUMN edge_type;
ALTER TABLE causal_nodes DROP COLUMN entity_id;
ALTER TABLE causal_nodes DROP CONSTRAINT causal_nodes_kind_check;
ALTER TABLE causal_nodes ADD CONSTRAINT causal_nodes_kind_check
  CHECK (kind IN ('price', 'stock', 'flow', 'concept', 'event'));
CREATE VIEW causal_edges_published AS
  SELECT e.* FROM causal_edges e
   WHERE EXISTS (SELECT 1 FROM causal_edge_evidence x WHERE x.edge_id = e.id)
     AND (e.valid_from IS NULL OR e.valid_from <= current_date)
     AND (e.valid_to IS NULL OR e.valid_to >= current_date);
GRANT SELECT ON causal_edges_published TO atlas_app, atlas_worker;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
