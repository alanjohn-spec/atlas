# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Substitutes (offline, completion plan E15): shown by direction, never sized, each cited."""

from __future__ import annotations

from atlas_core.causal.rules import load_rules
from atlas_core.causal.scenario import Edges, Range, Step
from atlas_core.causal.substitutes import substitute_steps

EDGES = Edges(
    params={},
    evidence={
        "gasoline-to-ethanol": ["eia-ethanol-blend-2022"],
        "crude-to-ev-sales": ["cba-ev-sales-2026"],
        "gas-to-coal-for-power": ["bancaditalia-qef-941"],
    },
)
GAS = Step(
    stage="market", place="World", node="lng_gas_price", label="gas",
    value=Range(p10=20.0, p50=32.0, p90=83.0, unit="%"), direction="up", edges=[], evidence=[],
    explanation="",
)  # fmt: skip


def test_a_crude_and_gas_rise_reach_three_substitutes_with_no_value() -> None:
    steps = substitute_steps(EDGES, 72.0, GAS)
    assert [s.node for s in steps] == ["ethanol_blending", "ev_sales", "coal_for_power"]
    assert all(s.value is None for s in steps)  # direction only, never an invented size
    assert all(s.direction == "up" for s in steps)
    assert all(s.evidence for s in steps)


def test_no_price_move_no_substitute() -> None:
    assert substitute_steps(EDGES, None, None) == []
    assert [s.direction for s in substitute_steps(EDGES, -5.0, None)] == ["down", "down"]


def test_the_ev_link_is_a_hypothesis_not_a_documented_cause() -> None:
    edge = next(e for e in load_rules().edges if e.id == "crude-to-ev-sales")
    assert edge.relationship_class == "CAUSAL_HYPOTHESIS"
