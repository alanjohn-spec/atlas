# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Signals gain a third basis: flows (consumption, trade, production) are judged on their
year-on-year change, because a growing flow always sits above its 5-year same-period level."""

from __future__ import annotations

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE signals DROP CONSTRAINT signals_basis_check, "
        "ADD CONSTRAINT signals_basis_check CHECK (basis IN ('move', 'level', 'year_on_year'))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM signals WHERE basis = 'year_on_year'")
    op.execute(
        "ALTER TABLE signals DROP CONSTRAINT signals_basis_check, "
        "ADD CONSTRAINT signals_basis_check CHECK (basis IN ('move', 'level'))"
    )
