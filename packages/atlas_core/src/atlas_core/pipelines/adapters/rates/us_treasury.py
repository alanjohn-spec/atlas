# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""US Treasury daily par yield curve (Tier A, US government work, public domain).

One CSV per calendar year from home.treasury.gov. Columns are maturities ("10 Yr"); new
maturities have been added over the years ("4 Mo" in 2022, "1.5 Month" in 2025), so
columns are read by name, never by position.
"""

from __future__ import annotations

import csv
import io
from collections.abc import AsyncIterator, Iterator
from datetime import datetime

from pydantic import BaseModel, ConfigDict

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

URL = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "daily-treasury-rates.csv/{year}/all"
)


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    first_year: int = 1990


class TreasuryYieldCurveAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="U.S. Department of the Treasury",
            licence_id=self.config.licence,
            attribution="Source: U.S. Department of the Treasury",
            cadence="daily",
            geography=["US"],
            homepage_url="https://home.treasury.gov/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="Date", type="date"),
                *(
                    FieldSpec(name=s.source_key, type="number", required=False)
                    for s in self.config.series
                ),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        first = window.start.year if window.start else self.options.first_year
        for year in range(max(first, self.options.first_year), window.end.year + 1):
            url = URL.format(year=year)
            response = await self.http.get(
                url,
                params={
                    "type": "daily_treasury_yield_curve",
                    "field_tdr_date_value": str(year),
                    "_format": "csv",
                },
            )
            yield RawPayload(
                content=response.content,
                content_type="text/csv",
                source_url=str(response.url),
                retrieved_at=datetime.now().astimezone(),
                label=f"par yield curve {year}",
            )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        reader = csv.DictReader(io.StringIO(payload.content.decode("utf-8-sig")))
        for i, row in enumerate(reader, start=2):  # line 1 is the header
            yield RawRecord(
                data={k: v for k, v in row.items() if k is not None}, locator=f"line {i}"
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        day = datetime.strptime(record.data["Date"], "%m/%d/%Y").date()
        for mapping in self.config.series:
            raw = (record.data.get(mapping.source_key) or "").strip()
            if not raw:
                continue  # maturity not quoted that day (or not issued that year)
            yield CanonicalRow(
                source_series_key=mapping.source_key,
                period_start=day,
                period_end=day,
                value=float(raw),
                original_unit=mapping.original_unit,
            )
