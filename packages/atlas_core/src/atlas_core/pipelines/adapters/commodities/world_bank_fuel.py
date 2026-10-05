# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""World Bank Global Fuel Prices Database: monthly retail fuel prices by country (ODbL).

The workbook's current link is read from the World Bank data catalogue's resource list for the
dataset (the link a person would click), then downloaded once. Prices come from the USD sheets,
already converted to one unit per fuel; for each country the row the World Bank marks "Default
MAP" is the national series. A dataset config's `source_key` is "<sheet>|<ISO3>", e.g.
"Diesel USD|IND" (New Delhi diesel in US dollars a litre). Blank cells are months without a
published price. Data runs December 2015 to the database's last update (April 2025 so far)."""

from __future__ import annotations

import io
import re
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime

import openpyxl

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

RESOURCES = "https://ddh-openapi.worldbank.org/resources?dataset_unique_id=0066829"
LINK = re.compile(
    r"https://datacatalogfiles\.worldbank\.org/[^\"'\\ ]+Global_Fuel_Prices_Database\.xlsx"
)


class WorldBankFuelPricesAdapter(HttpAdapter):
    def _sheets(self) -> list[str]:
        return sorted({s.source_key.split("|")[0] for s in self.config.series})

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="World Bank",
            licence_id=self.config.licence,
            attribution="Source: World Bank Global Fuel Prices Database (ODbL)",
            cadence=self.config.cadence,
            geography=sorted({s.source_key.split("|")[1] for s in self.config.series}),
            homepage_url="https://datacatalog.worldbank.org/search/dataset/0066829",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="month", type="date"),
                FieldSpec(name="value", type="number", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        listing = await self.http.get(RESOURCES)
        found = LINK.search(listing.content.decode("utf-8", "ignore"))
        if found is None:
            raise ValueError("the World Bank catalogue lists no Global Fuel Prices workbook")
        response = await self.http.get(found.group(0))
        yield RawPayload(
            content=response.content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            source_url=found.group(0),
            retrieved_at=datetime.now().astimezone(),
            label="Global_Fuel_Prices_Database.xlsx",
        )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        book = openpyxl.load_workbook(io.BytesIO(payload.content), read_only=True, data_only=True)
        for sheet in self._sheets():
            if sheet not in book.sheetnames:
                raise ValueError(f"the workbook has no sheet {sheet!r}")
            rows = book[sheet].iter_rows(values_only=True)
            header = next(rows)
            # Some month headers are dated mid-month (2020-12-03); a month is its first day.
            months = {
                i: date(c.year, c.month, 1) for i, c in enumerate(header) if isinstance(c, datetime)
            }
            seen: set[str] = set()
            for r, row in enumerate(rows, start=2):
                iso3, default = row[2], row[5]
                if not iso3 or default != 1 or iso3 in seen:
                    continue  # the national series only; the first if a country has two
                seen.add(str(iso3))
                for i, month in months.items():
                    value = row[i] if i < len(row) else None
                    yield RawRecord(
                        data={
                            "series": f"{sheet}|{iso3}",
                            "month": month.isoformat(),
                            "value": value if isinstance(value, (int, float)) else None,
                        },
                        locator=f"{sheet}!R{r}C{i + 1}",
                    )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        mapping = self.config.mapping(record.data["series"])
        if mapping is None or record.data["value"] is None:
            return
        start = date.fromisoformat(record.data["month"])
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=start,
            period_end=date.fromordinal(end.toordinal() - 1),
            value=float(record.data["value"]),
            original_unit=mapping.original_unit,
        )
