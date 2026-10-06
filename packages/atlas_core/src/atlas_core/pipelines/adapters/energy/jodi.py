# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""JODI Oil World Database, primary products (crude, NGL) or secondary products (refined
products: `options.table: secondary`), monthly, one CSV per year for every country.

Rows are keyed by country (REF_AREA), product, flow and unit; a dataset config's
`source_key` is "PRODUCT.FLOW.UNIT" (e.g. CRUDEOIL.TOTIMPSB.KTONS) and `options.country`
picks the reporting country. "-" (not applicable) and "x" (confidential) are not
observations. The assessment code (1 comparable, 2 use with caution, 3 not assessed) is
kept on each row's attributes.
"""

from __future__ import annotations

import calendar
import csv
import io
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime
from typing import Literal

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

BASE = "https://www.jodidata.org/_resources/files/downloads/oil-data/annual-csv/{table}/"
NOT_OBSERVED = {"", "-", "x"}


class Options(BaseModel):
    """One reporting country (`country`; source keys "PRODUCT.FLOW.UNIT") or several
    (`countries`; source keys "CC.PRODUCT.FLOW.UNIT"), so one download of each year's file
    serves every country."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    country: str | None = None
    countries: list[str] = []
    first_year: int = 2002
    table: Literal["primary", "secondary"] = "primary"
    # The current year's file has its own name on the JODI site ("{table}year2026.csv").
    current_year_file: str = "{table}year{year}.csv"
    past_year_file: str = "{year}.csv"


class JodiPrimaryAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        options = Options.model_validate(self.config.options)
        if bool(options.country) == bool(options.countries):
            raise ValueError("JODI options need exactly one of country or countries")
        return options

    def _key(self, row: dict[str, str]) -> str:
        key = f"{row['ENERGY_PRODUCT']}.{row['FLOW_BREAKDOWN']}.{row['UNIT_MEASURE']}"
        return f"{row['REF_AREA']}.{key}" if self.options.countries else key

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Joint Organisations Data Initiative (JODI)",
            licence_id=self.config.licence,
            attribution="Source: JODI Oil World Database",
            cadence="monthly",
            geography=[self.options.country] if self.options.country else self.options.countries,
            homepage_url="https://www.jodidata.org/oil/database/data-downloads.aspx",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name=name, type="str")
                for name in (
                    "REF_AREA",
                    "TIME_PERIOD",
                    "ENERGY_PRODUCT",
                    "FLOW_BREAKDOWN",
                    "UNIT_MEASURE",
                    "OBS_VALUE",
                    "ASSESSMENT_CODE",
                )
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        first = window.start.year if window.start else self.options.first_year
        current = window.end.year
        for year in range(max(first, self.options.first_year), current + 1):
            name = (
                self.options.current_year_file if year == current else self.options.past_year_file
            )
            table = self.options.table
            url = BASE.format(table=table) + name.format(table=table, year=year)
            response = await self.http.get(url)
            yield RawPayload(
                content=response.content,
                content_type="text/csv",
                source_url=url,
                retrieved_at=datetime.now().astimezone(),
                label=f"JODI {self.options.table} {year}",
            )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        wanted = {s.source_key for s in self.config.series}
        areas = {self.options.country} if self.options.country else set(self.options.countries)
        reader = csv.DictReader(io.StringIO(payload.content.decode("utf-8-sig")))
        for line, row in enumerate(reader, start=2):
            if row["REF_AREA"] not in areas:
                continue
            key = self._key(row)
            if key in wanted:
                yield RawRecord(data={**row, "series": key}, locator=f"line {line}")

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        raw = (record.data["OBS_VALUE"] or "").strip()
        if raw in NOT_OBSERVED:
            return
        year, month = (int(p) for p in record.data["TIME_PERIOD"].split("-"))
        mapping = self.config.mapping(record.data["series"])
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=date(year, month, 1),
            period_end=date(year, month, calendar.monthrange(year, month)[1]),
            value=float(raw),
            original_unit=mapping.original_unit if mapping else "kt",
            attributes={"assessment_code": record.data["ASSESSMENT_CODE"]},
        )
