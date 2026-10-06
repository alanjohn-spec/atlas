# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""India's export duty on petrol, diesel and jet fuel (ATF), from PPAC's page "Excise duty on
Export of Petrol, Diesel & ATF and Special Additional Excise Duty (SAED) on Domestic Crude Oil
Production" (causation-map plan, gate increment D14).

The government sets the duty by notification, usually every fortnight, in rupees a litre: a
special additional excise duty (SAED) plus, at times, an additional excise duty (AED). It
discourages exports, keeping fuel at home. Each row of the page's table is an effective date and
eight figures (petrol SAED, AED, total; diesel SAED, AED, total; ATF SAED; crude SAED, Rs/t);
"-" is zero. ATLAS stores each fuel's total on its effective date: the duty applies from that day
until the next row. A row without its eight figures is skipped and counted, never guessed (the
page's 01.12.2023 row has three). Licence ppac-reproduction-with-acknowledgement."""

from __future__ import annotations

import html
import re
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

URL = (
    "https://ppac.gov.in/prices/excise-duty-on-export-of-petrol-diesel-atf-and-special-"
    "additional-excise-duty-saed-on-domestic-crude-oil-production"
)
START = "Rs. /MT"  # the last header cell before the rows
END = "Note:"
DATE = re.compile(r"^(\d{1,2})[.-](\d{1,2})[.-](\d{4})$")
COLUMNS = ("petrol_saed", "petrol_aed", "petrol", "diesel_saed", "diesel_aed", "diesel", "atf")


def _number(cell: str) -> float:
    return 0.0 if cell == "-" else float(cell.replace(",", ""))


def rows(page: str) -> tuple[list[tuple[date, dict[str, float]]], int]:
    """(effective date, figures) for each complete row, and how many rows were skipped."""
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))
    start = text.find(START)
    if start < 0:
        raise ValueError("PPAC export-duty table not found (the page layout changed)")
    end = text.find(END, start)
    tokens = text[start + len(START) : end if end > 0 else None].split()
    out: list[tuple[date, dict[str, float]]] = []
    skipped = 0
    i = 0
    while i < len(tokens):
        m = DATE.match(tokens[i])
        if not m:
            i += 1
            continue
        j = i + 1
        while j < len(tokens) and not DATE.match(tokens[j]):
            j += 1
        figures = tokens[i + 1 : j]
        try:
            day = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            # Eight figures (crude's may be blank in recent rows, so seven is complete too).
            if len(figures) not in (7, 8):
                raise ValueError(figures)
            out.append((day, {c: _number(v) for c, v in zip(COLUMNS, figures, strict=False)}))
        except ValueError:
            skipped += 1
        i = j
    return out, skipped


class PpacExportDutyAdapter(HttpAdapter):
    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Petroleum Planning & Analysis Cell (PPAC)",
            licence_id=self.config.licence,
            attribution="Source: PPAC, Ministry of Petroleum and Natural Gas (from CBIC)",
            cadence="fortnightly",
            geography=["IN"],
            homepage_url=URL,
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="date", type="date"),
                FieldSpec(name="fuel", type="str"),
                FieldSpec(name="inr_per_litre", type="number"),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        response = await self.http.get(URL)
        yield RawPayload(
            content=response.content,
            content_type="text/html",
            source_url=URL,
            retrieved_at=datetime.now().astimezone(),
            label="export duty table",
        )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        found, _ = rows(payload.content.decode("utf-8", errors="replace"))
        for day, figures in found:
            for fuel in ("petrol", "diesel", "atf"):
                yield RawRecord(
                    data={"date": day.isoformat(), "fuel": fuel, "inr_per_litre": figures[fuel]},
                    locator=f"{day.isoformat()}:{fuel}",
                )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        key = str(record.data["fuel"])
        mapping = self.config.mapping(key)
        if mapping is None:
            return
        day = date.fromisoformat(str(record.data["date"]))
        yield CanonicalRow(
            source_series_key=key,
            period_start=day,
            period_end=day,
            value=float(str(record.data["inr_per_litre"])),
            original_unit=mapping.original_unit,
        )
