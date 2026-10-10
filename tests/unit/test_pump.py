# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The pump gate for any country (offline, completion plan E14): a measured pass-through read
as held, partly passed or passed in full, and the scenario's pump move from it."""

from __future__ import annotations

from atlas_core.causal.pump import pump_move, reading
from atlas_core.causal.rules import load_rules


def test_a_measured_pass_through_is_read_against_fixed_thresholds() -> None:
    assert reading(0.06) == "held"  # Saudi Arabia, 2020-22
    assert reading(0.32) == "held"  # India
    assert reading(0.7) == "partly passed"
    assert reading(1.0) == "passed in full"
    assert reading(1.77) == "passed in full"  # Germany: taxes on top


def test_the_pump_move_is_crudes_rise_a_litre_times_the_pass_through() -> None:
    # $100 Brent up 10-20% is 6.3-12.6 cents a litre of crude; at 0.5, half of it.
    assert pump_move(100.0, (10.0, 20.0), 0.5) == [3.1, 6.3]
    # A fall moves the pump down; the range stays ordered.
    assert pump_move(100.0, (-20.0, -10.0), 1.0) == [-12.6, -6.3]


def test_the_edge_is_cited() -> None:
    edge = next(e for e in load_rules().edges if e.id == "crude-to-retail-diesel")
    assert set(edge.evidence) == {"imf-wp-16-254", "wb-global-fuel-prices"}
