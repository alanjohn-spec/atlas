# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
""" "Moves with": the discovered statistical relationships of one series, described with the
wording policy. Only relationships between two customer-visible series are returned."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.errors import NotFoundError
from atlas_core.pipelines.reads import _SERIES_SQL, SeriesSummary, _series, _source
from atlas_core.provenance import DataMeta, Envelope
from atlas_core.relationships.wording import (
    Confidence,
    RelationshipClass,
    phrase_for,
)

UNIT = {
    "daily": ("trading day", "trading days"),
    "weekly": ("week", "weeks"),
    "monthly": ("month", "months"),
}


class RelatedSignal(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    headline: str
    severity: str
    period_start: date


class RelatedSeries(BaseModel):
    model_config = ConfigDict(frozen=True)

    relationship_id: UUID
    relationship_class: RelationshipClass = RelationshipClass.STATISTICAL
    confidence: Confidence
    series: SeriesSummary
    sentence: str  # the wording-policy sentence, e.g. "WTI has historically moved with Brent."
    timing: str  # "In the same week" / "Brent's changes have tended to come 2 weeks earlier"
    strength: str  # "strong", "moderate" or "weak"
    detail: str  # coefficient, interval, sample, period, stability, method
    caveat: str
    direction: Literal["same", "opposite"]
    timing_role: Literal["same_period", "this_leads", "other_leads"]
    lag: int
    lag_unit: str
    r_pearson: float
    r_spearman: float | None
    ci_low: float | None
    ci_high: float | None
    n: int
    n_effective: float
    q_value: float | None
    stable: bool | None
    methods_disagree: bool
    period_start: date | None
    period_end: date | None
    frequency: str
    alignment: str
    pairs_tested: int
    method: str
    latest_signal: RelatedSignal | None


def strength_of(r: float) -> str:
    a = abs(r)
    return "strong" if a >= 0.6 else "moderate" if a >= 0.3 else "weak"


def confidence_of(r: float, stable: bool | None, disagree: bool) -> Confidence:
    if stable and abs(r) >= 0.5 and not disagree:
        return Confidence.HIGH
    if stable or abs(r) >= 0.3:
        return Confidence.MEDIUM
    return Confidence.LOW


def describe(row: Any, this_name: str, other_name: str, this_is_leader: bool) -> dict[str, Any]:
    """Every sentence about a statistical relationship is built here, from stored numbers."""
    confidence = confidence_of(row.r_pearson, row.stable, row.methods_disagree)
    phrase = phrase_for(RelationshipClass.STATISTICAL, confidence)
    one, many = UNIT.get(row.frequency, ("period", "periods"))
    lag = abs(row.lag or 0)
    unit = one if lag == 1 else many
    if lag == 0:
        timing, role = f"Changes have tended to come in the same {one}.", "same_period"
    else:
        leader_is_this = this_is_leader == ((row.lag or 0) > 0)
        first = this_name if leader_is_this else other_name
        timing = f"Changes in {first} have tended to come {lag} {unit} earlier."
        role = "this_leads" if leader_is_this else "other_leads"
    ci = (
        f", 95% interval {row.ci_low:.2f} to {row.ci_high:.2f}"
        if row.ci_low is not None and row.ci_high is not None
        else ""
    )
    stability = (
        "It held in each sub-period tested."
        if row.stable
        else "It was not stable across sub-periods; treat it with caution."
        if row.stable is False
        else "Stability could not be tested."
    )
    spearman = f"; rank correlation {row.r_spearman:+.2f}" if row.r_spearman is not None else ""
    disagree = (
        " Pearson and rank correlation disagree, so a few large moves may dominate."
        if row.methods_disagree
        else ""
    )
    q = (
        f"q {row.q_value:.4f}"
        if row.q_value is not None and row.q_value >= 0.0001
        else "q < 0.0001"
    )
    # Stored transformation and alignment are keyed by internal series keys; show the methods.
    how = " and ".join(sorted({str(v) for v in row.transformation.values()})) or "changes"
    aligned = "; ".join(
        sorted({part.split(": ", 1)[-1] for part in str(row.alignment).split("; ")})
    )
    detail = (
        f"Correlation of {how}s {row.r_pearson:+.2f}{ci}"
        f"{spearman}; {row.n} overlapping {many} ({row.n_effective:.0f} effective), "
        f"{row.period_start:%b %Y} to {row.period_end:%b %Y}; aligned {aligned}. {stability}"
        f"{disagree} Found by scanning {row.pairs_tested} pairs with false-discovery control "
        f"({q}); exploratory."
    )
    return {
        "confidence": confidence,
        "sentence": phrase.sentence(this_name, other_name, inverse=row.r_pearson < 0),
        "timing": timing,
        "timing_role": role,
        "strength": strength_of(row.r_pearson),
        "detail": detail,
        "caveat": phrase.caveat,
        "direction": "opposite" if row.r_pearson < 0 else "same",
        "lag": lag,
        "lag_unit": unit,
    }


async def related(
    db: AsyncSession, series_id: UUID, *, limit: int = 8
) -> Envelope[list[RelatedSeries]]:
    this = (
        await db.execute(text(_SERIES_SQL + " WHERE x.id = :id"), {"id": series_id})
    ).one_or_none()
    if this is None:
        raise NotFoundError("We could not find that series.")
    rows = (
        await db.execute(
            text(
                """
                SELECT r.*, o.id AS other_id
                  FROM series_relationships r
                  JOIN series o ON o.id = CASE WHEN r.leader_series_id = :s
                                               THEN r.follower_series_id
                                               ELSE r.leader_series_id END
                  JOIN series me ON me.id = :s
                  JOIN metrics mo ON mo.id = o.metric_id
                  JOIN metrics mm ON mm.id = me.metric_id
                 WHERE r.status = 'discovered'
                   AND (r.leader_series_id = :s OR r.follower_series_id = :s)
                   -- The same thing measured by another source (Brent from EIA and from the
                   -- World Bank) agrees by construction; that is not a relationship to show.
                   AND NOT (o.entity_id = me.entity_id
                            AND mo.commodity_id IS NOT DISTINCT FROM mm.commodity_id
                            AND mo.kind = mm.kind)
                 ORDER BY abs(r.r_pearson) DESC
                """
            ),
            {"s": series_id},
        )
    ).all()
    out: list[RelatedSeries] = []
    sources = [_source(this)]
    for row in rows:
        other = (
            await db.execute(text(_SERIES_SQL + " WHERE x.id = :id"), {"id": row.other_id})
        ).one_or_none()
        if other is None:  # the other series is not visible to customers
            continue
        signal = (
            await db.execute(
                text(
                    "SELECT id, headline, severity, period_start FROM signals "
                    "WHERE series_id = :s AND superseded_by IS NULL "
                    "AND period_start >= current_date - 90 ORDER BY period_start DESC LIMIT 1"
                ),
                {"s": row.other_id},
            )
        ).one_or_none()
        words = describe(row, this.name, other.name, row.leader_series_id == series_id)
        out.append(
            RelatedSeries(
                relationship_id=row.id,
                series=_series(other),
                r_pearson=row.r_pearson,
                r_spearman=row.r_spearman,
                ci_low=row.ci_low,
                ci_high=row.ci_high,
                n=row.n,
                n_effective=row.n_effective,
                q_value=row.q_value,
                stable=row.stable,
                methods_disagree=row.methods_disagree,
                period_start=row.period_start,
                period_end=row.period_end,
                frequency=row.frequency,
                alignment=row.alignment,
                pairs_tested=row.pairs_tested,
                method=row.method,
                latest_signal=RelatedSignal(
                    id=signal.id,
                    headline=signal.headline,
                    severity=signal.severity,
                    period_start=signal.period_start,
                )
                if signal
                else None,
                **words,
            )
        )
        sources.append(_source(other))
        if len(out) >= limit:
            break
    as_of = max((r.computed_at for r in rows), default=None)
    return Envelope(data=out, meta=DataMeta.of(sources, as_of))
