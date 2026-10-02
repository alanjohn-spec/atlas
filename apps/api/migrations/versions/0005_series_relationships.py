# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Statistical relationships between series (Part 4 rule 9, Part 6 rule 10): everything
needed to reproduce a "Moves with" result, including the vintage as-of and method version.
Never causal; causal edges live elsewhere (Slice 7)."""

from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"

UPGRADE = r"""
CREATE TABLE series_relationships (
  id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  leader_series_id  uuid NOT NULL REFERENCES series (id) ON DELETE CASCADE,
  follower_series_id uuid NOT NULL REFERENCES series (id) ON DELETE CASCADE,
  status            text NOT NULL CHECK (status IN ('discovered', 'not_significant', 'insufficient_data')),
  frequency         text NOT NULL,
  alignment         text NOT NULL,
  transformation    jsonb NOT NULL,
  lag               integer,
  r_pearson         double precision,
  r_spearman        double precision,
  ci_low            double precision,
  ci_high           double precision,
  n                 integer NOT NULL,
  n_effective       double precision NOT NULL,
  p_value           double precision,
  p_lag_adjusted    double precision,
  q_value           double precision,
  lag_profile       jsonb NOT NULL DEFAULT '[]',
  lag_margin        double precision,
  stable            boolean,
  block_r           jsonb NOT NULL DEFAULT '[]',
  methods_disagree  boolean NOT NULL DEFAULT false,
  period_start      date,
  period_end        date,
  vintage_as_of     timestamptz NOT NULL,
  pairs_tested      integer NOT NULL,
  method            text NOT NULL,
  params            jsonb NOT NULL,
  code_version      text NOT NULL,
  computed_at       timestamptz NOT NULL DEFAULT now(),
  UNIQUE (leader_series_id, follower_series_id, method)
);
CREATE INDEX series_relationships_follower_idx ON series_relationships (follower_series_id);

GRANT SELECT ON series_relationships TO atlas_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON series_relationships TO atlas_worker;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS series_relationships")
