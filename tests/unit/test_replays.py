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


def test_abqaiq_is_inside_once_spare_capacity_is_counted() -> None:
    # Brent spot 13 Sep 2019 $61.25 -> 16 Sep $68.42 (+11.7%); OPEC spare Aug 2019 2.16 mb/d.
    without, _ = score(BY_ID["abqaiq-2019"], edges(), 61.25, 68.42, None)
    price, verdict = score(BY_ID["abqaiq-2019"], edges(), 61.25, 68.42, None, (2.16, 2.16), 1.0)
    assert verdict == "inside"
    assert price is not None
    assert without is not None
    assert price.p50 < without.p50  # spare capacity outside the plants covered part of the loss
    assert price.p10 < 11.7 - 1  # no longer on the edge


def test_the_long_2026_closure_is_inside_but_september_is_above() -> None:
    gulf = (2.215, 2.195)  # Feb 2026: almost all of OPEC's spare capacity is behind Hormuz
    _, spring = score(BY_ID["hormuz-2026-marjun"], edges(), 70.9, 102.8, None, gulf, 4.5)
    assert spring == "inside"
    _, september = score(BY_ID["hormuz-2026-sep"], edges(), 70.9, 114.1, None, gulf, 4.5)
    assert september == "above"  # inventories had run down


def test_the_red_sea_detour_is_absorbed_by_spare_capacity() -> None:
    # Nov 2023 $82.9 -> Dec 2023-Feb 2024 average $80.4; OPEC spare Nov 2023 3.2 mb/d.
    without, plain = score(BY_ID["red-sea-2024"], edges(), 82.9, 80.4, 15.3)
    assert plain == "below"  # with no buffer the detour model overstates the price
    assert without is not None
    assert without.p10 > 0
    price, verdict = score(BY_ID["red-sea-2024"], edges(), 82.9, 80.4, 15.3, (3.209, 3.149), 8.4)
    assert price is not None
    assert price.p90 == 0  # spare capacity outside the Red Sea covers the oil held at sea
    assert verdict == "inside, within normal movement"


def test_a_detour_without_route_data_and_sanctions_are_not_replayed() -> None:
    assert score(BY_ID["red-sea-2024"], edges(), 82.9, 80.4, None) == (None, "not replayed")
    assert score(BY_ID["russia-2022"], edges(), 74.2, 117.2, None) == (None, "not replayed")


def test_every_replay_cites_evidence_in_the_rule_set_or_says_why_not() -> None:
    known = {e.id for e in load_rules().evidence}
    for r in REPLAYS:
        assert set(r.evidence) <= known, r.id
        assert r.evidence or r.kind == "out_of_scope", r.id


def test_harvey_is_above_a_regional_outage_is_not_a_world_crude_shock() -> None:
    # Refineries that stop buy less crude: the engine moves Brent down; Brent rose 3.9%.
    price, verdict = score(BY_ID["harvey-2017"], edges(), 51.85, 53.89, None, (2.01, 2.01), 1.0)
    assert price is not None
    assert price.p90 < 0
    assert verdict == "above"


def test_libya_is_above_spare_capacity_is_too_good_a_substitute() -> None:
    price, verdict = score(BY_ID["libya-2011"], edges(), 96.5, 117.6, None, (4.02, 4.02), 2.0)
    assert price is not None
    assert price.p90 < 21.5
    assert verdict == "above"


def test_the_2022_release_is_listed_not_replayed() -> None:
    _, verdict = score(BY_ID["us-spr-2022"], edges(), 112.0, 100.0, None)
    assert verdict == "not replayed"
