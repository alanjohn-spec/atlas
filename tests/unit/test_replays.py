# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Replays of past events on the curated rule set (offline), with EIA's Brent prices fixed here
so a change to the engine that moves a verdict fails loudly."""

from __future__ import annotations

from atlas_core.causal.replays import REPLAYS, score
from atlas_core.causal.rules import load_rules
from atlas_core.causal.scenario import Edges, Param


def edges() -> Edges:
    rules = load_rules()
    return Edges(
        params={
            e.id: {k: Param(**v.model_dump()) for k, v in e.params.items()} for e in rules.edges
        },
        evidence={e.id: list(e.evidence) for e in rules.edges},
    )


BY_ID = {r.id: r for r in REPLAYS}


def test_abqaiq_lands_at_the_bottom_of_the_range() -> None:
    # Brent spot 13 Sep 2019 $61.25 -> 16 Sep $68.42 (+11.7%).
    price, verdict = score(BY_ID["abqaiq-2019"], edges(), 61.25, 68.42, None)
    assert verdict == "inside"
    assert price is not None
    assert price.p10 <= 11.7 < price.p10 + 2  # only just: a short outage is priced less


def test_the_long_2026_closure_is_inside_but_september_is_above() -> None:
    _, spring = score(BY_ID["hormuz-2026-marjun"], edges(), 70.9, 102.8, None)
    assert spring == "inside"
    _, september = score(BY_ID["hormuz-2026-sep"], edges(), 70.9, 114.1, None)
    assert september == "above"  # inventories had run down


def test_the_red_sea_detour_is_overstated() -> None:
    # Nov 2023 $82.9 -> Dec 2023-Feb 2024 average $80.4: Brent fell as tankers detoured.
    price, verdict = score(BY_ID["red-sea-2024"], edges(), 82.9, 80.4, 15.3)
    assert verdict == "below"
    assert price is not None
    assert price.p10 > 0


def test_a_detour_without_route_data_and_sanctions_are_not_replayed() -> None:
    assert score(BY_ID["red-sea-2024"], edges(), 82.9, 80.4, None) == (None, "not replayed")
    assert score(BY_ID["russia-2022"], edges(), 74.2, 117.2, None) == (None, "not replayed")


def test_every_replay_cites_evidence_in_the_rule_set_or_says_why_not() -> None:
    known = {e.id for e in load_rules().evidence}
    for r in REPLAYS:
        assert set(r.evidence) <= known, r.id
        assert r.evidence or r.kind == "out_of_scope", r.id
