# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""World markets: which equity markets have moved most and least with a series.

Deliberately not part of the relationship scan. "Least related" is not a discovery, and adding
two dozen indices to the scan would change its multiple-testing set and Gate B. Instead each
market is compared with the one series asked about, contemporaneously (lag 0), over a recent
window, with the same transformations as the scan (`correlations.engine`):

- Weekly, not daily, so exchanges that close hours apart (Tokyo, London, New York) are compared
  over the same week instead of across mismatched days. A monthly series is compared monthly.
- Changes, not levels; seasonal stocks and flows deseasonalised; extreme changes clipped.
- Effective sample size and a Fisher-z interval, so a thin or autocorrelated overlap shows wide.

The result is a STATISTICAL association, worded by the wording policy; never "impact"."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta
from typing import Literal
from uuid import UUID

import numpy as np
from pydantic import BaseModel, ConfigDict
from scipy import stats
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.correlations.engine import (
    Frequency,
    Params,
    SeriesInput,
    align,
    changes,
    effective_n,
    fisher_ci,
)
from atlas_core.errors import NotFoundError
from atlas_core.pipelines.reads import _SERIES_SQL, _source
from atlas_core.provenance import DataMeta, Envelope
from atlas_core.relationships.statistical import confidence_of, strength_of
from atlas_core.relationships.wording import RelationshipClass, phrase_for

METHOD_VERSION = "atlas-market-sensitivity-v0.1"
MARKET_METRIC = "equity_index_level"
WINDOW_YEARS: dict[str, int] = {"weekly": 3, "monthly": 8}
TOP = 5


class MarketLink(BaseModel):
    """One market compared with the series. Numbers first; the sentence is built from them."""

    model_config = ConfigDict(frozen=True)

    series_id: UUID
    market: str
    country: str
    sentence: str
    strength: str
    direction: Literal["same", "opposite"]
    r_pearson: float
    r_spearman: float
    ci_low: float
    ci_high: float
    n: int
    n_effective: float
    clear: bool  # the 95% interval excludes zero


class MarketSensitivity(BaseModel):
    model_config = ConfigDict(frozen=True)

    relationship_class: RelationshipClass = RelationshipClass.STATISTICAL
    series_id: UUID
    series_name: str
    frequency: Frequency
    window_start: date | None
    window_end: date | None
    most: list[MarketLink]
    least: list[MarketLink]
    compared: int
    insufficient: list[str]  # markets without enough overlapping data, by name
    transformation: str
    caveat: str
    method: str = METHOD_VERSION
    personal_use: bool = True


class _Market(BaseModel):
    model_config = ConfigDict(frozen=True)
    series_id: UUID
    name: str
    country: str
    data: SeriesInput


def _frequency(target: SeriesInput) -> Frequency:
    return "monthly" if target.frequency == "monthly" else "weekly"


def matched(
    target: SeriesInput, market: SeriesInput, frequency: Frequency
) -> tuple[SeriesInput, SeriesInput]:
    """Both sides take the same kind of period value, or the comparison is biased towards zero
    (a weekly average's change is not a week-end-to-week-end change). A daily series is read at
    the period end, like the market closes; a series published as a weekly or monthly average
    is compared with the markets' average over the same period."""
    if target.frequency == frequency:
        how = "last" if target.aggregation == "last" else "mean"
        return target, market.model_copy(update={"aggregation": how})
    if target.kind in {"price", "index", "rate"}:
        target = target.model_copy(update={"aggregation": "last"})
    return target, market.model_copy(update={"aggregation": "last"})


def compare(
    target: SeriesInput,
    market: SeriesInput,
    *,
    frequency: Frequency,
    start: date,
    params: Params | None = None,
) -> tuple[float, float, float, float, int, float] | None:
    """(r, rho, ci_low, ci_high, n, n_effective) of same-period changes, or None when the
    overlap is too thin (the scan's own minimums)."""
    p = params or Params()
    target, market = matched(target, market, frequency)
    ta, _ = align(target, frequency)
    ma, _ = align(market, frequency)
    tc, _ = changes({d: v for d, v in ta.items() if d >= start}, target, frequency)
    mc, _ = changes({d: v for d, v in ma.items() if d >= start}, market, frequency)
    common = sorted(set(tc) & set(mc))
    if len(common) < p.min_overlap:
        return None
    x = np.array([tc[i] for i in common])
    y = np.array([mc[i] for i in common])
    if np.std(x) == 0 or np.std(y) == 0:
        return None
    n_eff = effective_n(x, y)
    if n_eff < p.min_effective_n:
        return None
    r = float(np.corrcoef(x, y)[0, 1])
    rho = float(stats.spearmanr(x, y).statistic)
    low, high = fisher_ci(r, n_eff)
    return r, rho, low, high, len(common), n_eff


def _sentence(market: str, series: str, r: float, clear: bool) -> str:
    if not clear:
        return f"{market} has shown no clear co-movement with {series}."
    phrase = phrase_for(RelationshipClass.STATISTICAL, confidence_of(r, None, False))
    return phrase.sentence(market, series, inverse=r < 0)


def rank(
    target_id: UUID,
    target_name: str,
    target: SeriesInput,
    markets: Sequence[_Market],
    *,
    end: date,
) -> MarketSensitivity:
    frequency = _frequency(target)
    start = end - timedelta(days=365 * WINDOW_YEARS[frequency])
    links: list[MarketLink] = []
    insufficient: list[str] = []
    for m in markets:
        got = compare(target, m.data, frequency=frequency, start=start)
        if got is None:
            insufficient.append(m.name)
            continue
        r, rho, low, high, n, n_eff = got
        clear = low > 0 or high < 0
        links.append(
            MarketLink(
                series_id=m.series_id,
                market=m.name,
                country=m.country,
                sentence=_sentence(m.name, target_name, r, clear),
                strength=strength_of(r),
                direction="opposite" if r < 0 else "same",
                r_pearson=r,
                r_spearman=rho,
                ci_low=low,
                ci_high=high,
                n=n,
                n_effective=n_eff,
                clear=clear,
            )
        )

    # One market per country or region in each list: with Nifty 50, Sensex, Nifty 500 and Nifty
    # Bank all loaded, the strongest five would otherwise be one country four times.
    def one_per_country(ordered: list[MarketLink], skip: set[str]) -> list[MarketLink]:
        picked: list[MarketLink] = []
        seen = set(skip)
        for link in ordered:
            if link.country not in seen:
                picked.append(link)
                seen.add(link.country)
            if len(picked) == TOP:
                break
        return picked

    most = one_per_country(sorted(links, key=lambda x: (-abs(x.r_pearson), x.market)), set())
    least = one_per_country(
        sorted(links, key=lambda x: (abs(x.r_pearson), x.market)), {m.country for m in most}
    )
    unit = "week" if frequency == "weekly" else "month"
    return MarketSensitivity(
        series_id=target_id,
        series_name=target_name,
        frequency=frequency,
        window_start=start if links else None,
        window_end=end if links else None,
        most=most,
        least=least,
        compared=len(links),
        insufficient=sorted(insufficient),
        transformation=(
            f"Same-{unit} changes over the last {WINDOW_YEARS[frequency]} years. Both sides use "
            f"the same {unit} value: the {unit}-end close for a daily series, the {unit}'s "
            "average for a series published as an average. Log changes; seasonal stocks and "
            "flows deseasonalised and extreme changes clipped, as in Moves with. Pearson r with "
            "a 95% interval on the effective sample; Spearman alongside."
        ),
        caveat=(
            phrase_for(RelationshipClass.STATISTICAL, confidence_of(0.5, True, False)).caveat
            + " Markets are compared one at a time; with this many, one or two may look related "
            "by chance."
        ),
    )


async def _points(db: AsyncSession, series_id: UUID, since: date) -> list[tuple[date, float]]:
    rows = await db.execute(
        text(
            "SELECT period_start, value FROM observations_current WHERE series_id = :s "
            "AND value IS NOT NULL AND period_start >= :since ORDER BY period_start"
        ),
        {"s": series_id, "since": since},
    )
    return [(d, float(v)) for d, v in rows.all()]


_VISIBLE = """
    SELECT x.id, x.name, x.frequency, m.kind, m.aggregation, e.name AS country
      FROM series x
      JOIN datasets_visible d ON d.id = x.dataset_id
      JOIN metrics m ON m.id = x.metric_id
      JOIN entities e ON e.id = x.entity_id
"""


async def world_markets(db: AsyncSession, series_id: UUID) -> Envelope[MarketSensitivity]:
    """Reads only through the visibility views: the markets exist for a request only when its
    transaction may see personal-use data (an operator's own session)."""
    row = (await db.execute(text(_VISIBLE + " WHERE x.id = :id"), {"id": series_id})).one_or_none()
    if row is None:
        raise NotFoundError("We could not find that series.")
    since = date.today() - timedelta(days=365 * (max(WINDOW_YEARS.values()) + 1))
    points = await _points(db, series_id, since)
    target = SeriesInput(
        key=str(row.id),
        name=row.name,
        frequency=row.frequency,
        kind=row.kind,
        aggregation=row.aggregation,
        points=points,
    )
    market_rows = (
        await db.execute(
            text(_VISIBLE + " WHERE x.metric_id = :m AND x.id <> :id ORDER BY x.name"),
            {"m": MARKET_METRIC, "id": series_id},
        )
    ).all()
    markets = [
        _Market(
            series_id=r.id,
            name=r.name,
            country=r.country,
            data=SeriesInput(
                key=str(r.id),
                name=r.name,
                frequency=r.frequency,
                kind=r.kind,
                aggregation=r.aggregation,
                points=await _points(db, r.id, since),
            ),
        )
        for r in market_rows
    ]
    end = points[-1][0] if points else date.today()
    result = rank(row.id, row.name, target, markets, end=end)
    cited = [series_id] + ([markets[0].series_id] if markets else [])
    sources = [
        _source(r)
        for r in (
            await db.execute(text(_SERIES_SQL + " WHERE x.id = ANY(:ids)"), {"ids": cited})
        ).all()
    ]
    return Envelope(data=result, meta=DataMeta.of(sources, None))
