# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Fuel export bans as events (offline, completion plan E14): each ban's start is in its own
evidence, an end is recorded only with its source, and cited export totals match their quote."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from atlas_core.causal.rules import load_rules
from atlas_core.ontology.export_bans import read_bans

FILE = Path(__file__).resolve().parents[2] / "data" / "events" / "export_bans.yaml"


def _with(tmp_path: Path, change: object) -> Path:
    raw = yaml.safe_load(FILE.read_text(encoding="utf-8"))
    change(raw)  # type: ignore[operator]
    path = tmp_path / "bans.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return path


def test_the_file_loads_with_russia_and_china() -> None:
    data = read_bans(FILE, load_rules())
    assert {b.country for b in data.bans} == {"RU", "CN"}
    assert [x.products_mt for x in data.exports] == [111]
    china = next(b for b in data.bans if b.country == "CN")
    assert china.ends_on is None  # no source states the end: left open


def test_a_start_year_no_quote_states_is_refused(tmp_path: Path) -> None:
    def move(raw: dict) -> None:  # type: ignore[type-arg]
        raw["bans"][0]["starts_on"] = "2021-09-21"
        raw["bans"][0]["ends_on"] = "2021-11-21"

    with pytest.raises(ValueError, match="start year is in none of its quotes"):
        read_bans(_with(tmp_path, move), load_rules())


def test_an_end_without_its_source_is_refused(tmp_path: Path) -> None:
    def open_end(raw: dict) -> None:  # type: ignore[type-arg]
        raw["bans"][2]["ends_on"] = "2026-04-30"  # China: no source states an end

    with pytest.raises(ValueError, match="ends_note"):
        read_bans(_with(tmp_path, open_end), load_rules())


def test_a_cited_export_total_must_match_its_quote(tmp_path: Path) -> None:
    def inflate(raw: dict) -> None:  # type: ignore[type-arg]
        raw["exports"][0]["products_mt"] = 150

    with pytest.raises(ValueError, match="is not in its quote"):
        read_bans(_with(tmp_path, inflate), load_rules())
