# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""GEM pipelines (offline): which segments are kept, and capacities read from GEM's text."""

from __future__ import annotations

import json
from pathlib import Path

from atlas_core.ontology.gem_pipelines import _number, read_pipelines

LINE = {"type": "LineString", "coordinates": [[49.7, 25.9], [38.3, 23.9]]}


def feature(pid: str, fuel: str, status: str, geometry: object = LINE) -> dict[str, object]:
    return {
        "type": "Feature",
        "geometry": geometry,
        "properties": {"ProjectID": pid, "Fuel": fuel, "Status": status, "PipelineName": pid},
    }


def test_only_operating_or_building_oil_and_ngl_lines_with_a_route_are_kept(
    tmp_path: Path,
) -> None:
    path = tmp_path / "pipelines.geojson"
    path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    feature("P1", "Oil", "operating"),
                    feature("P2", "NGL", "construction"),
                    feature("P3", "Oil", "cancelled"),
                    feature("P4", "Gas", "operating"),
                    feature("P5", "Oil", "operating", geometry=None),  # no mapped route
                ],
            }
        )
    )
    assert [f["properties"]["ProjectID"] for f in read_pipelines(path)] == ["P1", "P2"]


def test_capacity_text_is_read_as_a_number_or_left_out() -> None:
    assert _number("5,000,000.00") == 5_000_000
    assert _number(1800000.0) == 1_800_000
    assert _number("--") is None
    assert _number("  -- ") is None
    assert _number(None) is None
