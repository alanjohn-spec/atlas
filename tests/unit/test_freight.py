# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Freight pressure (offline, completion plan E13): extra tanker-days of a detour, and the
tanker-days a cargo that cannot sail frees, against the routed fleet's normal tonne-days."""

from __future__ import annotations

import pytest

from atlas_core.causal.freight import pressure
from atlas_core.causal.rules import load_rules


def test_a_detour_adds_its_tonne_days_and_a_blocked_cargo_frees_its_own() -> None:
    # Fleet: 1,000 kt at 20 days = 20,000 kt-days. 100 kt rerouted 10 days longer = +5%;
    # 50 kt blocked that normally sails 16 days = 800 kt-days freed = 4%.
    detour, freed = pressure([(100.0, 10.0, 50.0, 16.0)], 1000.0, 20.0, 1.0)
    assert detour == pytest.approx(5.0)
    assert freed == pytest.approx(4.0)


def test_a_partial_closure_scales_both() -> None:
    detour, freed = pressure([(100.0, 10.0, 50.0, 16.0)], 1000.0, 20.0, 0.5)
    assert detour == pytest.approx(2.5)
    assert freed == pytest.approx(2.0)


def test_no_fleet_is_no_pressure() -> None:
    assert pressure([(100.0, 10.0, 0.0, 0.0)], 0.0, 20.0, 1.0) == (0.0, 0.0)


def test_the_edge_is_cited() -> None:
    edge = next(e for e in load_rules().edges if e.id == "transit-to-tanker-demand")
    assert edge.evidence == ["eia-red-sea-2024"]
