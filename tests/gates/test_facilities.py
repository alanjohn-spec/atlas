# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Real facilities stay coherent with the series bound to them and with the DEMO set."""

from __future__ import annotations

from pathlib import Path

from atlas_core.ontology.demo import read_demo
from atlas_core.ontology.facilities import read_facilities
from atlas_core.pipelines.framework.dataset_config import all_configs

REPO = Path(__file__).resolve().parents[2]
FACILITIES = read_facilities(REPO / "data" / "facilities" / "facilities.yaml")


def test_every_refinery_series_points_at_a_real_facility_and_back() -> None:
    refining = all_configs()["ppac_india_refining"]
    by_key = {p.key: p for p in FACILITIES.points}
    bound = {
        s.entity.natural_key: s.source_key
        for s in refining.series
        if s.entity.source == "wikidata"
    }
    for key, source_key in bound.items():
        assert key in by_key, key
        assert by_key[key].ppac == source_key
    with_rows = {p.key for p in FACILITIES.points if p.ppac}
    assert with_rows == set(bound)


def test_every_wikidata_entity_reference_in_configs_exists() -> None:
    keys = {p.key for p in FACILITIES.points}
    for config in all_configs().values():
        for s in config.series:
            if s.entity.source == "wikidata":
                assert s.entity.natural_key in keys, (config.id, s.entity.natural_key)


def test_demo_set_does_not_duplicate_a_real_facility() -> None:
    demo = read_demo(REPO / "data" / "demo" / "facilities.yaml")
    real = {(p.type, p.name.split(" (")[0].lower()) for p in FACILITIES.points}
    for p in demo.points:
        assert (p.type, p.name.lower()) not in real, p.key
