# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Print the OpenAPI schema without a running server or database.

`python -m atlas_api.openapi > apps/web/openapi.json` feeds the typed web client;
tests/gates/test_openapi_client.py fails if the committed copy is stale.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from pydantic import SecretStr

from atlas_api.main import create_app
from atlas_core.config import Settings


def schema() -> dict[str, Any]:
    settings = Settings(
        _env_file=None,
        database_url="postgresql+asyncpg://schema:schema@localhost:1/schema",
        dev_login=True,
        session_secret=SecretStr("schema-export-only-" + "x" * 20),
    )
    return create_app(settings).openapi()


if __name__ == "__main__":
    json.dump(schema(), sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
