# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The data envelope (Part 8): every data response carries as_of, sources with licence
attribution, and is_demo. Built once here so no endpoint can forget a field."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class SourceRef(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    publisher: str
    attribution: str
    licence_url: str | None
    tier: str | None
    is_demo: bool


class DataMeta(BaseModel):
    model_config = ConfigDict(frozen=True)

    as_of: datetime | None
    sources: list[SourceRef]
    is_demo: bool

    @classmethod
    def of(cls, sources: Iterable[SourceRef], as_of: datetime | None) -> DataMeta:
        unique = list({s.id: s for s in sources}.values())
        return cls(as_of=as_of, sources=unique, is_demo=any(s.is_demo for s in unique))


class Envelope(BaseModel, Generic[T]):
    model_config = ConfigDict(frozen=True)

    data: T
    meta: DataMeta


SOURCE_COLUMNS = """
    s.id AS source_id, s.name AS source_name, s.publisher AS source_publisher,
    coalesce(l.attribution, s.name) AS source_attribution, l.url AS source_licence_url,
    l.tier AS source_tier, s.is_demo AS source_is_demo
"""
SOURCE_JOIN = """
    JOIN sources_visible s ON s.id = e.source_id
    LEFT JOIN licence_records l ON l.id = s.licence_id
"""


def source_ref(row: Mapping[str, Any]) -> SourceRef:
    r"""Build a SourceRef from a row selected with SOURCE_COLUMNS (pass \`row._mapping\`)."""
    return SourceRef(
        id=row["source_id"],
        name=row["source_name"],
        publisher=row["source_publisher"],
        attribution=row["source_attribution"],
        licence_url=row["source_licence_url"],
        tier=row["source_tier"],
        is_demo=row["source_is_demo"],
    )
