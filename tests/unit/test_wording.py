# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The wording policy (Part 6): no relationship text may claim more than its class allows.
Correlation is never described as cause."""

from __future__ import annotations

from datetime import date
from itertools import product
from types import SimpleNamespace

import pytest

from atlas_core.relationships.statistical import confidence_of, describe, strength_of
from atlas_core.relationships.wording import (
    Confidence,
    RelationshipClass,
    overstates,
    phrase_for,
)


@pytest.mark.parametrize(("cls", "conf"), list(product(RelationshipClass, Confidence)))
def test_every_class_and_confidence_has_wording_within_its_class(
    cls: RelationshipClass, conf: Confidence
) -> None:
    phrase = phrase_for(cls, conf)
    for inverse in (False, True):
        text = phrase.sentence("Brent crude", "Indian basket", inverse=inverse)
        assert not overstates(text, cls), text
    assert phrase.caveat


def test_statistical_wording_never_says_cause() -> None:
    for conf in Confidence:
        phrase = phrase_for(RelationshipClass.STATISTICAL, conf)
        text = phrase.sentence("A", "B") + " " + phrase.caveat.replace("causes", "")
        assert "moved" in text
        assert not overstates(phrase.sentence("A", "B"), RelationshipClass.STATISTICAL)
    assert (
        "does not show that one causes the other"
        in phrase_for(RelationshipClass.STATISTICAL, Confidence.HIGH).caveat
    )


@pytest.mark.parametrize(
    "text",
    [
        "Brent causes the Indian basket to rise",
        "Imports drive refinery runs",
        "Stocks fell because of exports",
        "Higher prices lead to lower demand",
        "Demand is driven by price",
        "Imports affect refinery runs",
    ],
)
def test_causal_claims_are_caught_for_statistical_links(text: str) -> None:
    assert overstates(text, RelationshipClass.STATISTICAL)


def test_a_hypothesis_may_only_say_may_affect() -> None:
    assert not overstates(
        "Crude prices may affect airline costs", RelationshipClass.CAUSAL_HYPOTHESIS
    )
    assert overstates("Crude prices affect airline costs", RelationshipClass.CAUSAL_HYPOTHESIS)
    documented = phrase_for(RelationshipClass.DOCUMENTED_CAUSAL, Confidence.HIGH)
    assert documented.sentence("Jet fuel", "airline costs").startswith("Evidence suggests")


def row(**over: object) -> SimpleNamespace:
    base: dict[str, object] = {
        "r_pearson": 0.62,
        "r_spearman": 0.58,
        "ci_low": 0.5,
        "ci_high": 0.7,
        "lag": 2,
        "frequency": "weekly",
        "stable": True,
        "methods_disagree": False,
        "n": 300,
        "n_effective": 250.0,
        "q_value": 0.0004,
        "period_start": date(2010, 1, 1),
        "period_end": date(2026, 9, 1),
        "transformation": {"X": "log change", "Y": "log change"},
        "alignment": "X: weekly, as published; Y: weekly, as published",
        "pairs_tested": 3939,
    }
    base.update(over)
    return SimpleNamespace(**base)


@pytest.mark.parametrize(
    "over",
    [
        {},
        {"r_pearson": -0.45, "r_spearman": -0.4},
        {"lag": 0},
        {"lag": -3, "stable": False},
        {"methods_disagree": True, "r_pearson": 0.25},
        {"stable": None, "ci_low": None, "ci_high": None, "q_value": 0.0},
    ],
)
def test_described_relationships_never_overstate(over: dict[str, object]) -> None:
    words = describe(row(**over), "US crude stocks", "US crude imports", this_is_leader=True)
    for key in ("sentence", "timing", "detail"):
        assert not overstates(str(words[key]), RelationshipClass.STATISTICAL), words[key]
    assert "exploratory" in str(words["detail"])
    assert "X" not in str(words["detail"]).split()  # internal series keys never shown


def test_timing_names_who_comes_first() -> None:
    lead = describe(row(lag=2), "Imports", "Refinery runs", this_is_leader=True)
    assert lead["timing"] == "Changes in Imports have tended to come 2 weeks earlier."
    assert lead["timing_role"] == "this_leads"
    follow = describe(row(lag=2), "Refinery runs", "Imports", this_is_leader=False)
    assert follow["timing"] == "Changes in Imports have tended to come 2 weeks earlier."
    assert follow["timing_role"] == "other_leads"
    assert describe(row(lag=1), "A", "B", True)["timing"].endswith("1 week earlier.")


def test_strength_and_confidence_bands() -> None:
    assert strength_of(0.65) == "strong"
    assert strength_of(-0.35) == "moderate"
    assert strength_of(0.2) == "weak"
    assert confidence_of(0.7, True, False) is Confidence.HIGH
    assert confidence_of(0.7, True, True) is Confidence.MEDIUM
    assert confidence_of(0.25, False, False) is Confidence.LOW
