# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Sea routing on the bundled maritime network (offline): passages, closures, vessel rules."""

from __future__ import annotations

import pytest

from atlas_core.routes.sea import closable, closure_effect, passage_of, route

RAS_TANURA = (50.1229, 26.6717)
NINGBO = (121.8818, 29.9208)
KOCHI = (76.2592, 9.9694)
HOUSTON = (-95.0, 29.7)
ROTTERDAM = (4.05, 51.95)
HORMUZ, MALACCA, BAB_EL_MANDEB, PANAMA, SUEZ = (
    "chokepoint6",
    "chokepoint5",
    "chokepoint4",
    "chokepoint2",
    "chokepoint1",
)


def test_a_gulf_to_china_voyage_passes_hormuz_and_malacca() -> None:
    r = route(RAS_TANURA, NINGBO)
    assert r is not None
    assert set(r.passages) == {HORMUZ, MALACCA}
    assert r.distance_nm == pytest.approx(5844, abs=50)
    assert r.days == pytest.approx(r.distance_nm / 12.5 / 24, abs=0.1)


def test_closing_malacca_detours_through_the_indonesian_straits() -> None:
    e = closure_effect(RAS_TANURA, NINGBO, [MALACCA])
    assert e.affected is True
    assert e.rerouted is not None
    assert MALACCA not in e.rerouted.passages
    assert e.added_nm == pytest.approx(625, abs=60)


def test_kerala_crude_does_not_pass_malacca_and_hormuz_has_no_sea_bypass() -> None:
    malacca = closure_effect(RAS_TANURA, KOCHI, [MALACCA])
    assert malacca.affected is False
    assert malacca.added_nm == 0
    hormuz = closure_effect(RAS_TANURA, KOCHI, [HORMUZ])
    assert hormuz.affected is True
    assert hormuz.rerouted is None  # Gulf exports have no sea route around Hormuz
    assert hormuz.added_days is None


def test_vessel_size_decides_which_canals_a_tanker_can_use() -> None:
    vlcc = route(HOUSTON, NINGBO)
    assert vlcc is not None
    assert PANAMA not in vlcc.passages
    assert SUEZ not in vlcc.passages
    suezmax = route(HOUSTON, NINGBO, vessel="suezmax")  # fits Suez laden, not Panama
    assert suezmax is not None
    assert PANAMA not in suezmax.passages
    aframax = route(HOUSTON, NINGBO, vessel="aframax")  # small enough for the Panama Canal
    assert aframax is not None
    assert PANAMA in aframax.passages


def test_red_sea_closure_sends_suezmaxes_round_the_cape() -> None:
    e = closure_effect(RAS_TANURA, ROTTERDAM, [BAB_EL_MANDEB], vessel="suezmax")
    assert e.affected is True
    assert e.added_days is not None
    assert 12 < e.added_days < 20  # about 4,800 nm more at 13 knots


def test_only_known_passages_can_be_closed() -> None:
    assert passage_of(HORMUZ) == "ormuz"
    assert HORMUZ in closable()
    with pytest.raises(ValueError, match="router can close"):
        passage_of("chokepoint11")  # Taiwan Strait: not a passage the network can block
