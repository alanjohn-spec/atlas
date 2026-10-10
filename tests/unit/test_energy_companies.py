# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Refiners and producers (offline, phase D): every figure is in its filing's quote, refinery
ownership comes from EIA's parent names, and the sizing arithmetic."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from atlas_core.causal.energy_view import crude_gain, margin_loss, revenue_share
from atlas_core.causal.rules import load_rules
from atlas_core.ontology.eia_refineries import EiaRefineriesFile, EiaRefinery, read_eia_refineries
from atlas_core.ontology.energy_companies import (
    owned_refineries,
    printed,
    read_energy_companies,
)

REPO = Path(__file__).resolve().parents[2]
FILE = REPO / "data" / "companies" / "energy_companies.yaml"
EIA = REPO / "data" / "facilities" / "eia_us_refineries.yaml"


def test_the_file_loads_and_every_figure_is_quoted() -> None:
    data = read_energy_companies(FILE, load_rules())
    keys = {c.key for c in data.companies}
    assert {"marathon_petroleum", "valero_energy", "phillips_66", "exxonmobil"} <= keys
    refiners = [c for c in data.companies if c.refining is not None]
    producers = [c for c in data.companies if c.production is not None]
    assert len(refiners) == 8
    assert len(producers) == 6


def test_a_figure_missing_from_its_quote_is_refused(tmp_path: Path) -> None:
    raw = yaml.safe_load(FILE.read_text(encoding="utf-8"))
    raw["companies"][0]["refining"]["years"][0]["margin"] = 16.78  # a transposed 16.87
    bad = tmp_path / "energy.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match=r"16\.78 is not in sec-10k-2025-mpc"):
        read_energy_companies(bad, load_rules())


def test_unknown_evidence_is_refused(tmp_path: Path) -> None:
    raw = yaml.safe_load(FILE.read_text(encoding="utf-8"))
    raw["companies"][0]["refining"]["evidence"] = "sec-10k-1999-nobody"
    bad = tmp_path / "energy.yaml"
    bad.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown evidence"):
        read_energy_companies(bad, load_rules())


def test_numbers_match_as_printed_not_as_digits_inside_others() -> None:
    assert printed(2989) >= {"2,989"}
    assert "832.9" in printed(832.9)
    from atlas_core.ontology.energy_companies import _in_quotes

    assert _in_quotes(2989, ["Net refinery throughput (mbpd ) 2,989 2,922"])
    assert not _in_quotes(989, ["Net refinery throughput (mbpd ) 2,989 2,922"])
    assert not _in_quotes(16.8, ["margin $ 16.87"])


def test_a_margin_filed_in_dollars_is_divided_by_the_barrels_run() -> None:
    data = read_energy_companies(FILE, load_rules())
    valero = next(c for c in data.companies if c.key == "valero_energy")
    assert valero.refining is not None
    # $13,403m over 2,988 thousand b/d for 365 days.
    assert valero.refining.margin_range() == (10.63, 12.29)


def test_ownership_comes_from_eias_parent_names_and_splits_by_capacity() -> None:
    data = read_energy_companies(FILE, load_rules())
    owned = owned_refineries(data, read_eia_refineries(EIA))
    assert len(owned["marathon_petroleum"]) == 13
    # WRB Refining LP's two refineries are Phillips 66's (it bought the other half in 2025).
    assert len(owned["phillips_66"]) == 8
    # A map plant with sites under two parents is split by their EIA capacity.
    two = EiaRefineriesFile(
        report="refcap26.xlsx",
        refineries=[
            EiaRefinery(key="eia-x-a", company="A", corporation="MARATHON PETROLEUM CORP",
                        state="TX", site="X", capacity_bpcd=300, place="X", lat=29.0, lon=-95.0,
                        match="osm-w1"),
            EiaRefinery(key="eia-x-b", company="B", corporation="NOBODY LISTED", state="TX",
                        site="X", capacity_bpcd=100, place="X", lat=29.0, lon=-95.0,
                        match="osm-w1"),
        ],
    )  # fmt: skip
    assert owned_refineries(data, two) == {
        "marathon_petroleum": {("openstreetmap", "osm-w1"): 75.0}
    }


def test_sizing_arithmetic() -> None:
    # 100,000 b/d not run for 365/12 days at $10-$20 a barrel.
    assert margin_loss(100_000, (20.0, 10.0)) == [30.4, 60.8]
    # 1 million b/d at $80 Brent, up 10-20%.
    assert crude_gain(1_000_000, 80.0, (10.0, 20.0)) == [243.3, 486.7]
    assert revenue_share([10.0, 20.0], 1200.0) == [0.1, 0.2]
    assert revenue_share(None, 1200.0) is None
    assert revenue_share([1.0, 2.0], None) is None
