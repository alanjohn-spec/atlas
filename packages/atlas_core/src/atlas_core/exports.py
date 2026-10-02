# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""CSV exports (Part 2, Slice 6). Licences decide what may leave ATLAS:

- A series' raw values export only if its licence allows redistribution (or it is DEMO).
  JODI and PPAC do not, so their values can be viewed but not downloaded.
- Signals are derived figures; they export when the licence allows derived use.

Every export carries its source, attribution and licence on every row, and is recorded in
the audit log and usage.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Sequence
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.errors import NotFoundError, PermissionDeniedError
from atlas_core.pipelines.reads import _SERIES_SQL
from atlas_core.signals.service import Cluster

SERIES_COLUMNS = (
    "series",
    "period_start",
    "period_end",
    "value",
    "unit",
    "original_value",
    "original_unit",
    "revision",
    "known_at",
    "approximate",
    "quality_status",
    "source",
    "attribution",
    "licence_url",
    "is_demo",
)
SIGNAL_COLUMNS = (
    "signal_id",
    "series",
    "headline",
    "severity",
    "direction",
    "basis",
    "period_start",
    "frequency",
    "current_value",
    "unit",
    "robust_score",
    "classic_score",
    "pct_change",
    "confidence",
    "story",
    "is_demo",
    "source",
    "attribution",
)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:80] or "series"


def _csv(columns: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow(["" if v is None else v for v in row])
    return buffer.getvalue()


async def series_csv(db: AsyncSession, series_id: UUID) -> tuple[str, str, int]:
    """(filename, csv, row count). Refuses when the licence does not allow redistribution."""
    row = (
        await db.execute(text(_SERIES_SQL + " WHERE x.id = :id"), {"id": series_id})
    ).one_or_none()
    if row is None:
        raise NotFoundError("We could not find that series.")
    redistribution = await db.scalar(
        text(
            "SELECT l.redistribution FROM datasets d JOIN licence_records l "
            "ON l.id = d.licence_id WHERE d.id = :d"
        ),
        {"d": row.dataset_id},
    )
    if not row.is_demo and redistribution is not True:
        raise PermissionDeniedError(
            f"{row.source_name}'s terms do not allow its values to be redistributed, so ATLAS "
            "cannot export them. You can view them here, and export the signals derived "
            "from them.",
            code="licence_restricted",
        )
    points = (
        await db.execute(
            text(
                "SELECT period_start, period_end, value, unit, original_value, original_unit, "
                "revision, known_at, approximate, quality_status FROM observations_current "
                "WHERE series_id = :s ORDER BY period_start"
            ),
            {"s": series_id},
        )
    ).all()
    body = _csv(
        SERIES_COLUMNS,
        (
            (
                row.name,
                p.period_start,
                p.period_end,
                p.value,
                p.unit,
                p.original_value,
                p.original_unit,
                p.revision,
                p.known_at.isoformat(),
                p.approximate,
                p.quality_status,
                row.source_name,
                row.source_attribution,
                row.source_licence_url,
                row.is_demo,
            )
            for p in points
        ),
    )
    return f"atlas-{_slug(row.name)}.csv", body, len(points)


async def signals_csv(db: AsyncSession, clusters: Sequence[Cluster]) -> tuple[str, int]:
    """The feed as CSV, keeping only signals whose licence allows derived use."""
    ids = [s.series_id for c in clusters for s in c.signals]
    allowed = {
        r.id
        for r in (
            await db.execute(
                text(
                    "SELECT x.id FROM series x JOIN datasets d ON d.id = x.dataset_id "
                    "LEFT JOIN licence_records l ON l.id = d.licence_id "
                    "WHERE x.id = ANY(:ids) AND (d.is_demo OR l.derived_use IS TRUE)"
                ),
                {"ids": ids},
            )
        ).all()
    }
    sources = {
        r.id: r
        for r in (
            await db.execute(text(_SERIES_SQL + " WHERE x.id = ANY(:ids)"), {"ids": ids})
        ).all()
    }
    rows = [
        (
            s.id,
            s.series_name,
            s.headline,
            s.severity,
            s.direction,
            s.basis,
            s.period_start,
            s.frequency,
            s.current_value,
            s.unit_symbol,
            s.robust_score,
            s.score,
            s.pct_change,
            s.confidence,
            c.headline if len(c.signals) > 1 else "",
            s.is_demo,
            sources[s.series_id].source_name,
            sources[s.series_id].source_attribution,
        )
        for c in clusters
        for s in c.signals
        if s.series_id in allowed
    ]
    return _csv(SIGNAL_COLUMNS, rows), len(rows)
