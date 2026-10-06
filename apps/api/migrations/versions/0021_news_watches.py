# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""GDELT news watches (plan E18): daily mention counts per watch and the spikes found in them.

A spike is an alert for the operator, never an event by itself: confirming it writes an event
(linked here by event_id), dismissing it records why. Alerts are read only through operator
endpoints."""

from __future__ import annotations

from alembic import op

revision = "0021"
down_revision = "0020"

UPGRADE = """
CREATE TABLE news_watch_days (
  watch_key  text NOT NULL,  -- a key in data/events/watches.yaml, or '_all' for every mention
  day        date NOT NULL,
  events     integer NOT NULL CHECK (events >= 0),
  mentions   integer NOT NULL CHECK (mentions >= 0),
  top_urls   jsonb NOT NULL DEFAULT '[]',
  files      integer NOT NULL CHECK (files BETWEEN 0 AND 96),  -- GDELT files found that day
  PRIMARY KEY (watch_key, day)
);

CREATE TABLE news_alerts (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  watch_key        text NOT NULL,
  starts_on        date NOT NULL,
  ended_on         date,
  peak_on          date NOT NULL,
  recent_mentions  double precision NOT NULL,
  normal_mentions  double precision NOT NULL,
  ratio            double precision NOT NULL,
  urls             jsonb NOT NULL DEFAULT '[]',
  status           text NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending', 'confirmed', 'dismissed')),
  title            text,  -- the operator's title for the event, set on confirming
  event_id         uuid REFERENCES events (id) ON DELETE SET NULL,
  note             text,
  decided_by       uuid REFERENCES users (id) ON DELETE SET NULL,
  decided_at       timestamptz,
  detected_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (watch_key, starts_on)
);

GRANT SELECT ON news_watch_days, news_alerts TO atlas_app;
GRANT UPDATE (status, title, note, decided_by, decided_at) ON news_alerts TO atlas_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON news_watch_days, news_alerts TO atlas_worker;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS news_alerts; DROP TABLE IF EXISTS news_watch_days")
