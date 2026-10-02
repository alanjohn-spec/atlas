# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The adapter contract (Part 5): describe, schema, extract, to_canonical.

Everything that crosses from an adapter into the framework is a Pydantic model, so a
source that returns something odd fails validation here, not three stages later.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RunMode(StrEnum):
    INCREMENTAL = "incremental"
    BACKFILL = "backfill"
    REPROCESS = "reprocess"


class Window(_Frozen):
    """The period a run asks the source for. `start=None` means "from the beginning"."""

    start: date | None
    end: date
    mode: RunMode = RunMode.INCREMENTAL

    @model_validator(mode="after")
    def _ordered(self) -> Window:
        if self.start is not None and self.start > self.end:
            raise ValueError("window start must not be after its end")
        return self


class SourceDescription(_Frozen):
    source_id: str
    dataset_name: str
    publisher: str
    licence_id: str
    attribution: str
    cadence: Literal["daily", "weekly", "monthly", "quarterly", "annual"]
    geography: list[str]
    homepage_url: str | None = None


class FieldSpec(_Frozen):
    name: str
    type: Literal["str", "number", "date", "period"]
    required: bool = True


class RawSchema(_Frozen):
    """What a raw record must look like; used for validation and drift detection."""

    fields: list[FieldSpec]

    @property
    def names(self) -> set[str]:
        return {f.name for f in self.fields}


class RawPayload(_Frozen):
    """One fetched artifact, exactly as the source returned it."""

    content: bytes
    content_type: str
    source_url: str
    retrieved_at: datetime
    label: str = Field(description="Human-readable name, e.g. the series or file fetched")


class RawRecord(_Frozen):
    """One record parsed from an artifact. `locator` points back into the artifact
    (row number, JSON path) so lineage can reach the exact line."""

    data: dict[str, Any]
    locator: str


class CanonicalRow(_Frozen):
    source_series_key: str
    period_start: date
    period_end: date
    value: float | None
    original_unit: str
    attributes: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _period(self) -> CanonicalRow:
        if self.period_end < self.period_start:
            raise ValueError("period_end is before period_start")
        return self


class Adapter(Protocol):
    """Implemented once per source kind; configured per dataset by YAML."""

    def describe(self) -> SourceDescription: ...

    def schema(self) -> RawSchema: ...

    def extract(self, window: Window) -> AsyncIterator[RawPayload]: ...

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]: ...

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]: ...
