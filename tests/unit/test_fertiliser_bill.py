# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Farmers' fertiliser bills (offline, plan E12): nitrogen priced as urea, times the move."""

from __future__ import annotations

from atlas_core.causal.fertiliser_bill import UREA_N_SHARE, extra


def test_nitrogen_is_priced_as_urea_and_moved_by_the_range() -> None:
    assert round(UREA_N_SHARE, 3) == 0.467  # CO(NH2)2: 28 of 60 by weight
    # 2.8 million t of N = 6 million t of urea a year = 0.5 a month, at $400: $200m a month.
    bill, more = extra(2_800_000, 400.0, (25.0, 10.0))
    assert bill == 200.0
    assert more == [20.0, 50.0]  # ordered low to high
