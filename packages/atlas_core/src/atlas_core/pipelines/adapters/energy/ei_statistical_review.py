# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Energy Institute Statistical Review of World Energy: yearly country tables from the
"all data" workbook (owner's private use only; see the ei-personal-use licence).

The EI's site refuses scripts, so the owner downloads the workbook by hand into .data/ei
(EI-Stats-Review-ALL-data-<year>.xlsx); this adapter reads the newest one there, never the
network. Each sheet is one table: a header row of years, then one row per country, region or
total. A config's `source_key` is "<sheet>|<row name>", e.g. "Oil refinery - capacity|India".
Only the first column for each year is a value (later columns repeat the last year for growth
and share); blanks, "n/a" and the "^" (less than 0.5) marks are gaps, not zeros."""

from __future__ import annotations

import io
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime
from pathlib import Path

import openpyxl
from pydantic import BaseModel, ConfigDict

from atlas_core.config import DATA_DIR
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

PAGE = "https://www.energyinst.org/statistical-review/resources-and-data-downloads"


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    folder: str = "ei"
    pattern: str = "EI-Stats-Review-ALL-data-*.xlsx"


class EiStatisticalReviewAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def _sheets(self) -> list[str]:
        return sorted({s.source_key.split("|")[0] for s in self.config.series})

    def workbook(self) -> Path:
        found = sorted((DATA_DIR / self.options.folder).glob(self.options.pattern))
        if not found:
            raise FileNotFoundError(
                f"no {self.options.pattern} in .data/{self.options.folder}: download it from "
                f"{PAGE} (the site refuses scripts)"
            )
        return found[-1]

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Energy Institute",
            licence_id=self.config.licence,
            attribution="Source: Energy Institute Statistical Review of World Energy (2026)",
            cadence=self.config.cadence,
            geography=sorted({s.source_key.split("|")[1] for s in self.config.series}),
            homepage_url=PAGE,
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="year", type="number"),
                FieldSpec(name="value", type="number", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        path = self.workbook()
        yield RawPayload(
            content=path.read_bytes(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            source_url=PAGE,
            retrieved_at=datetime.fromtimestamp(path.stat().st_mtime).astimezone(),
            label=path.name,
        )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        book = openpyxl.load_workbook(io.BytesIO(payload.content), read_only=True, data_only=True)
        for sheet in self._sheets():
            if sheet not in book.sheetnames:
                raise ValueError(f"the workbook has no sheet {sheet!r}")
            years: dict[int, int] | None = None
            for r, row in enumerate(book[sheet].iter_rows(values_only=True), start=1):
                if years is None:
                    # The header: the first row whose cells after the label are years.
                    found = [(i, c) for i, c in enumerate(row) if isinstance(c, int) and c > 1900]
                    if len(found) >= 3:
                        years = {}
                        for i, y in found:
                            years.setdefault(y, i)  # the first column for a year is its value
                    continue
                name = str(row[0]).strip() if row and row[0] is not None else ""
                if not name:
                    continue
                for year, i in years.items():
                    value = row[i] if i < len(row) else None
                    yield RawRecord(
                        data={
                            "series": f"{sheet}|{name}",
                            "year": year,
                            "value": value if isinstance(value, int | float) else None,
                        },
                        locator=f"{sheet}!R{r}C{i + 1}",
                    )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        mapping = self.config.mapping(record.data["series"])
        if mapping is None or record.data["value"] is None:
            return
        year = int(record.data["year"])
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=date(year, 1, 1),
            period_end=date(year, 12, 31),
            value=float(record.data["value"]),
            original_unit=mapping.original_unit,
        )
