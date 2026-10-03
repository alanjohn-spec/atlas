# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Indexes for the per-minute rate limits on API keys and Ask (Slice 9 hardening)."""

from __future__ import annotations

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.execute(
        "CREATE INDEX usage_events_key_time_idx ON usage_events (api_key_id, occurred_at) "
        "WHERE api_key_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX investigations_actor_time_idx ON investigations "
        "(org_id, user_id, api_key_id, created_at)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS usage_events_key_time_idx, investigations_actor_time_idx")
