# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Record which dataset config a run used, so a config change (a new series, a mapping fix)
is never mistaken for "no change" just because the source bytes are the same."""

from __future__ import annotations

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("ALTER TABLE pipeline_runs ADD COLUMN config_sha256 text")


def downgrade() -> None:
    op.execute("ALTER TABLE pipeline_runs DROP COLUMN config_sha256")
