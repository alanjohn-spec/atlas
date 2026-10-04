# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Reference data as validated YAML (types, units, commodities, metrics, sources).

Every file is parsed into Pydantic models at load; a typo fails loudly, not silently.
"""

from __future__ import annotations

from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

DIR = Path(__file__).parent / "reference"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LicenceSpec(_Strict):
    id: str
    name: str
    url: str | None = None
    tier: Literal["A", "B", "C"] | None = None
    commercial_use: bool | None = None
    display: bool | None = None
    derived_use: bool | None = None
    redistribution: bool | None = None
    attribution: str | None = None
    reviewed_on: date | None = None
    reviewer: str | None = None
    # Data the product owner may look at for their own analysis but no customer may see
    # (migration 0013): visible only to an operator's own browser session.
    personal_use: bool = False
    notes: str = ""


class SourceSpec(_Strict):
    id: str
    name: str
    publisher: str
    homepage_url: str | None = None
    licence: str | None = None
    is_demo: bool = False
    description: str = ""


class SourcesFile(_Strict):
    licences: list[LicenceSpec]
    sources: list[SourceSpec]

    @model_validator(mode="after")
    def _licences_exist(self) -> SourcesFile:
        known = {lic.id for lic in self.licences}
        missing = [s.id for s in self.sources if s.licence and s.licence not in known]
        if missing:
            raise ValueError(f"sources reference unknown licences: {missing}")
        return self


class EntityTypeSpec(_Strict):
    id: str
    name: str
    plural: str
    description: str = ""
    geometry_kind: Literal["point", "line", "polygon", "none"]
    allowed_attributes: dict[str, str] = Field(default_factory=dict)
    is_geography: bool = False
    map_layer: bool = False
    sort_order: int = 100


class UnitSpec(_Strict):
    id: str
    name: str
    dimension: str
    symbol: str


class ConversionSpec(_Strict):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    from_: str = Field(alias="from")
    to: str
    factor: float = Field(gt=0)
    commodity: str | None = None
    approximate: bool = False
    citation: str


class UnitsFile(_Strict):
    units: list[UnitSpec]
    conversions: list[ConversionSpec]

    @model_validator(mode="after")
    def _units_exist(self) -> UnitsFile:
        known = {u.id for u in self.units}
        bad = [c for c in self.conversions if c.from_ not in known or c.to not in known]
        if bad:
            raise ValueError(f"conversions reference unknown units: {bad}")
        return self


class CommoditySpec(_Strict):
    key: str
    name: str
    class_: str = Field(alias="class")
    unit: str
    parent: str | None = None
    aliases: list[str] = Field(default_factory=list)
    # A regional benchmark's home market (ISO 3166-1 alpha-2), e.g. the Indian basket. Global
    # benchmarks (Brent, WTI) leave it empty.
    market: str | None = None

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class MetricSpec(_Strict):
    id: str
    name: str
    description: str
    domain: str
    kind: Literal["physical_flow", "stock", "price", "index", "rate", "activity"]
    unit: str
    frequency: Literal["daily", "weekly", "monthly", "quarterly", "annual"]
    aggregation: Literal["sum", "mean", "last", "max", "min"]
    geography_level: str
    methodology: str
    good_direction: Literal["up", "down", "neutral"]
    importance: int = Field(ge=1, le=5)
    commodity: str | None = None


class MarketRegionSpec(_Strict):
    """A grouping an equity benchmark covers when no single country does (Euro area, World)."""

    key: str
    name: str


class Reference(_Strict):
    sources: SourcesFile
    entity_types: list[EntityTypeSpec]
    units: UnitsFile
    commodities: list[CommoditySpec]
    metrics: list[MetricSpec]
    market_regions: list[MarketRegionSpec] = Field(default_factory=list)

    @model_validator(mode="after")
    def _cross_references(self) -> Reference:
        units = {u.id for u in self.units.units}
        commodities = {c.key for c in self.commodities}
        problems = [
            f"commodity {c.key}: unit {c.unit}" for c in self.commodities if c.unit not in units
        ]
        problems += [
            f"commodity {c.key}: parent {c.parent}"
            for c in self.commodities
            if c.parent and c.parent not in commodities
        ]
        problems += [f"metric {m.id}: unit {m.unit}" for m in self.metrics if m.unit not in units]
        problems += [
            f"metric {m.id}: commodity {m.commodity}"
            for m in self.metrics
            if m.commodity and m.commodity not in commodities
        ]
        problems += [
            f"conversion {c.from_}->{c.to}: commodity {c.commodity}"
            for c in self.units.conversions
            if c.commodity and c.commodity not in commodities
        ]
        if problems:
            raise ValueError("reference data does not line up: " + "; ".join(problems))
        return self


def _read(name: str) -> object:
    return yaml.safe_load((DIR / name).read_text(encoding="utf-8"))


@cache
def load() -> Reference:
    return Reference(
        sources=SourcesFile.model_validate(_read("sources.yaml")),
        entity_types=TypeAdapter(list[EntityTypeSpec]).validate_python(_read("entity_types.yaml")),
        units=UnitsFile.model_validate(_read("units.yaml")),
        commodities=TypeAdapter(list[CommoditySpec]).validate_python(_read("commodities.yaml")),
        metrics=TypeAdapter(list[MetricSpec]).validate_python(_read("metrics.yaml")),
        market_regions=TypeAdapter(list[MarketRegionSpec]).validate_python(
            _read("market_regions.yaml")
        ),
    )
