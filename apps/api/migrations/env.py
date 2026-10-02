# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Alembic environment. Migrations run as the owner role, never as atlas_app (ADR-0006)."""

from __future__ import annotations

import os

from alembic import context
from sqlalchemy import create_engine, pool


def _url() -> str:
    url = context.config.attributes.get("url") or os.environ.get("ATLAS_MIGRATION_DATABASE_URL")
    if not url:
        raise RuntimeError("ATLAS_MIGRATION_DATABASE_URL is not set (the owner connection).")
    return str(url)


def run_migrations_online() -> None:
    engine = create_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, transaction_per_migration=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations_online()
