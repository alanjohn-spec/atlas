# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The curated causal graph (Part 6): nodes bound to metrics, evidenced edges, evidence with
its quotes and last verification, and the candidate review queue the correlation engine feeds.

Only `causal_edges_published` is read by the product: an edge appears there only with at least
one evidence link and inside its validity window. Candidates are never published by code."""

from __future__ import annotations

from alembic import op

revision = "0008"
down_revision = "0007"

UPGRADE = r"""
CREATE TABLE causal_nodes (
  id           text PRIMARY KEY,
  name         text NOT NULL,
  kind         text NOT NULL CHECK (kind IN ('price', 'stock', 'flow', 'concept', 'event')),
  country      text,
  metric_ids   text[] NOT NULL DEFAULT '{}',
  commodity_keys text[] NOT NULL DEFAULT '{}',
  description  text
);

CREATE TABLE causal_evidence (
  id              text PRIMARY KEY,
  title           text NOT NULL,
  publisher       text NOT NULL,
  url             text NOT NULL CHECK (url LIKE 'https://%'),
  accessed_on     date NOT NULL,
  quotes          text[] NOT NULL CHECK (cardinality(quotes) > 0),
  last_checked_at timestamptz,
  last_check_ok   boolean
);

CREATE TABLE causal_edges (
  id                 text PRIMARY KEY,
  from_node          text NOT NULL REFERENCES causal_nodes (id),
  to_node            text NOT NULL REFERENCES causal_nodes (id),
  relationship_class text NOT NULL CHECK (relationship_class IN ('DOCUMENTED_CAUSAL', 'CAUSAL_HYPOTHESIS')),
  sign               smallint NOT NULL CHECK (sign IN (-1, 1)),
  lag_days_min       integer NOT NULL CHECK (lag_days_min >= 0),
  lag_days_max       integer NOT NULL,
  strength           text NOT NULL CHECK (strength IN ('strong', 'moderate', 'weak')),
  scope              text NOT NULL,
  confidence         text NOT NULL CHECK (confidence IN ('high', 'medium', 'low')),
  methodology        text NOT NULL,
  valid_from         date,
  valid_to           date,
  rules_version      text NOT NULL,
  CHECK (from_node <> to_node),
  CHECK (lag_days_max >= lag_days_min),
  UNIQUE (from_node, to_node)
);

CREATE TABLE causal_edge_evidence (
  edge_id      text NOT NULL REFERENCES causal_edges (id) ON DELETE CASCADE,
  evidence_id  text NOT NULL REFERENCES causal_evidence (id),
  PRIMARY KEY (edge_id, evidence_id)
);

-- An edge without evidence can never reach the product.
CREATE VIEW causal_edges_published AS
  SELECT e.* FROM causal_edges e
   WHERE EXISTS (SELECT 1 FROM causal_edge_evidence x WHERE x.edge_id = e.id)
     AND (e.valid_from IS NULL OR e.valid_from <= current_date)
     AND (e.valid_to IS NULL OR e.valid_to >= current_date);

CREATE TABLE relationship_candidates (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  leader_series_id   uuid NOT NULL REFERENCES series (id) ON DELETE CASCADE,
  follower_series_id uuid NOT NULL REFERENCES series (id) ON DELETE CASCADE,
  from_node          text NOT NULL REFERENCES causal_nodes (id),
  to_node            text NOT NULL REFERENCES causal_nodes (id),
  r_pearson          double precision NOT NULL,
  lag                integer NOT NULL,
  frequency          text NOT NULL,
  n                  integer NOT NULL,
  status             text NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending', 'accepted_for_curation', 'rejected')),
  note               text,
  decided_by         uuid REFERENCES users (id),
  decided_at         timestamptz,
  suggested_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (from_node, to_node)
);

GRANT SELECT ON causal_nodes, causal_evidence, causal_edges, causal_edge_evidence,
  causal_edges_published, relationship_candidates TO atlas_app;
GRANT UPDATE (status, note, decided_by, decided_at) ON relationship_candidates TO atlas_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON causal_nodes, causal_evidence, causal_edges,
  causal_edge_evidence, relationship_candidates TO atlas_worker;
GRANT SELECT ON causal_edges_published TO atlas_worker;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(
        "DROP VIEW IF EXISTS causal_edges_published; DROP TABLE IF EXISTS relationship_candidates, "
        "causal_edge_evidence, causal_edges, causal_evidence, causal_nodes"
    )
