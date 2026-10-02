# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Dataset status for Data health and admin (Part 5): Fresh, Late, Stale or Failed."""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import StrEnum

from atlas_core.pipelines.framework.dataset_config import Freshness


class Status(StrEnum):
    FRESH = "fresh"
    LATE = "late"
    STALE = "stale"
    FAILED = "failed"
    NEVER = "never_loaded"


def status(
    *, last_success: datetime | None, last_run_failed: bool, now: datetime, freshness: Freshness
) -> Status:
    """Failed wins (the last attempt broke); otherwise age since the last successful run."""
    if last_run_failed:
        return Status.FAILED
    if last_success is None:
        return Status.NEVER
    age = now - last_success
    if age > timedelta(days=freshness.stale_after_days):
        return Status.STALE
    if age > timedelta(days=freshness.late_after_days):
        return Status.LATE
    return Status.FRESH
