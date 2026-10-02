# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
from __future__ import annotations

from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from atlas_core.config import Settings

STRONG = SecretStr("x" * 40)


def make(**kw: Any) -> Settings:
    return Settings(_env_file=None, database_url="postgresql+asyncpg://u@h/db", **kw)


def test_dev_login_is_refused_outside_local() -> None:
    with pytest.raises(ValidationError, match="DEV_LOGIN"):
        make(env="staging", dev_login=True, session_secret=STRONG)
    assert make(env="local", dev_login=True).dev_login


def test_weak_or_default_session_secret_is_refused_outside_local() -> None:
    with pytest.raises(ValidationError, match="SESSION_SECRET"):
        make(env="production")
    with pytest.raises(ValidationError, match="SESSION_SECRET"):
        make(env="production", session_secret=SecretStr("short"))
    assert make(env="production", session_secret=STRONG).env == "production"


def test_half_configured_google_is_refused() -> None:
    with pytest.raises(ValidationError, match="GOOGLE"):
        make(google_client_id="abc")


def test_allowlist_parsing() -> None:
    s = make(allowlist=" A@x.com, @Corp.com ,,", operators="ops@x.com")
    assert s.allowlist_entries == {"a@x.com", "@corp.com"}
    assert s.operator_emails == {"ops@x.com"}
