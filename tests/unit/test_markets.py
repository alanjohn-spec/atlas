# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""World markets ranking (personal-use context): the strongest and weakest co-movers, worded
as statistical associations, on synthetic markets whose relationship is known."""

from __future__ import annotations

import math
import uuid
from datetime import date, timedelta

import numpy as np

from atlas_core.correlations.engine import SeriesInput
from atlas_core.markets.sensitivity import _Market, compare, rank
from atlas_core.relationships.wording import RelationshipClass, overstates

END = date(2026, 9, 30)


def _daily(returns: np.ndarray, *, kind: str = "price", aggregation: str = "mean") -> SeriesInput:
    days: list[date] = []
    d = END - timedelta(days=int(len(returns) * 7 / 5) + 10)
    while len(days) < len(returns):
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    level = 100.0 * np.exp(np.cumsum(returns))
    return SeriesInput(
        key=str(uuid.uuid4()),
        name="x",
        frequency="daily",
        kind=kind,
        aggregation=aggregation,
        points=[(day, float(v)) for day, v in zip(days, level, strict=True)],
    )


def _market(name: str, returns: np.ndarray) -> _Market:
    return _Market(
        series_id=uuid.uuid4(),
        name=name,
        country=name,  # one market per country here; the next test shares countries
        data=_daily(returns, kind="index", aggregation="last"),
    )


def _setup() -> tuple[SeriesInput, list[_Market]]:
    rng = np.random.default_rng(7)
    n = 1000  # about four years of trading days
    oil = rng.normal(0, 0.02, n)
    markets = [
        _market("Twin", oil + rng.normal(0, 0.01, n)),
        _market("Mirror", -oil + rng.normal(0, 0.012, n)),
        *[_market(f"Noise {i}", rng.normal(0, 0.01, n)) for i in range(8)],
        _market("Short", rng.normal(0, 0.01, 60)),  # about 12 weeks: too thin to compare
    ]
    return _daily(oil), markets


def test_strongest_and_weakest_movers_are_separated() -> None:
    target, markets = _setup()
    result = rank(uuid.uuid4(), "Crude", target, markets, end=END)
    assert result.frequency == "weekly"
    assert {m.market for m in result.most[:2]} == {"Twin", "Mirror"}
    twin = next(m for m in result.most if m.market == "Twin")
    mirror = next(m for m in result.most if m.market == "Mirror")
    assert twin.direction == "same"
    assert twin.clear
    # Daily r is 0.89 by construction; mismatched period values (a weekly average against a
    # week-end close) would pull it to about 0.69.
    assert twin.r_pearson > 0.8
    assert mirror.direction == "opposite"
    assert mirror.clear
    assert mirror.r_pearson < -0.8
    assert all(m.market.startswith("Noise") for m in result.least)
    assert len(result.least) == 5
    # No market is listed twice, and the thin one is reported rather than ranked.
    names = [m.market for m in result.most + result.least]
    assert len(names) == len(set(names))
    assert result.insufficient == ["Short"]
    assert result.compared == 10


def test_sentences_stay_statistical() -> None:
    target, markets = _setup()
    result = rank(uuid.uuid4(), "Crude", target, markets, end=END)
    assert result.relationship_class is RelationshipClass.STATISTICAL
    for m in result.most + result.least:
        assert not overstates(m.sentence, RelationshipClass.STATISTICAL), m.sentence
        assert "impact" not in m.sentence.lower()
    mirror = next(m for m in result.most if m.market == "Mirror")
    assert "moved opposite to Crude" in mirror.sentence
    unclear = [m for m in result.least if not m.clear]
    assert unclear
    assert all("no clear co-movement" in m.sentence for m in unclear)


def test_window_is_recent_and_weekly() -> None:
    """Three years of weeks: older history does not enter, and closes hours apart are not
    paired day by day."""
    target, markets = _setup()
    got = compare(target, markets[0].data, frequency="weekly", start=END - timedelta(days=365 * 3))
    assert got is not None
    _, _, low, high, n, n_eff = got
    assert 150 <= n <= 157
    assert n_eff <= n
    assert low < high


def test_monthly_series_are_compared_monthly() -> None:
    rng = np.random.default_rng(3)
    months = [date(2017 + i // 12, i % 12 + 1, 1) for i in range(118)]
    level = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, len(months))))
    target = SeriesInput(
        key="m",
        name="Monthly",
        frequency="monthly",
        kind="price",
        aggregation="mean",
        points=[(m, float(v)) for m, v in zip(months, level, strict=True)],
    )
    _, markets = _setup()
    result = rank(uuid.uuid4(), "Monthly", target, markets, end=months[-1])
    assert result.frequency == "monthly"
    assert result.window_start is not None
    assert math.isclose((result.window_end - result.window_start).days / 365, 8, abs_tol=0.01)  # type: ignore[operator]


def test_each_list_shows_one_market_per_country() -> None:
    """Four Indian indices that all track oil must not fill the whole "most" list."""
    rng = np.random.default_rng(9)
    n = 1000
    oil = rng.normal(0, 0.02, n)
    markets = [
        _Market(
            series_id=uuid.uuid4(),
            name=f"India {i}",
            country="India",
            data=_daily(-oil + rng.normal(0, 0.01, n), kind="index", aggregation="last"),
        )
        for i in range(4)
    ] + [_market(f"Other {i}", rng.normal(0, 0.01, n)) for i in range(8)]
    result = rank(uuid.uuid4(), "Crude", _daily(oil), markets, end=END)
    countries = [m.country for m in result.most]
    assert countries.count("India") == 1
    assert countries[0] == "India"
    assert len(result.most) == 5
    assert "India" not in [m.country for m in result.least]
