# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Unit conversion against known, independently stated values (Part 9: data tests)."""

from __future__ import annotations

import pytest

from atlas_core.errors import InvalidInputError
from atlas_core.ontology.reference import load
from atlas_core.ontology.units import UnitRegistry, registry

R = registry()


@pytest.mark.parametrize(
    ("value", "src", "dst", "commodity", "expected"),
    [
        (1, "bbl", "m3", None, 0.158987294928),  # 42 gal x 3.785411784 L, exact
        (1000, "m3", "bbl", None, 6289.810770),
        (1, "Mbbl", "kbbl", None, 1000),
        (1, "kl", "bbl", None, 6.289810770),
        (1, "MMBtu", "GJ", None, 1.05505585262),
        (1, "bcm", "Bcf", None, 35.314666721),
        (2.5, "usd_gal", "usd_bbl", None, 105.0),
        (1, "Mbbl_d", "kbbl_d", None, 1000),
        (2000, "usd_oz_t", "usd_t", None, 64_301_493.137),
        (1, "kt", "kbbl", "crude_oil", 7.33),
        (1, "kt", "kbbl", "wti", 7.33),  # a grade inherits its parent's factor
        (1, "t", "bbl", "diesel", 7.46),
        (1, "t", "bbl", "lpg", 11.6),
        (1, "Bcf", "MMBtu", "natural_gas", 1_038_000),
        (1, "m3_gas", "MMBtu", "lng", 35.314666721 * 0.001038),
    ],
)
def test_known_conversions(
    value: float, src: str, dst: str, commodity: str | None, expected: float
) -> None:
    result = R.convert(value, src, dst, commodity=commodity)
    assert result.value == pytest.approx(expected, rel=1e-8)


def test_round_trip_is_identity() -> None:
    there = R.convert(123.456, "kbbl_d", "Mbbl_d")
    back = R.convert(there.value, "Mbbl_d", "kbbl_d")
    assert back.value == pytest.approx(123.456, rel=1e-12)


def test_mass_to_volume_needs_the_commodity() -> None:
    with pytest.raises(InvalidInputError, match="need the commodity"):
        R.convert(1, "t", "bbl")


def test_crude_factor_does_not_leak_to_other_commodities() -> None:
    gasoline = R.convert(1, "t", "bbl", commodity="gasoline")
    assert gasoline.value == pytest.approx(8.53)
    with pytest.raises(InvalidInputError):
        R.convert(1, "t", "bbl", commodity="copper")


def test_approximate_factors_are_flagged_and_cited() -> None:
    exact = R.convert(1, "bbl", "m3")
    approx = R.convert(1, "kt", "kbbl", commodity="crude_oil")
    assert not exact.approximate
    assert approx.approximate
    assert any("Energy Institute" in c for c in approx.citations)


def test_unknown_units_and_commodities_are_rejected() -> None:
    with pytest.raises(InvalidInputError, match="Unknown unit"):
        R.convert(1, "furlong", "bbl")
    with pytest.raises(InvalidInputError, match="Unknown commodity"):
        R.convert(1, "t", "bbl", commodity="unobtainium")


def test_price_dimensions_do_not_mix_currencies() -> None:
    with pytest.raises(InvalidInputError):
        R.convert(80, "usd_bbl", "inr_bbl")


def test_reference_data_is_coherent() -> None:
    ref = load()
    assert {c.key for c in ref.commodities} >= {"crude_oil", "natural_gas", "diesel", "jet_fuel"}
    assert len({m.id for m in ref.metrics}) == len(ref.metrics)
    assert all(s.licence for s in ref.sources.sources), "every source names a licence"


def test_registry_rejects_incoherent_reference() -> None:
    ref = load()
    broken = ref.units.model_copy(update={"conversions": []})
    registry_without_edges = UnitRegistry(ref.model_copy(update={"units": broken}))
    with pytest.raises(InvalidInputError):
        registry_without_edges.convert(1, "bbl", "m3")
