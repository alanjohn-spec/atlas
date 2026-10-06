# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""GDELT news watches: counting rows near a watch, and finding spikes in daily shares."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from atlas_core.routes.news import ALL, Watch, count_lines, read_watches, spells

HORMUZ = Watch(
    key="hormuz",
    name="Strait of Hormuz",
    lat=26.3,
    lon=56.86,
    radius_km=250,
    places=["portwatch:chokepoint6"],
    event_type="chokepoint_disruption",
)


def row(root: str, mentions: int, geo: str, lat: float, lon: float, url: str) -> str:
    cols = [""] * 61
    cols[28], cols[33], cols[51], cols[56], cols[57], cols[60] = (
        root, str(mentions), geo, str(lat), str(lon), url,
    )  # fmt: skip
    return "\t".join(cols)


def test_only_conflict_rows_placed_near_the_watch_count() -> None:
    lines = [
        row("19", 10, "4", 27.18, 56.27, "https://a/bandar-abbas"),  # fighting, ~100 km away
        row("19", 7, "4", 27.18, 56.27, "https://a/bandar-abbas"),  # same article: max, not sum
        row("04", 50, "4", 27.18, 56.27, "https://a/consult"),  # consult: not conflict
        row("18", 30, "1", 32.0, 53.0, "https://a/iran"),  # country centroid: too coarse
        row("18", 20, "4", 35.7, 51.4, "https://a/tehran"),  # ~1,100 km away
    ]
    t = count_lines(lines, [HORMUZ])
    assert (t["hormuz"].events, t["hormuz"].mentions) == (2, 17)
    assert t["hormuz"].top_urls() == ["https://a/bandar-abbas"]
    assert t[ALL].mentions == 117  # every row is in the denominator


def _days(shares: list[int], start: date = date(2026, 1, 1)) -> list[tuple[date, int, int]]:
    return [(start + timedelta(days=i), m, 10_000) for i, m in enumerate(shares)]


def test_a_spike_starts_freezes_its_normal_and_ends() -> None:
    quiet = [10] * 31
    crisis = [100, 150, 200, 180, 160, 150, 140, 130]  # a long crisis stays one spike
    calm = [12] * 10
    found = spells(_days(quiet + crisis + calm))
    assert len(found) == 1
    s = found[0]
    assert s.starts_on == date(2026, 2, 1)  # the first day that was itself above the line
    assert s.ended_on is not None
    assert s.ended_on < date(2026, 2, 20)
    assert s.normal_mentions == 10.0
    assert s.ratio > 10


def test_quiet_days_and_small_counts_are_never_spikes() -> None:
    assert spells(_days([10] * 60)) == []
    assert spells(_days([1] * 31 + [12] * 5)) == []  # 12x the share, but under 20 a day


def test_a_gap_in_the_counted_days_ends_a_spike() -> None:
    before = _days([10] * 31 + [200] * 5)
    after = _days([200] * 40, start=date(2026, 6, 1))
    found = spells(before + after)
    assert found[0].ended_on == date(2026, 2, 5)


def test_watches_file_is_valid() -> None:
    watches = read_watches()
    assert {"hormuz", "bab_el_mandeb", "suez"} <= {w.key for w in watches}


def test_a_watch_place_must_be_linkable(tmp_path: Path) -> None:
    bad = tmp_path / "w.yaml"
    bad.write_text(
        "watches:\n  - {key: x, name: X, lat: 0, lon: 0, radius_km: 10, places: [port1],"
        " event_type: supply_disruption}\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="portwatch"):
        read_watches(bad)
