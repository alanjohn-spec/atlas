# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Disruption events: PortWatch's database (recorded response) and ATLAS's transit-drop check
on synthetic and on the 2026 Hormuz pattern (offline)."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from atlas_core.routes.disruptions import parse_disruptions, transit_drop

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources"


def test_portwatch_disruptions_parse_with_their_places_and_kind() -> None:
    events = {
        e.title: e
        for e in parse_disruptions(
            json.loads((FIXTURES / "portwatch_disruptions_sample.json").read_text())
        )
    }
    hormuz = events["HORMUZ-26"]
    assert hormuz.event_type == "geopolitical"
    assert hormuz.starts_on == date(2026, 3, 1)
    assert hormuz.ends_on is None  # still open
    assert hormuz.places == ["chokepoint6"]
    assert "GDACS" not in hormuz.summary
    storm = events["BAVI-26"]
    assert storm.event_type == "weather"
    assert len(storm.places) > 10
    assert "GDACS" in storm.summary


def test_an_error_payload_fails_loudly() -> None:
    with pytest.raises(ValueError, match="PortWatch returned an error"):
        parse_disruptions({"error": {"code": 400}})


def _series(
    normal: float, low: float, start: date, low_from: date, end: date
) -> list[tuple[date, float]]:
    out = []
    d = start
    while d <= end:
        out.append((d, low if d >= low_from else normal))
        d += timedelta(days=1)
    return out


def test_a_closure_is_dated_from_when_traffic_fell_and_keeps_its_baseline() -> None:
    """The 2026 Hormuz pattern: ~50 tankers a day, then ~1 from 1 March for seven months. The
    baseline is frozen when the spell starts, so the long closure does not lower its own normal."""
    days = _series(50, 1, date(2024, 1, 1), date(2026, 3, 1), date(2026, 9, 27))
    found = transit_drop(days, as_of=date(2026, 9, 27))
    assert found is not None
    start, recent, normal = found
    assert date(2026, 3, 1) <= start <= date(2026, 3, 5)  # once the 7-day mean is below half
    assert recent == pytest.approx(1)
    assert normal == pytest.approx(50)


def test_normal_traffic_and_a_recovery_are_not_flagged() -> None:
    steady = _series(50, 50, date(2024, 1, 1), date(2026, 3, 1), date(2026, 9, 27))
    assert transit_drop(steady, as_of=date(2026, 9, 27)) is None
    recovered = [(d, 1.0 if date(2026, 3, 1) <= d < date(2026, 6, 1) else 50.0) for d, _ in steady]
    assert transit_drop(recovered, as_of=date(2026, 9, 27)) is None


def test_too_little_history_is_not_judged() -> None:
    short = _series(50, 1, date(2026, 1, 1), date(2026, 3, 1), date(2026, 9, 27))
    assert transit_drop(short, as_of=date(2026, 9, 27)) is None
