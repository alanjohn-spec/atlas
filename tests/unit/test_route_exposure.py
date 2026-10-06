# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Route exposure on a small hand-made port list (offline): flows split by port tonnage, routed,
and summed by chokepoint; pipeline pairs are not routed."""

from __future__ import annotations

from datetime import date

import pytest

from atlas_core.ontology.ports import Port, PortsFile
from atlas_core.routes.exposure import exposure_of


def port(key: str, country: str, lon: float, lat: float, exp_t: float, imp_t: float) -> Port:
    return Port(
        key=key, name=key, country=country, lon=lon, lat=lat, tankers=1,
        exp_t=exp_t, imp_t=imp_t, imp=0, exp=0,
    )  # fmt: skip


PORTS = PortsFile(
    ports=[
        port("port1", "IRQ", 48.82, 29.68, 100e6, 0),  # Basrah Oil Terminal
        port("port2", "SAU", 49.98, 26.80, 75e6, 0),  # Juaymah (Gulf)
        port("port3", "SAU", 38.27, 23.95, 25e6, 0),  # Yanbu (Red Sea)
        port("port4", "IND", 69.81, 22.36, 0, 60e6),  # Sikka (west coast)
        port("port5", "IND", 86.67, 20.26, 0, 40e6),  # Paradip (east coast)
        port("port6", "USA", -95.0, 29.7, 0, 50e6),
    ]
)
PERIOD = (date(2025, 3, 1), date(2026, 2, 1))


def test_gulf_crude_to_india_passes_hormuz_unless_it_left_from_the_red_sea() -> None:
    ex = exposure_of("IND", {"IRQ": 100.0, "SAU": 100.0}, PORTS, PERIOD)
    assert ex.total_kt == 200
    # Iraq: all through Hormuz. Saudi: the 75% loaded in the Gulf; Yanbu's 25% does not.
    assert ex.by_passage["chokepoint6"] == pytest.approx(175)
    assert ex.by_passage.get("chokepoint4", 0) == pytest.approx(25)  # Yanbu leaves by the Red Sea


def test_pipeline_pairs_are_not_routed() -> None:
    ex = exposure_of("USA", {"CAN": 80.0}, PORTS, PERIOD)
    assert ex.by_passage == {"pipeline": 80.0}


def test_an_origin_without_ports_is_unrouted_not_guessed() -> None:
    ex = exposure_of("IND", {"KAZ": 10.0}, PORTS, PERIOD)
    assert ex.by_passage == {"unrouted": 10.0}
