# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Event -> one place: the verdict is written from the numbers, in order physical, price, paths."""

from __future__ import annotations

from atlas_core.causal.place_view import PlaceFlow, verdict
from atlas_core.causal.scenario import Range


def flow(commodity: str, side: str, cut: float, delayed: float) -> PlaceFlow:
    return PlaceFlow(
        commodity=commodity, side=side, mt_year=10.0, cut_share=cut, delayed_share=delayed
    )


PRICE = Range(p10=20.0, p50=30.0, p90=40.0, unit="%")
FLAT = Range(p10=0.0, p50=0.0, p90=0.04, unit="%")


def test_cut_off_is_said_first_and_a_state_names_its_country() -> None:
    v = verdict("Kerala", "India", [flow("crude", "import", 0.42, 0.0)], PRICE, 8, ["hormuz"])
    assert v[0].startswith("Physically cut off (through India's routes): 42%")
    assert "Brent +20% to +40%" in v[1]
    assert v[2].startswith("8 curated paths from Hormuz reach Kerala")


def test_a_detour_is_not_a_cut_and_a_flat_price_is_said_in_words() -> None:
    v = verdict("Japan", None, [flow("crude", "import", 0.0, 0.99)], FLAT, 0, ["malacca"])
    assert v[0].startswith("Not cut off, but delayed: 99%")
    assert "barely moves" in v[1]
    assert v[2] == "No curated path reaches Japan's own factors beyond the world price."


def test_untouched_places_and_missing_data_are_told_apart() -> None:
    clear = verdict("Norway", None, [flow("crude", "import", 0.0, 0.0)], PRICE, 0, ["suez"])
    assert clear[0] == "No physical effect: none of Norway's routed crude or LNG passes Suez."
    unknown = verdict("Chad", None, [], PRICE, 0, ["suez"])
    assert unknown[0].startswith("ATLAS has no routed flows for Chad")


def test_an_exporter_that_cannot_ship_is_physically_hit() -> None:
    v = verdict("Gulfland", None, [flow("crude", "export", 1.0, 0.0)], PRICE, 0, ["hormuz"])
    assert v[0] == "100% of its routed crude exports cannot leave."
