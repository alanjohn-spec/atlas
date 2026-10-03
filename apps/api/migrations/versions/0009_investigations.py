# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Investigations (Part 7, step 7): every Ask question with its tool calls, evidence bundle,
answer, citations and validation report. Organization-scoped under row-level security."""

from __future__ import annotations

from alembic import op

revision = "0009"
down_revision = "0008"

UPGRADE = r"""
CREATE TABLE investigations (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id       uuid NOT NULL REFERENCES organizations (id) ON DELETE CASCADE,
  user_id      uuid REFERENCES users (id) ON DELETE SET NULL,
  api_key_id   uuid REFERENCES api_keys (id) ON DELETE SET NULL,
  channel      text NOT NULL CHECK (channel IN ('web', 'api', 'mcp')),
  question     text NOT NULL CHECK (length(question) BETWEEN 1 AND 1000),
  intent       text NOT NULL,
  status       text NOT NULL CHECK (status IN ('answered', 'no_data', 'clarify', 'safe_fallback')),
  answer       jsonb NOT NULL,
  tool_calls   jsonb NOT NULL,
  bundle       jsonb NOT NULL,
  validation   jsonb NOT NULL,
  provider     text NOT NULL,
  is_demo      boolean NOT NULL DEFAULT false,
  saved        boolean NOT NULL DEFAULT false,
  title        text,
  latency_ms   integer NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX investigations_org_idx ON investigations (org_id, created_at DESC);
ALTER TABLE investigations ENABLE ROW LEVEL SECURITY;
CREATE POLICY investigations_tenant ON investigations FOR ALL
  USING (org_id = atlas_current_org()) WITH CHECK (org_id = atlas_current_org());
GRANT SELECT, INSERT ON investigations TO atlas_app;
GRANT UPDATE (saved, title) ON investigations TO atlas_app;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS investigations")
