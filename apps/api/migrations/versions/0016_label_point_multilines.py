# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""atlas_label_point handles multi-part lines that do not merge into one (GEM pipelines with
separate segments): it labels the midpoint of the longest part instead of failing."""

from __future__ import annotations

from alembic import op

revision = "0016"
down_revision = "0015"

UPGRADE = """
CREATE OR REPLACE FUNCTION atlas_label_point(g geometry) RETURNS geometry
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE ST_Dimension(g)
           WHEN 1 THEN (
             SELECT ST_LineInterpolatePoint(d.geom, 0.5)
               FROM ST_Dump(ST_LineMerge(g)) AS d
              ORDER BY ST_Length(d.geom) DESC LIMIT 1)
           WHEN 2 THEN ST_PointOnSurface(g)
           ELSE g END
$$;
"""

DOWNGRADE = """
CREATE OR REPLACE FUNCTION atlas_label_point(g geometry) RETURNS geometry
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE ST_Dimension(g)
           WHEN 1 THEN ST_LineInterpolatePoint(ST_LineMerge(g), 0.5)
           WHEN 2 THEN ST_PointOnSurface(g)
           ELSE g END
$$;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
