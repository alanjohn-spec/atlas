# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""EIA US refinery capacity (offline): the generated file, and how sites add up per map plant."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from atlas_core.ontology.eia_refineries import (
    EiaRefineriesFile,
    EiaRefinery,
    capacity_by_match,
    nice,
    read_eia_refineries,
)

FILE = Path(__file__).resolve().parents[2] / "data" / "facilities" / "eia_us_refineries.yaml"


def refinery(key: str, cap: int, match: str | None = None) -> EiaRefinery:
    return EiaRefinery(
        key=key, company="SUNCOR ENERGY (USA) INC", corporation="SUNCOR ENERGY INC", state="CO",
        site="COMMERCE CITY EAST", capacity_bpcd=cap, place="Commerce City city, CO",
        lat=39.8, lon=-104.9, match=match,
    )  # fmt: skip


def test_the_generated_file_adds_up_to_eias_us_total() -> None:
    data = read_eia_refineries(FILE)
    assert data.year == 2026
    assert len(data.refineries) == 124
    # EIA: 18.2 million b/cd operable on 1 January 2026 (refcap26, table 1).
    assert sum(r.capacity_bpcd for r in data.refineries) == 18_160_493


def test_sites_of_one_plant_add_up_on_its_map_refinery() -> None:
    data = EiaRefineriesFile(
        report="refcap26.xlsx",
        refineries=[
            refinery("eia-co-east", 36_000, "osm-w134992178"),
            refinery("eia-co-west", 67_000, "osm-w134992178"),
            refinery("eia-co-new", 5_000),
        ],
    )
    groups = capacity_by_match(data)
    assert list(groups) == ["osm-w134992178"]
    assert sum(r.capacity_bpcd for r in groups["osm-w134992178"]) == 103_000


def test_a_match_must_be_an_openstreetmap_key() -> None:
    with pytest.raises(ValidationError):
        refinery("eia-co-east", 1, "us-baytown-ref")  # a DEMO point is never matched


def test_indias_refinery_capacities_add_up_to_ppacs_total() -> None:
    from atlas_core.ontology.ppac_refineries import barrels_a_day, read_ppac_capacity

    data = read_ppac_capacity(FILE.with_name("ppac_refinery_capacity.yaml"))
    assert data.total_kt_y == 267_116  # PPAC, 1 April 2026
    assert len(data.refineries) == 24
    # 1 million tonnes a year is about 20,000 barrels a day at 7.33 barrels a tonne.
    assert barrels_a_day(1000) == 20_000  # 20,082, to the nearest thousand
    assert barrels_a_day(15_500) == 311_000  # Kochi


def test_eia_names_read_in_normal_case_with_initials_kept() -> None:
    assert nice("HF SINCLAIR TULSA REFINING LLC") == "HF Sinclair Tulsa Refining LLC"
    assert nice("EXXONMOBIL REFINING & SUPPLY CO") == "Exxonmobil Refining & Supply Co"
    assert nice("LION OIL CO") == "Lion Oil Co"
    assert nice("SUNCOR ENERGY (USA) INC") == "Suncor Energy (USA) Inc"
