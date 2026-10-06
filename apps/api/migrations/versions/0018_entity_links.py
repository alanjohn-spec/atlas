# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Links between entities: a company owns an asset (plan F19, from GEM's ownership tracker).

`share` is the owner's effective share of the asset through the whole chain (0-100); `path` is
the chain as the source writes it. Read through `sources_visible` like every entity row."""

from __future__ import annotations

from alembic import op

revision = "0018"
down_revision = "0017"

UPGRADE = """
CREATE TABLE entity_links (
  subject_id  uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,  -- the owner
  object_id   uuid NOT NULL REFERENCES entities (id) ON DELETE CASCADE,  -- the asset
  relation    text NOT NULL CHECK (relation IN ('owns')),
  share       double precision CHECK (share IS NULL OR (share >= 0 AND share <= 100)),
  path        text,
  source_id   text NOT NULL REFERENCES data_sources (id),
  PRIMARY KEY (subject_id, object_id, relation)
);
CREATE INDEX entity_links_object_idx ON entity_links (object_id);

GRANT SELECT ON entity_links TO atlas_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON entity_links TO atlas_worker;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS entity_links")
