# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Gate: the web app's typed client is generated from the API's current schema."""

from __future__ import annotations

import json
from pathlib import Path

from atlas_api.openapi import schema

COMMITTED = Path(__file__).resolve().parents[2] / "apps/web/openapi.json"


def test_web_openapi_snapshot_is_current() -> None:
    assert json.loads(COMMITTED.read_text()) == json.loads(json.dumps(schema())), (
        "API schema changed: run 'make api-client' to regenerate the web client"
    )
