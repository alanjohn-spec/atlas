# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Signals (reproducible: method, window, baseline, parameters, code version, values),
signal clusters (related moves told as one story), and events (Part 4 rules 11-12)."""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"

UPGRADE = r"""
CREATE TABLE signal_clusters (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  headline      text NOT NULL,
  rationale     text NOT NULL,
  computed_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE signals (
  id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  series_id            uuid NOT NULL REFERENCES series (id) ON DELETE CASCADE,
  signal_type          text NOT NULL CHECK (signal_type IN ('PERCENT_CHANGE', 'ANOMALY', 'THRESHOLD',
                                                            'TREND', 'EVENT', 'RELATIONSHIP_CHANGE')),
  period_start         date NOT NULL,
  current_value        double precision NOT NULL,
  previous_value       double precision,
  baseline_value       double precision,
  abs_change           double precision,
  pct_change           double precision,
  score                double precision,
  robust_score         double precision,
  severity             text NOT NULL CHECK (severity IN ('high', 'notable', 'low', 'none')),
  direction            text NOT NULL CHECK (direction IN ('up', 'down', 'flat')),
  confidence           text NOT NULL CHECK (confidence IN ('high', 'medium', 'low')),
  basis                text NOT NULL CHECK (basis IN ('move', 'level')),
  baseline_definition  text NOT NULL,
  window_start         date,
  window_end           date,
  sample_size          integer NOT NULL,
  params               jsonb NOT NULL,
  method               text NOT NULL,
  code_version         text NOT NULL,
  headline             text NOT NULL,
  explanation          text NOT NULL,
  calculation          text NOT NULL,
  data_known_at        timestamptz NOT NULL,
  computed_at          timestamptz NOT NULL DEFAULT now(),
  cluster_id           uuid REFERENCES signal_clusters (id) ON DELETE SET NULL,
  superseded_by        uuid REFERENCES signals (id) ON DELETE SET NULL,
  revision_note        text
);
CREATE UNIQUE INDEX signals_current_uq ON signals (series_id, period_start, signal_type, method)
  WHERE superseded_by IS NULL;
CREATE INDEX signals_recent_idx ON signals (period_start DESC) WHERE superseded_by IS NULL;

CREATE TABLE events (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  event_type   text NOT NULL,
  title        text NOT NULL,
  summary      text NOT NULL,
  starts_on    date NOT NULL,
  ends_on      date,
  entity_ids   uuid[] NOT NULL DEFAULT '{}',
  source_id    text NOT NULL REFERENCES data_sources (id),
  url          text,
  confidence   text NOT NULL DEFAULT 'medium' CHECK (confidence IN ('high', 'medium', 'low')),
  natural_key  text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (source_id, natural_key)
);
CREATE INDEX events_start_idx ON events (starts_on DESC);

GRANT SELECT ON signals, signal_clusters, events TO atlas_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON signals, signal_clusters, events TO atlas_worker;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS events, signals, signal_clusters CASCADE")
