# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""GEM oil and gas fields (offline, completion plan D11): parents parsed as GEM prints them,
liquids and gas from the latest year only, and fields with no location left off the map."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from atlas_core.causal.energy_view import DAYS_A_MONTH
from atlas_core.ontology.gem_fields import MAIN, PRODUCTION, parse_parents, production, read_fields

MAIN_HEADER = ["Unit ID", "Unit Name", "Country/Area", "Status", "Fuel type", "Operator",
               "Parent(s)", "Latitude", "Longitude", "Basin", "Onshore/Offshore",
               "Wiki URL (field)"]  # fmt: skip
PROD_HEADER = ["Unit ID", "Fuel description", "Quantity (converted)", "Units (converted)",
               "Data Year"]  # fmt: skip


def test_parents_with_and_without_shares() -> None:
    assert parse_parents("Aker BP ASA [50.0%]; Equinor ASA [30%]; DNO ASA") == (
        ("Aker BP ASA", 50.0),
        ("Equinor ASA", 30.0),
        ("DNO ASA", None),
    )
    assert parse_parents("") == ()


def test_production_takes_the_latest_year_and_adds_its_liquids() -> None:
    rows = [
        {"Unit ID": "U1", "Fuel description": "oil", "Quantity (converted)": 36.5,
         "Units (converted)": "million bbl/y", "Data Year": 2022},
        {"Unit ID": "U1", "Fuel description": "oil", "Quantity (converted)": 73.0,
         "Units (converted)": "million bbl/y", "Data Year": 2024},
        {"Unit ID": "U1", "Fuel description": "condensate", "Quantity (converted)": 36.5,
         "Units (converted)": "million bbl/y", "Data Year": 2024},
        {"Unit ID": "U1", "Fuel description": "NGL", "Quantity (converted)": 100.0,
         "Units (converted)": "million bbl/y", "Data Year": 2024},
        {"Unit ID": "U1", "Fuel description": "gas", "Quantity (converted)": 900.0,
         "Units (converted)": "million m³/y", "Data Year": 2024},
    ]  # fmt: skip
    # (73 + 36.5) million barrels a year = 300,000 b/d; NGLs left out.
    assert production(rows) == {"U1": (2024, 300000, 900.0)}


def test_a_field_without_a_location_is_left_off(tmp_path: Path) -> None:
    book = openpyxl.Workbook()
    main = book.active
    assert main is not None
    main.title = MAIN
    main.append(MAIN_HEADER)
    main.append(["U1", "Located Field", "Norway", "operating", "oil", "Op", "A [60%]; B", 60.0,
                 2.0, "North Sea", "offshore", ""])  # fmt: skip
    main.append(["U2", "Unlocated Field", "Norway", "operating", "oil", "Op", "", "", "",
                 "", "", ""])  # fmt: skip
    prod = book.create_sheet(PRODUCTION)
    prod.append(PROD_HEADER)
    prod.append(["U1", "oil", 36.5, "million bbl/y", 2024])
    path = tmp_path / "fields.xlsx"
    book.save(path)
    fields = read_fields(path)
    assert [f.unit_id for f in fields] == ["U1"]
    assert fields[0].liquids_bpd == 100000
    assert fields[0].parents == (("A", 60.0), ("B", None))


def test_a_lost_share_of_a_field_is_its_crude_sales() -> None:
    # The field-outage loss: 820,000 b/d x 28% x $70.9 x 365/12 days, $ million.
    assert round(820_000 * 0.28 * DAYS_A_MONTH * 70.9 / 1e6, 1) == pytest.approx(495.1, abs=0.1)
