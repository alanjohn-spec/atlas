# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Gate: the dataset registry is coherent (Foundry-style coverage gate, Part 5).

Every YAML config loads, lines up with reference data, names an importable adapter class
under atlas_core.pipelines.adapters, and points at a licence record that exists. Demo
datasets use only the demo source. Adapters are organised by domain, never by country."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from atlas_core.ontology.reference import load
from atlas_core.pipelines.framework.dataset_config import all_configs, problems_against_reference
from atlas_core.pipelines.framework.registry import ADAPTER_PACKAGE

CONFIGS = all_configs()
COUNTRY_CODES = {"us", "in", "usa", "ind", "india", "united_states"}


def test_there_are_datasets() -> None:
    assert len(CONFIGS) >= 6


@pytest.mark.parametrize("dataset_id", sorted(CONFIGS))
def test_config_matches_reference_data(dataset_id: str) -> None:
    assert problems_against_reference(CONFIGS[dataset_id], load()) == []


@pytest.mark.parametrize("dataset_id", sorted(CONFIGS))
def test_adapter_is_importable(dataset_id: str) -> None:
    module_path, _, class_name = CONFIGS[dataset_id].adapter.partition(":")
    assert module_path.startswith(ADAPTER_PACKAGE)
    assert hasattr(importlib.import_module(module_path), class_name)


@pytest.mark.parametrize("dataset_id", sorted(CONFIGS))
def test_demo_flag_matches_source(dataset_id: str) -> None:
    cfg = CONFIGS[dataset_id]
    sources = {s.id: s for s in load().sources.sources}
    assert cfg.is_demo == sources[cfg.source].is_demo, "demo data must come from a demo source"


def test_adapters_are_organised_by_domain_not_country() -> None:
    root = Path(importlib.import_module("atlas_core.pipelines.adapters").__path__[0])
    folders = {p.name.lower() for p in root.iterdir() if p.is_dir() and not p.name.startswith("_")}
    assert not folders & COUNTRY_CODES, (
        f"adapter folders named after countries: {folders & COUNTRY_CODES}"
    )
