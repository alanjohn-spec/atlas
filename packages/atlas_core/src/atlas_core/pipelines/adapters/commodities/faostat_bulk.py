# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""FAOSTAT bulk downloads (FAO, CC BY 4.0): one domain's normalised CSV inside a zip, read for
one item and element, a value per country and year.

FAOSTAT's query API needs a token; its bulk files do not, so this adapter fetches the domain's
zip (options.url) and keeps the rows for options.item (e.g. 3102, nitrogen N total) and
options.element (e.g. 5157, agricultural use). A config's `source_key` is the country's M49 code
as FAOSTAT writes it, without its leading quote ("356" for India). Aggregates (regions, the
world) have their own codes and are simply not configured."""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime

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


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    url: str
    item: str
    element: str
    first_year: int = 2010


class FaostatBulkAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Food and Agriculture Organization of the United Nations (FAOSTAT)",
            licence_id=self.config.licence,
            attribution="Source: FAO, FAOSTAT (CC BY 4.0)",
            cadence=self.config.cadence,
            geography=sorted({s.source_key for s in self.config.series}),
            homepage_url="https://www.fao.org/faostat/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="m49", type="str"),
                FieldSpec(name="year", type="number"),
                FieldSpec(name="value", type="number", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        self.http.timeout = max(self.http.timeout, 300.0)  # the zip is a few megabytes
        response = await self.http.get(self.options.url)
        yield RawPayload(
            content=response.content,
            content_type="application/zip",
            source_url=self.options.url,
            retrieved_at=datetime.now().astimezone(),
            label=self.options.url.rsplit("/", 1)[-1],
        )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        with zipfile.ZipFile(io.BytesIO(payload.content)) as z:
            name = next((n for n in z.namelist() if n.endswith("(Normalized).csv")), None)
            if name is None:
                raise ValueError(f"no normalised CSV in {payload.label}: {z.namelist()[:5]}")
            text = z.read(name).decode("latin-1")
        reader = csv.DictReader(io.StringIO(text))
        needed = {"Area Code (M49)", "Item Code", "Element Code", "Year", "Value"}
        if not needed <= set(reader.fieldnames or []):
            raise ValueError(f"FAOSTAT columns changed: {reader.fieldnames}")
        for i, r in enumerate(reader):
            if r["Item Code"] != self.options.item or r["Element Code"] != self.options.element:
                continue
            year = int(r["Year"])
            if year < self.options.first_year:
                continue
            try:
                value: float | None = float(r["Value"])
            except ValueError:
                value = None
            yield RawRecord(
                data={"m49": r["Area Code (M49)"].lstrip("'"), "year": year, "value": value},
                locator=f"{name}:row {i + 2}",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        mapping = self.config.mapping(record.data["m49"])
        if mapping is None or record.data["value"] is None:
            return
        year = int(record.data["year"])
        yield CanonicalRow(
            source_series_key=record.data["m49"],
            period_start=date(year, 1, 1),
            period_end=date(year, 12, 31),
            value=float(record.data["value"]),
            original_unit=mapping.original_unit,
        )
