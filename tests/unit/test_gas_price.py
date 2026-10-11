# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The gas price where LNG sets it (offline, completion plan E12): lost LNG as a share of the
LNG-priced market's gas, priced out through a cited short-run demand elasticity."""

from __future__ import annotations

import numpy as np

from atlas_core.causal.gas_price import price_rise
from atlas_core.causal.rules import load_rules


def test_a_lost_share_over_the_elasticity_is_the_price_move() -> None:
    # 100 Mt of LNG = 136 bcm, 10% of a 1,360 bcm market; elasticity 0.1 -> +100%.
    draws = price_rise((100.0, 100.0), 1360.0, (0.1, 0.1), 1.36)
    assert np.allclose(draws, 100.0)


def test_the_range_brackets_the_elasticity_and_the_lost_volume() -> None:
    draws = price_rise((60.0, 78.0), 1359.0, (0.05, 0.38), 1.36)
    lo = 60 * 1.36 / 1359 / 0.38 * 100
    hi = 78 * 1.36 / 1359 / 0.05 * 100
    assert lo <= draws.min() <= draws.max() <= hi
    assert np.percentile(draws, 10) < np.percentile(draws, 90)


def test_the_same_inputs_give_the_same_draws() -> None:
    a = price_rise((60.0, 78.0), 1359.0, (0.05, 0.38), 1.36)
    b = price_rise((60.0, 78.0), 1359.0, (0.05, 0.38), 1.36)
    assert np.array_equal(a, b)


def test_the_edge_carries_its_cited_parameters() -> None:
    rules = load_rules()
    edge = next(e for e in rules.edges if e.id == "lng-to-gas-price")
    assert (edge.params["demand_elasticity"].low, edge.params["demand_elasticity"].high) == (
        0.05,
        0.38,
    )
    assert edge.params["bcm_per_mt"].low == 1.36
    assert {"bancaditalia-qef-941", "oapec-conversion"} <= set(edge.evidence)


def test_fertiliser_moves_by_gas_cost_share_of_the_gas_move() -> None:
    from atlas_core.causal.gas_price import fertiliser_rise

    gas = np.full(2000, 50.0)
    fert = fertiliser_rise(gas, (0.7, 0.9))
    assert 35.0 <= fert.min() <= fert.max() <= 45.0
    assert np.array_equal(fert, fertiliser_rise(gas, (0.7, 0.9)))  # same seed, same draws
    edge = next(e for e in load_rules().edges if e.id == "gas-to-fertiliser")
    share = edge.params["gas_cost_share"]
    assert (share.low, share.high) == (0.7, 0.9)


def test_a_stopped_terminal_loses_the_worlds_average_run_up_to_full() -> None:
    from atlas_core.causal.gas_price import TERMINAL_RUN

    # IGU: 437 Mt traded in 2025; GEM: 501 Mt a year of operating export capacity.
    assert round(TERMINAL_RUN[0], 3) == 0.872
    assert TERMINAL_RUN[1] == 1.0
