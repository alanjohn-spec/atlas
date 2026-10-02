# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""FRED single-series CSV (fredgraph.csv). Used only for series whose underlying publisher
is public (e.g. DTWEXBGS, the Federal Reserve's H.10 broad dollar index). FRED marks some
series as third-party copyrighted; those must be flagged `copyright_restricted` in the
dataset config, and the runner filters them out (Part 5).
"""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime

from atlas_core.pipelines.adapters._base import HttpAdapter
from atlas_core.pipelines.framework.contracts import (
    CanonicalRow,
    FieldSpec,
    RawPayload,
    RawRecord,
    RawSchema,
    SourceDescription,
    Window,
)

URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"


class FredSeriesAdapter(HttpAdapter):
    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Federal Reserve Bank of St. Louis (FRED)",
            licence_id=self.config.licence,
            attribution="Source: Board of Governors of the Federal Reserve System via FRED",
            cadence=self.config.cadence,
            geography=["US"],
            homepage_url="https://fred.stlouisfed.org/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="date", type="date"),
                FieldSpec(name="value", type="str"),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        for mapping in self.config.series:
            params = {"id": mapping.source_key}
            if window.start:
                params["cosd"] = window.start.isoformat()
            params["coed"] = window.end.isoformat()
            response = await self.http.get(URL, params=params)
            yield RawPayload(
                content=response.content,
                content_type="text/csv",
                source_url=str(response.url),
                retrieved_at=datetime.now().astimezone(),
                label=mapping.source_key,
            )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        reader = csv.reader(io.StringIO(payload.content.decode("utf-8-sig")))
        header = next(reader)
        if len(header) != 2:
            raise ValueError(f"expected two columns, got {header}")
        for i, (day, value) in enumerate(reader, start=2):
            yield RawRecord(
                data={"series": header[1], "date": day, "value": value}, locator=f"line {i}"
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        day = date.fromisoformat(record.data["date"])
        raw = record.data["value"].strip()
        if raw in {"", "."}:
            return  # FRED writes "." for a day with no value (e.g. a holiday)
        mapping = self.config.mapping(record.data["series"])
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=day,
            period_end=day,
            value=float(raw),
            original_unit=mapping.original_unit if mapping else "index",
        )
