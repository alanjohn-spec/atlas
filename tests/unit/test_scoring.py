# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The scoring stage (offline): burden against a yardstick."""

from __future__ import annotations

from atlas_core.causal.scoring import burden


def test_burden_is_a_months_cost_over_a_month_of_the_yardstick() -> None:
    # India: $4.3-9.0bn a month against $3.96 trillion a year of GDP.
    assert burden([4_313.8, 8_981.8], 3_956_067) == [1.309, 2.724]


def test_no_yardstick_no_burden() -> None:
    assert burden([10.0, 20.0], None) is None
    assert burden([10.0, 20.0], 0) is None
