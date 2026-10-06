# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""OpenStreetMap refineries: the generated file is valid, and a malformed one is refused."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from atlas_core.ontology.osm_refineries import read_osm_refineries

FILE = Path(__file__).resolve().parents[2] / "data" / "facilities" / "osm_refineries.yaml"


def test_the_generated_file_is_valid_and_names_no_tank_farms() -> None:
    data = read_osm_refineries(FILE)
    assert len(data.refineries) > 300
    names = " ".join(r.name.lower() for r in data.refineries)
    assert "tank farm" not in names
    assert "terminal" not in names


def test_a_bad_osm_reference_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "r.yaml"
    bad.write_text(
        'refineries:\n  - {key: "osm-n1", name: X, lat: 1, lon: 1, osm: "place/1"}\n',
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        read_osm_refineries(bad)
