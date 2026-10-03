# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Watchlists, alert rules and notifications (Slice 9). Organization-scoped under row-level
security. The worker evaluates alerts for every organization, so it alone gets a policy that
spans organizations. Notifications are written once per rule and trigger (unique), and email
delivery is a separate state so a missing email service never loses an alert."""

from __future__ import annotations

from alembic import op

revision = "0011"
down_revision = "0010"

UPGRADE = r"""
CREATE TABLE watchlists (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id      uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  created_by  uuid REFERENCES users (id) ON DELETE SET NULL,
  name        text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX watchlists_org_idx ON watchlists (org_id);

CREATE TABLE watchlist_items (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id        uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  watchlist_id  uuid NOT NULL REFERENCES watchlists (id) ON DELETE CASCADE,
  item_type     text NOT NULL CHECK (item_type IN ('series', 'entity')),
  series_id     uuid REFERENCES series (id) ON DELETE CASCADE,
  entity_id     uuid REFERENCES entities (id) ON DELETE CASCADE,
  added_at      timestamptz NOT NULL DEFAULT now(),
  CHECK ((item_type = 'series') = (series_id IS NOT NULL)),
  CHECK ((item_type = 'entity') = (entity_id IS NOT NULL)),
  UNIQUE (watchlist_id, series_id),
  UNIQUE (watchlist_id, entity_id)
);

CREATE TABLE alert_rules (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id        uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  watchlist_id  uuid NOT NULL REFERENCES watchlists (id) ON DELETE CASCADE,
  created_by    uuid REFERENCES users (id) ON DELETE SET NULL,
  name          text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
  kind          text NOT NULL CHECK (kind IN ('signal', 'threshold')),
  min_severity  text CHECK (min_severity IN ('notable', 'high')),
  series_id     uuid REFERENCES series (id) ON DELETE CASCADE,
  comparison    text CHECK (comparison IN ('above', 'below')),
  threshold     double precision,
  email         boolean NOT NULL DEFAULT true,
  active        boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CHECK (kind <> 'signal' OR min_severity IS NOT NULL),
  CHECK (kind <> 'threshold' OR (series_id IS NOT NULL AND comparison IS NOT NULL
                                 AND threshold IS NOT NULL))
);

CREATE TABLE notifications (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id         uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  rule_id        uuid NOT NULL REFERENCES alert_rules (id) ON DELETE CASCADE,
  trigger_key    text NOT NULL,  -- "sig:<id>" or "obs:<series>:<period>"
  title          text NOT NULL,
  body           text NOT NULL,
  link           text,
  is_demo        boolean NOT NULL DEFAULT false,
  created_at     timestamptz NOT NULL DEFAULT now(),
  read_at        timestamptz,
  email_status   text NOT NULL DEFAULT 'not_requested'
                 CHECK (email_status IN ('not_requested', 'awaiting_email_service', 'sent', 'failed')),
  UNIQUE (rule_id, trigger_key)
);
CREATE INDEX notifications_org_idx ON notifications (org_id, created_at DESC);
"""

TENANT_TABLES = ("watchlists", "watchlist_items", "alert_rules", "notifications")


def upgrade() -> None:
    op.execute(UPGRADE)
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant ON {table} FOR ALL TO atlas_app "
            "USING (org_id = atlas_current_org()) WITH CHECK (org_id = atlas_current_org())"
        )
        op.execute(f"CREATE POLICY {table}_worker ON {table} FOR ALL TO atlas_worker USING (true)")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON watchlists, watchlist_items, alert_rules "
        "TO atlas_app"
    )
    op.execute("GRANT SELECT ON notifications TO atlas_app")
    op.execute("GRANT UPDATE (read_at) ON notifications TO atlas_app")
    op.execute("GRANT SELECT ON watchlists, watchlist_items, alert_rules TO atlas_worker")
    op.execute("GRANT SELECT, INSERT, UPDATE ON notifications TO atlas_worker")


def downgrade() -> None:
    op.execute(
        "DROP TABLE IF EXISTS notifications, alert_rules, watchlist_items, watchlists CASCADE"
    )
