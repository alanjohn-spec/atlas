# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Datasets, series, observations (vintaged, partitioned by year), and the pipeline
platform's run log: runs, steps, raw artifacts, quarantine, quality results, jobs.

Part 4 rules 6-8 and Part 5. Observations are never overwritten: a revision inserts a new
row with revision + 1 and flips is_current on the old one.
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"

UPGRADE = r"""
CREATE TABLE datasets (
  id            text PRIMARY KEY,
  name          text NOT NULL,
  source_id     text NOT NULL REFERENCES data_sources (id),
  licence_id    text NOT NULL REFERENCES licence_records (id),
  cadence       text NOT NULL,
  frequency     text NOT NULL,
  country       text,
  is_demo       boolean NOT NULL DEFAULT false,
  schedule      text NOT NULL,
  freshness     jsonb NOT NULL,
  config_sha256 text NOT NULL,
  enabled       boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

-- Part 5: a dataset reaches customers only with a complete, display-allowed licence record
-- (or as labelled demo data). Every customer read of series and observations joins this.
CREATE VIEW datasets_visible AS
  SELECT d.* FROM datasets d
   WHERE d.enabled AND (d.is_demo OR d.licence_id IN (SELECT id FROM licence_publishable));

CREATE TABLE series (
  id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id            text NOT NULL REFERENCES datasets (id) ON DELETE CASCADE,
  source_key            text NOT NULL,
  name                  text NOT NULL,
  metric_id             text NOT NULL REFERENCES metrics (id),
  entity_id             uuid NOT NULL REFERENCES entities (id),
  frequency             text NOT NULL,
  unit_id               text NOT NULL REFERENCES units (id),
  original_unit         text NOT NULL REFERENCES units (id),
  price_type            text,
  venue_or_benchmark    text,
  currency              text,
  contract_month        text,
  adjustment            text,
  created_at            timestamptz NOT NULL DEFAULT now(),
  UNIQUE (dataset_id, source_key)
);
CREATE INDEX series_entity_idx ON series (entity_id);
CREATE INDEX series_metric_idx ON series (metric_id);

CREATE TABLE pipeline_runs (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id     text NOT NULL REFERENCES datasets (id) ON DELETE CASCADE,
  mode           text NOT NULL CHECK (mode IN ('incremental', 'backfill', 'reprocess')),
  dry_run        boolean NOT NULL DEFAULT false,
  window_start   date,
  window_end     date NOT NULL,
  status         text NOT NULL
                 CHECK (status IN ('running', 'succeeded', 'no_change', 'failed', 'dry_run')),
  requested_by   text NOT NULL,
  code_version   text NOT NULL,
  counts         jsonb NOT NULL DEFAULT '{}',
  error          text,
  started_at     timestamptz NOT NULL DEFAULT now(),
  finished_at    timestamptz
);
CREATE INDEX pipeline_runs_dataset_idx ON pipeline_runs (dataset_id, started_at DESC);

CREATE TABLE pipeline_run_steps (
  run_id       uuid NOT NULL REFERENCES pipeline_runs (id) ON DELETE CASCADE,
  step         text NOT NULL,
  ordinal      smallint NOT NULL,
  status       text NOT NULL CHECK (status IN ('succeeded', 'skipped', 'failed')),
  counts       jsonb NOT NULL DEFAULT '{}',
  detail       text NOT NULL DEFAULT '',
  started_at   timestamptz NOT NULL,
  finished_at  timestamptz NOT NULL,
  PRIMARY KEY (run_id, step)
);

-- Immutable, content-addressed copies of exactly what the source returned.
CREATE TABLE raw_artifacts (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id    text NOT NULL REFERENCES datasets (id) ON DELETE CASCADE,
  sha256        text NOT NULL,
  size_bytes    bigint NOT NULL,
  content_type  text NOT NULL,
  source_url    text NOT NULL,
  label         text NOT NULL,
  storage_key   text NOT NULL,
  retrieved_at  timestamptz NOT NULL,
  first_run_id  uuid REFERENCES pipeline_runs (id) ON DELETE SET NULL,
  UNIQUE (dataset_id, sha256)
);

CREATE TABLE pipeline_run_artifacts (
  run_id       uuid NOT NULL REFERENCES pipeline_runs (id) ON DELETE CASCADE,
  artifact_id  uuid NOT NULL REFERENCES raw_artifacts (id) ON DELETE CASCADE,
  PRIMARY KEY (run_id, artifact_id)
);

CREATE TABLE observations (
  series_id        uuid NOT NULL REFERENCES series (id) ON DELETE CASCADE,
  period_start     date NOT NULL,
  period_end       date NOT NULL,
  revision         integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
  value            double precision,
  unit             text NOT NULL,
  original_value   double precision,
  original_unit    text NOT NULL,
  approximate      boolean NOT NULL DEFAULT false,
  known_at         timestamptz NOT NULL,
  is_current       boolean NOT NULL DEFAULT true,
  quality_status   text NOT NULL DEFAULT 'ok' CHECK (quality_status IN ('ok', 'warn')),
  pipeline_run_id  uuid NOT NULL,
  raw_artifact_id  uuid NOT NULL,
  raw_locator      text NOT NULL,
  PRIMARY KEY (series_id, period_start, revision),
  CHECK (period_end >= period_start)
) PARTITION BY RANGE (period_start);

DO $$
DECLARE y integer;
BEGIN
  FOR y IN 1950..2040 LOOP
    EXECUTE format(
      'CREATE TABLE observations_%s PARTITION OF observations FOR VALUES FROM (%L) TO (%L)',
      y, make_date(y, 1, 1), make_date(y + 1, 1, 1));
  END LOOP;
END $$;
CREATE TABLE observations_other PARTITION OF observations DEFAULT;

CREATE INDEX observations_brin ON observations USING brin (period_start);
CREATE INDEX observations_current_idx ON observations (series_id, period_start) WHERE is_current;

CREATE VIEW observations_current AS
  SELECT * FROM observations WHERE is_current;

-- "As we knew it on date X" (Part 4 rule 7): the latest revision known at that time.
CREATE FUNCTION observations_as_of(p_series uuid, p_as_of timestamptz)
RETURNS SETOF observations LANGUAGE sql STABLE AS $$
  SELECT DISTINCT ON (o.period_start) o.*
    FROM observations o
   WHERE o.series_id = p_series AND o.known_at <= p_as_of
   ORDER BY o.period_start, o.revision DESC
$$;

CREATE TABLE quarantined_records (
  id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id           uuid NOT NULL REFERENCES pipeline_runs (id) ON DELETE CASCADE,
  dataset_id       text NOT NULL REFERENCES datasets (id) ON DELETE CASCADE,
  raw_artifact_id  uuid REFERENCES raw_artifacts (id) ON DELETE SET NULL,
  raw_locator      text,
  reason           text NOT NULL,
  record           jsonb NOT NULL,
  created_at       timestamptz NOT NULL DEFAULT now(),
  resolved_at      timestamptz
);
CREATE INDEX quarantined_records_dataset_idx ON quarantined_records (dataset_id, created_at DESC);

CREATE TABLE quality_check_results (
  run_id        uuid NOT NULL REFERENCES pipeline_runs (id) ON DELETE CASCADE,
  name          text NOT NULL,
  passed        boolean NOT NULL,
  severity      text NOT NULL CHECK (severity IN ('warn', 'fail')),
  detail        text NOT NULL,
  failing_keys  jsonb NOT NULL DEFAULT '[]',
  PRIMARY KEY (run_id, name)
);

-- The job queue (ADR-0002, amended): the API inserts a row; the worker claims it with
-- FOR UPDATE SKIP LOCKED. Run state itself lives in pipeline_runs.
CREATE TABLE pipeline_jobs (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  dataset_id    text NOT NULL REFERENCES datasets (id) ON DELETE CASCADE,
  mode          text NOT NULL DEFAULT 'incremental'
                CHECK (mode IN ('incremental', 'backfill', 'reprocess')),
  window_start  date,
  window_end    date,
  dry_run       boolean NOT NULL DEFAULT false,
  requested_by  text NOT NULL,
  requested_at  timestamptz NOT NULL DEFAULT now(),
  claimed_at    timestamptz,
  finished_at   timestamptz,
  run_id        uuid REFERENCES pipeline_runs (id) ON DELETE SET NULL,
  error         text
);
CREATE INDEX pipeline_jobs_pending_idx ON pipeline_jobs (requested_at) WHERE claimed_at IS NULL;
-- At most one pending job per dataset: a second "refresh now" is a no-op.
CREATE UNIQUE INDEX pipeline_jobs_one_pending_uq ON pipeline_jobs (dataset_id)
  WHERE claimed_at IS NULL;

-- --------------------------------------------------------------------------- grants
GRANT SELECT ON datasets, datasets_visible, series, observations, observations_current, pipeline_runs,
  pipeline_run_steps, raw_artifacts, pipeline_run_artifacts, quarantined_records,
  quality_check_results, pipeline_jobs TO atlas_app;
GRANT EXECUTE ON FUNCTION observations_as_of(uuid, timestamptz) TO atlas_app, atlas_worker;
GRANT INSERT ON pipeline_jobs TO atlas_app;

GRANT SELECT, INSERT, UPDATE, DELETE ON datasets, series, observations, pipeline_runs,
  pipeline_run_steps, raw_artifacts, pipeline_run_artifacts, quarantined_records,
  quality_check_results, pipeline_jobs TO atlas_worker;
GRANT SELECT ON observations_current, datasets_visible TO atlas_worker;
"""

DOWNGRADE = r"""
DROP FUNCTION IF EXISTS observations_as_of(uuid, timestamptz);
DROP VIEW IF EXISTS observations_current, datasets_visible;
DROP TABLE IF EXISTS pipeline_jobs, quality_check_results, quarantined_records, observations,
  pipeline_run_artifacts, raw_artifacts, pipeline_run_steps, pipeline_runs, series, datasets
  CASCADE;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
