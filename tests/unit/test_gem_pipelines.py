# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""GEM pipelines (offline): which segments are kept, routes, and capacities read from GEM's text."""

from __future__ import annotations

import json
from pathlib import Path

from atlas_core.ontology.gem_pipelines import GAS_FUELS, _number, read_pipelines, route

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


def test_the_gas_tracker_is_read_for_gas_only(tmp_path: Path) -> None:
    path = tmp_path / "gas.geojson"
    path.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    feature("P7", "Gas", "operating"),
                    feature("P8", "Gas", "proposed"),
                    feature("P9", "Oil", "operating"),
                ],
            }
        )
    )
    assert [f["properties"]["ProjectID"] for f in read_pipelines(path, GAS_FUELS)] == ["P7"]


def test_a_route_keeps_only_its_line_parts() -> None:
    # GEM writes unmapped gas segments as an empty geometry collection: no route.
    assert route({"type": "GeometryCollection", "geometries": []}) is None
    mixed = {
        "type": "GeometryCollection",
        "geometries": [LINE, {"type": "Point", "coordinates": [50.0, 26.0]}],
    }
    kept = route(mixed)
    assert kept is not None
    assert kept.geom_type == "LineString"
    two = route({"type": "GeometryCollection", "geometries": [LINE, LINE]})
    assert two is not None
    assert two.geom_type == "MultiLineString"
