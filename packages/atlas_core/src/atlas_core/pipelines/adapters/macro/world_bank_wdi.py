# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""World Bank World Development Indicators API (annual, every country in one call per
indicator). A dataset config's `source_key` is "ISO3.INDICATOR" (e.g. IND.SP.POP.TOTL);
regional aggregates (World, Euro area, income groups) are not mapped and are skipped. A
null value is a year the World Bank has not published, not an observation."""

from __future__ import annotations

import json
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

URL = "https://api.worldbank.org/v2/country/all/indicator/{indicator}"
PER_PAGE = 20000


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    first_year: int = 1960


class WorldBankWdiAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    @property
    def indicators(self) -> list[str]:
        return sorted({s.source_key.split(".", 1)[1] for s in self.config.series})

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="World Bank",
            licence_id=self.config.licence,
            attribution="Source: World Bank, World Development Indicators (CC BY 4.0)",
            cadence="annual",
            geography=sorted({s.source_key.split(".", 1)[0] for s in self.config.series}),
            homepage_url="https://data.worldbank.org/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="year", type="str"),
                FieldSpec(name="value", type="number", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        first = max(window.start.year if window.start else 0, self.options.first_year)
        for indicator in self.indicators:
            page, pages = 1, 1
            while page <= pages:
                response = await self.http.get(
                    URL.format(indicator=indicator),
                    params={
                        "format": "json",
                        "per_page": str(PER_PAGE),
                        "page": str(page),
                        "date": f"{first}:{window.end.year}",
                    },
                )
                head = json.loads(response.content)[0]
                pages = int(head.get("pages") or 1)
                yield RawPayload(
                    content=response.content,
                    content_type="application/json",
                    source_url=str(response.url),
                    retrieved_at=datetime.now().astimezone(),
                    label=f"{indicator} page {page}",
                )
                page += 1

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        if not isinstance(body, list) or len(body) < 2:
            raise ValueError(f"unexpected World Bank response: {str(body)[:200]}")
        wanted = {s.source_key for s in self.config.series}
        for i, row in enumerate(body[1] or []):
            key = f"{row['countryiso3code']}.{row['indicator']['id']}"
            if key in wanted:
                yield RawRecord(
                    data={"series": key, "year": row["date"], "value": row["value"]},
                    locator=f"{payload.label}[{i}]",
                )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        value = record.data["value"]
        if value is None:
            return
        year = int(record.data["year"])
        mapping = self.config.mapping(record.data["series"])
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=date(year, 1, 1),
            period_end=date(year, 12, 31),
            value=float(value),
            original_unit=mapping.original_unit if mapping else "persons",
        )
