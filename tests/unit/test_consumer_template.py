# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The consumer template (offline): endpoints from UN product-by-sector figures."""

from __future__ import annotations

from datetime import date

from atlas_core.causal.consumer_template import build


def test_endpoints_sum_their_parts_and_unsplit_diesel_stays_its_own_row() -> None:
    got = {  # thousand tonnes: an India-like year
        ("4670", "NA"): 86_000.0,
        ("4670", "1221"): 2_000.0,
        ("4670", "1232"): 600.0,
        ("4670", "1232F"): 200.0,
        ("4670", "1234"): 80_000.0,
        ("4652", "NA"): 37_000.0,
        ("4652", "1221"): 37_000.0,
        ("4630", "NA"): 30_000.0,
        ("4630", "1231"): 26_000.0,
    }
    found = build(date(2023, 1, 1), got, 70.0, (50.0, 100.0))
    assert found is not None
    rows = {r.label: r for r in found.rows}
    assert rows["Farming and forestry"].mbbl_year == round(400 * 7.33 / 1000, 2)  # less fishing
    assert rows["Fishing"].mbbl_year == round(200 * 7.33 / 1000, 2)
    assert rows["Diesel the country does not split by sector"].share == round(80_000 / 153_000, 3)
    assert "Aviation (domestic and international)" not in rows  # nothing reported: no row
    assert "93% of its diesel is not split by sector" in found.note
    # a month of 153 Mt at 7.33 b/t, $70 and +50%: 1,121.5 million barrels / 12 x 35
    assert found.extra_usd_m_month[0] == round(153_000 * 7.33 / 1000 / 12 * 70 * 0.5, 1)


def test_a_country_with_no_oil_figures_has_no_template() -> None:
    assert build(date(2023, 1, 1), {("4670", "NA"): 0.0}, 70.0, (50.0, 100.0)) is None
