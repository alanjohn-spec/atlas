# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Fixed-window rate limiting in Postgres (Part 8: in-database first).

Runs in its own short transaction so a failed request cannot roll back its own hit.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import text

from atlas_core.db.engine import Database
from atlas_core.errors import RateLimitedError

_HIT = text(
    """
    INSERT INTO rate_limit_counters (key, window_start, count) VALUES (:key, :window, 1)
    ON CONFLICT (key, window_start) DO UPDATE SET count = rate_limit_counters.count + 1
    RETURNING count
    """
)
_PRUNE = text("DELETE FROM rate_limit_counters WHERE key = :key AND window_start < :window")


async def hit(database: Database, key: str, *, limit: int, window_seconds: int = 60) -> None:
    now = datetime.now(UTC).timestamp()
    window = datetime.fromtimestamp(now - now % window_seconds, UTC)
    async with database.sessions() as db, db.begin():
        count = await db.scalar(_HIT, {"key": key, "window": window})
        await db.execute(_PRUNE, {"key": key, "window": window})
    if count is not None and count > limit:
        raise RateLimitedError("Too many attempts. Please wait a minute and try again.")
