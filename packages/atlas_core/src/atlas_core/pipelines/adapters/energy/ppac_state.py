# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""PPAC (Government of India) state-wise annual industry sales of petroleum products: all
products, petrol (MS) and diesel (HSD), thousand tonnes in each financial year (April-March).

PPAC's "State-wise consumption" page links one workbook that it replaces each year; the adapter
reads the current link from the page (the link a person would click), then downloads it. A
config's `source_key` is "<table>|<STATE AS PPAC WRITES IT>", where table is all, ms or hsd, e.g.
"hsd|KERALA". Region subtotals and the all-India total are not states and are never mapped.
Sales are where fuel is sold, not where it is burned."""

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

PAGE = "https://ppac.gov.in/consumption/state-wise"
LINK = re.compile(r"https://ppac\.gov\.in/uploads/page-images/[^\"'\s]*Statewise[^\"'\s]*\.xlsx")
SHEETS = {"PT_Cons_Statewise": "all", "PT_Cons_Statewise MS": "ms", "PT_Cons_Statewise HSD": "hsd"}
FY = re.compile(r"^(\d{4})-(\d{2})$")


class PpacStateSalesAdapter(HttpAdapter):
    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Petroleum Planning & Analysis Cell, Ministry of Petroleum and Natural Gas",
            licence_id=self.config.licence,
            attribution="Source: PPAC (state-wise industry sales)",
            cadence=self.config.cadence,
            geography=sorted({s.source_key.split("|")[1] for s in self.config.series}),
            homepage_url=PAGE,
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="fy_start", type="number"),
                FieldSpec(name="value", type="number", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        page = await self.http.get(PAGE)
        found = LINK.search(page.content.decode("utf-8", "ignore"))
        if found is None:
            raise ValueError("PPAC's state-wise page links no Statewise workbook")
        response = await self.http.get(found.group(0))
        yield RawPayload(
            content=response.content,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            source_url=found.group(0),
            retrieved_at=datetime.now().astimezone(),
            label=found.group(0).rsplit("/", 1)[-1],
        )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        book = openpyxl.load_workbook(io.BytesIO(payload.content), read_only=True, data_only=True)
        for sheet, table in SHEETS.items():
            if sheet not in book.sheetnames:
                raise ValueError(f"the workbook has no sheet {sheet!r}")
            years: dict[int, int] | None = None
            for r, row in enumerate(book[sheet].iter_rows(values_only=True), start=1):
                first = str(row[0]).strip() if row and row[0] is not None else ""
                if first == "STATE/UT":
                    years = {
                        int(m.group(1)): i
                        for i, c in enumerate(row)
                        if c is not None and (m := FY.match(str(c).strip()))
                    }
                    continue
                if years is None or not first:
                    continue
                for fy, i in years.items():
                    value = row[i] if i < len(row) else None
                    yield RawRecord(
                        data={
                            "series": f"{table}|{first}",
                            "fy_start": fy,
                            "value": value if isinstance(value, int | float) else None,
                        },
                        locator=f"{sheet}!R{r}C{i + 1}",
                    )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        mapping = self.config.mapping(record.data["series"])
        if mapping is None or record.data["value"] is None:
            return
        fy = int(record.data["fy_start"])
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=date(fy, 4, 1),
            period_end=date(fy + 1, 3, 31),
            value=float(record.data["value"]),
            original_unit=mapping.original_unit,
        )
