# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""One YAML file per dataset (Part 5), validated at load. Entity mappings, unit handling,
series mappings, schedule, freshness target and quality thresholds all live here."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from atlas_core.ontology.reference import Reference
from atlas_core.pipelines.framework import cron

CONFIG_DIR = Path(__file__).resolve().parent.parent / "configs"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Freshness(_Strict):
    expected_every_days: int = Field(gt=0)
    late_after_days: int = Field(gt=0)
    stale_after_days: int = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> Freshness:
        if not self.expected_every_days <= self.late_after_days < self.stale_after_days:
            raise ValueError("need expected_every_days <= late_after_days < stale_after_days")
        return self


class EntitySelector(_Strict):
    """How a series finds its entity: by external ID (preferred) or by a natural key."""

    scheme: str | None = None
    value: str | None = None
    source: str | None = None
    natural_key: str | None = None

    @model_validator(mode="after")
    def _one_way(self) -> EntitySelector:
        by_external = self.scheme is not None and self.value is not None
        by_key = self.source is not None and self.natural_key is not None
        if by_external == by_key:
            raise ValueError("give either scheme+value or source+natural_key")
        return self


class PriceSpec(_Strict):
    """Which price a price series is (Part 4, rule 5)."""

    price_type: Literal["spot", "futures_settlement", "assessed", "index", "auction", "average"]
    venue_or_benchmark: str
    currency: str
    contract_month: str | None = None
    adjustment: Literal["nominal", "real"] = "nominal"


class SeriesMapping(_Strict):
    source_key: str
    metric: str
    entity: EntitySelector
    name: str
    original_unit: str
    price: PriceSpec | None = None
    copyright_restricted: bool = False


class Quality(_Strict):
    min_value: float | None = None
    max_value: float | None = None
    max_null_rate: float = Field(default=0.0, ge=0, le=1)
    spike_sigma: float = Field(default=8.0, gt=0)
    row_count_drop_pct: float = Field(default=50.0, gt=0, le=100)
    revision_tolerance: float = Field(default=1e-9, ge=0)
    max_quarantine_rate: float = Field(default=0.05, ge=0, le=1)


class DatasetConfig(_Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{2,63}$")
    name: str
    adapter: str = Field(description="module.path:ClassName")
    source: str
    licence: str
    country: str | None
    cadence: Literal["daily", "weekly", "monthly", "quarterly", "annual"]
    frequency: Literal["daily", "weekly", "monthly", "quarterly", "annual"]
    schedule: str
    freshness: Freshness
    is_demo: bool = False
    options: dict[str, Any] = Field(default_factory=dict)
    series: list[SeriesMapping] = Field(min_length=1)
    quality: Quality = Field(default_factory=Quality)

    @field_validator("schedule")
    @classmethod
    def _cron(cls, value: str) -> str:
        try:
            cron.parse(value)
        except ValueError as exc:
            raise ValueError(f"schedule must be a valid 5-field cron expression: {exc}") from exc
        return value

    @field_validator("adapter")
    @classmethod
    def _adapter_path(cls, value: str) -> str:
        module, _, name = value.partition(":")
        if not module or not name:
            raise ValueError("adapter must look like package.module:ClassName")
        return value

    @model_validator(mode="after")
    def _unique_series(self) -> DatasetConfig:
        keys = [s.source_key for s in self.series]
        if len(keys) != len(set(keys)):
            raise ValueError("series source_key values must be unique")
        return self

    def mapping(self, source_key: str) -> SeriesMapping | None:
        return next((s for s in self.series if s.source_key == source_key), None)


def problems_against_reference(config: DatasetConfig, ref: Reference) -> list[str]:
    """Cross-checks that need the reference data: metrics and units exist, price series say
    which price they are, the licence and source are known."""
    metrics = {m.id: m for m in ref.metrics}
    units = {u.id for u in ref.units.units}
    sources = {s.id: s for s in ref.sources.sources}
    licences = {lic.id for lic in ref.sources.licences}
    found: list[str] = []
    if config.source not in sources:
        found.append(f"unknown source {config.source}")
    if config.licence not in licences:
        found.append(f"unknown licence {config.licence}")
    for s in config.series:
        metric = metrics.get(s.metric)
        if metric is None:
            found.append(f"{s.source_key}: unknown metric {s.metric}")
            continue
        if s.original_unit not in units:
            found.append(f"{s.source_key}: unknown unit {s.original_unit}")
        if metric.kind == "price" and s.price is None:
            found.append(f"{s.source_key}: price series must say which price it is")
        if metric.kind != "price" and s.price is not None:
            found.append(f"{s.source_key}: price spec on a non-price metric")
        if metric.frequency != config.frequency:
            found.append(
                f"{s.source_key}: metric is {metric.frequency}, dataset is {config.frequency}"
            )
    return found


def load_config(path: Path) -> DatasetConfig:
    return DatasetConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def all_configs(directory: Path = CONFIG_DIR) -> dict[str, DatasetConfig]:
    configs = [load_config(p) for p in sorted(directory.glob("*.yaml"))]
    by_id = {c.id: c for c in configs}
    if len(by_id) != len(configs):
        raise ValueError("two dataset configs share an id")
    return by_id
