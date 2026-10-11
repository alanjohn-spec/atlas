# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Twelve-factor settings. Validation here is what makes the app refuse to start unsafely."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[4]
# Files the owner downloads by hand (sites that refuse scripts, or forms): never in git.
DATA_DIR = _REPO_ROOT / ".data"
_DEV_SECRET = "dev-only-insecure-session-secret-change-me-please"  # noqa: S105 - local default

PUBLIC_EMAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "yahoo.com",
        "icloud.com",
        "me.com",
        "proton.me",
        "protonmail.com",
        "aol.com",
        "rediffmail.com",
    }
)


class Settings(BaseSettings):
    """All configuration, read from `ATLAS_*` environment variables (see .env.example)."""

    model_config = SettingsConfigDict(
        env_prefix="ATLAS_", env_file=(_REPO_ROOT / ".env",), extra="forbid", frozen=True
    )

    env: Literal["local", "staging", "production"] = "local"
    database_url: str
    migration_database_url: str | None = None
    # Pipelines and seeders write global data as atlas_worker (the API role cannot).
    worker_database_url: str | None = None
    cache_dir: Path = _REPO_ROOT / ".cache" / "atlas"
    # Content-addressed raw artifacts (local store; a cloud bucket in deployed environments).
    raw_dir: Path = _REPO_ROOT / ".data" / "raw"
    # Source credentials, passed to adapters by name. Empty = that source cannot run.
    eia_api_key: SecretStr = SecretStr("")
    bea_api_key: SecretStr = SecretStr("")  # US state GDP (BEA Regional), the states' yardstick
    comtrade_api_key: SecretStr = SecretStr("")  # sent as the Ocp-Apim-Subscription-Key header
    comtrade_api_key_secondary: SecretStr = SecretStr("")  # the spare, for rotating the primary
    gie_api_key: SecretStr = SecretStr("")  # GIE AGSI+/ALSI, sent as the x-key header
    aisstream_api_key: SecretStr = SecretStr("")  # aisstream.io live AIS (WebSocket)
    gfw_api_key: SecretStr = SecretStr("")  # Global Fishing Watch (non-commercial; operator-only)
    # DEMO data in customer views. Unset: shown in local development only (docs/QUESTIONS.md Q4).
    show_demo: bool | None = None
    # Ask: "offline" (deterministic, no network) until the product owner approves a model key.
    ai_provider: Literal["offline", "claude"] = "offline"
    anthropic_api_key: SecretStr = SecretStr("")
    ai_model_plan: str = ""  # e.g. a small model for intent and tool choice
    ai_model_explain: str = ""  # a stronger model for the written answer
    public_origin: str = "http://localhost:3100"
    session_secret: SecretStr = SecretStr(_DEV_SECRET)
    session_ttl_days: int = 14
    allowlist: str = ""
    operators: str = ""
    default_plan: str = "free"
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    dev_login: bool = False
    auth_rate_limit_per_minute: int = 20
    api_key_rate_limit_per_minute: int = 120
    ask_rate_limit_per_minute: int = 10

    @property
    def demo_visible(self) -> bool:
        return self.show_demo if self.show_demo is not None else self.env == "local"

    @model_validator(mode="after")
    def _refuse_unsafe(self) -> Settings:
        if self.dev_login and self.env != "local":
            raise ValueError("ATLAS_DEV_LOGIN is only allowed when ATLAS_ENV=local")
        secret = self.session_secret.get_secret_value()
        if self.env != "local" and (secret == _DEV_SECRET or len(secret) < 32):
            raise ValueError("ATLAS_SESSION_SECRET must be a unique value of >= 32 characters")
        claude_ready = bool(
            self.anthropic_api_key.get_secret_value()
            and self.ai_model_plan
            and self.ai_model_explain
        )
        if self.ai_provider == "claude" and not claude_ready:
            raise ValueError(
                "ATLAS_AI_PROVIDER=claude needs ATLAS_ANTHROPIC_API_KEY, ATLAS_AI_MODEL_PLAN and "
                "ATLAS_AI_MODEL_EXPLAIN"
            )
        if bool(self.google_client_id) != bool(self.google_client_secret.get_secret_value()):
            raise ValueError("Set both ATLAS_GOOGLE_CLIENT_ID and ATLAS_GOOGLE_CLIENT_SECRET")
        return self

    @cached_property
    def allowlist_entries(self) -> frozenset[str]:
        return _split(self.allowlist)

    @cached_property
    def operator_emails(self) -> frozenset[str]:
        return _split(self.operators)

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id)


def _split(raw: str) -> frozenset[str]:
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())
