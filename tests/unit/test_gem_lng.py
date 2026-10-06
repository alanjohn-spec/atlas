# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""GEM LNG terminals: units become terminals, capacity adds up by status, dead terminals go."""

from __future__ import annotations

from typing import Any

from atlas_core.ontology.gem_lng import terminals


def unit(pid: str, status: str, mtpa: float | None, **kw: Any) -> dict[str, Any]:
    return {
        "ProjectID": pid,
        "TerminalName": f"Terminal {pid}",
        "Status": status,
        "CapacityinMtpa": mtpa,
        "Latitude": 25.9,
        "Longitude": 51.5,
        "FacilityType": "export",
        "Country/Area": "Qatar",
        **kw,
    }


def test_units_add_up_by_status_and_dead_terminals_are_left_out() -> None:
    out = terminals(
        [
            unit("T1", "operating", 7.8),
            unit("T1", "operating", 7.8),
            unit("T1", "construction", 8.0),
            unit("T1", "proposed", 16.0),  # not built: not counted
            unit("T2", "cancelled", 5.0),  # nothing live: no terminal
            unit("T3", "construction", 4.0, Floating="yes"),
        ]
    )
    by = {t["id"]: t for t in out}
    assert set(by) == {"T1", "T3"}
    assert (by["T1"]["operating_mtpa"], by["T1"]["construction_mtpa"]) == (15.6, 8.0)
    assert by["T1"]["status"] == "operating"
    assert by["T3"]["status"] == "construction"
    assert by["T3"]["floating"] is True
    assert by["T1"]["country_name"] == "Qatar"
