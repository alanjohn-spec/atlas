# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""World Bank Commodity Price Data ("Pink Sheet"), monthly, from the official XLSX.

The file's URL changes with each monthly release, so the adapter finds the current link on
the official commodity-markets page (the same link a person would click) and downloads the
file. Columns are read by their header ("Copper"), never by position. "…" means no value.
Prices are monthly averages, which is recorded on each series (price_type: average).
"""

from __future__ import annotations

import calendar
import io
import re
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime
from typing import Any

import openpyxl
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

MONTH = re.compile(r"^(\d{4})M(\d{2})$")


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    landing_page: str = "https://www.worldbank.org/en/research/commodity-markets"
    link_pattern: str = r"https://thedocs\.worldbank\.org/[^\"']*CMO-Historical-Data-Monthly\.xlsx"
    sheet: str = "Monthly Prices"
    header_row: int = 5  # 1-based row holding the commodity names


class PinkSheetAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="World Bank",
            licence_id=self.config.licence,
            attribution="Source: World Bank Commodity Price Data (The Pink Sheet)",
            cadence="monthly",
            geography=["WORLD"],
            homepage_url=self.options.landing_page,
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="month", type="period"),
                *(
                    FieldSpec(name=s.source_key, type="number", required=False)
                    for s in self.config.series
                ),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        page = await self.http.get(self.options.landing_page)
        links = sorted(set(re.findall(self.options.link_pattern, page.text)))
        if len(links) != 1:
            raise ValueError(
                f"expected one monthly Pink Sheet link on the page, found {len(links)}"
            )
        response = await self.http.get(links[0])
        yield RawPayload(
            content=response.content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            source_url=links[0],
            retrieved_at=datetime.now().astimezone(),
            label="CMO-Historical-Data-Monthly.xlsx",
        )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        book = openpyxl.load_workbook(io.BytesIO(payload.content), read_only=True, data_only=True)
        sheet = book[self.options.sheet]
        header: list[Any] = []
        wanted = {s.source_key for s in self.config.series}
        for number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
            if number == self.options.header_row:
                # Some headers carry doubled or trailing spaces ("Rice, Thai 5%  ").
                header = [re.sub(r"\s+", " ", h).strip() if isinstance(h, str) else h for h in row]
                missing = wanted - {h for h in header if h}
                if missing:
                    raise ValueError(f"columns not found in the Pink Sheet: {sorted(missing)}")
                continue
            if not header or not isinstance(row[0], str) or not MONTH.match(row[0]):
                continue
            data = {"month": row[0]}
            data.update({h: row[i] for i, h in enumerate(header) if h in wanted})
            yield RawRecord(data=data, locator=f"{self.options.sheet}!A{number}")
        book.close()

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        match = MONTH.match(record.data["month"])
        assert match is not None  # noqa: S101 - parse() only yields matching rows
        year, month = int(match.group(1)), int(match.group(2))
        start = date(year, month, 1)
        end = date(year, month, calendar.monthrange(year, month)[1])
        for mapping in self.config.series:
            raw = record.data.get(mapping.source_key)
            if not isinstance(raw, int | float):
                continue  # "…": nothing published for that month, so no observation
            yield CanonicalRow(
                source_series_key=mapping.source_key,
                period_start=start,
                period_end=end,
                value=float(raw),
                original_unit=mapping.original_unit,
            )
