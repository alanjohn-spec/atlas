# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Days of oil cover (offline): the formula, and the checks that drop reporting gaps."""

from __future__ import annotations

from datetime import date

import pytest

from atlas_core.oil_cover import cover_days, credible


def test_cover_is_stocks_over_a_days_use_in_that_month() -> None:
    # India, January 2025 (JODI, kt): crude 6,057 + products 13,229, demand 20,490 in 31 days.
    assert cover_days(6_057, 13_229, 20_490, date(2025, 1, 1)) == pytest.approx(29.18, abs=0.01)
    # February has 28 days, so the same stocks and demand cover fewer days.
    assert cover_days(10, 10, 28, date(2025, 2, 1)) == pytest.approx(20)
    assert cover_days(10, 10, 0, date(2025, 2, 1)) is None


def test_zero_products_stocks_are_a_gap_not_oil() -> None:
    assert not credible(0, 50, [50] * 12)  # Kuwait reports 0 products stocks


def test_a_partial_month_of_demand_is_dropped() -> None:
    history = [1_336, 1_363, 1_417, 1_372, 1_399, 1_388, 1_448, 1_384, 1_338, 1_453, 1_381, 1_395]
    assert not credible(500, 28, history)  # Chile, July 2026: a partial first entry
    assert credible(500, 1_329, history)
    assert credible(500, 28, history[:5])  # too little history to judge
