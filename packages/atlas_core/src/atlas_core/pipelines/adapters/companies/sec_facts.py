# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""SEC EDGAR XBRL company facts: transport companies' fuel costs and revenue (plan F19).

One request per company (`/api/xbrl/companyfacts/CIK##########.json`), paced well under SEC's
10 a second. Only calendar-year values are kept: facts SEC has assigned an annual frame (CYyyyy)
to, which de-duplicates the same year repeated in later filings. Values are stored in millions
of US dollars, from FIRST_YEAR. A config's `source_key` is "<cik>.fuel_costs" or
"<cik>.revenue". Public domain (licence sec-public-domain)."""

from __future__ import annotations

import json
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

URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
FIELDS = {
    "fuel_costs": ("FuelCosts",),
    # Companies report revenue under one of these; the first with a value for the year wins.
    "revenue": (
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "OperatingRevenue",
    ),
}
ANNUAL = re.compile(r"^CY(\d{4})$")
FIRST_YEAR = 2015


class SecCompanyFactsAdapter(HttpAdapter):
    def _ciks(self) -> list[str]:
        return sorted({s.source_key.split(".", 1)[0] for s in self.config.series})

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="U.S. Securities and Exchange Commission",
            licence_id=self.config.licence,
            attribution="Source: U.S. Securities and Exchange Commission (EDGAR XBRL)",
            cadence="annual",
            geography=["US"],
            homepage_url="https://www.sec.gov/edgar",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="cik", type="str"),
                FieldSpec(name="field", type="str"),
                FieldSpec(name="year", type="number"),
                FieldSpec(name="usd", type="number"),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        self.http.min_interval = max(self.http.min_interval, 0.2)  # SEC: under 10 a second
        for cik in self._ciks():
            response = await self.http.get(URL.format(cik=cik))
            yield RawPayload(
                content=response.content,
                content_type="application/json",
                source_url=str(response.url),
                retrieved_at=datetime.now().astimezone(),
                label=cik,
            )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        if "facts" not in body:
            raise ValueError(f"unexpected SEC response for CIK {payload.label}: {str(body)[:200]}")
        gaap = body["facts"].get("us-gaap", {})
        for field, tags in FIELDS.items():
            by_year: dict[int, float] = {}
            for tag in tags:
                for fact in gaap.get(tag, {}).get("units", {}).get("USD", []):
                    m = ANNUAL.match(str(fact.get("frame", "")))
                    # A cost or revenue below zero is a sign error in the filing (Southwest's
                    # 2007 fuel cost is filed as -$2.69bn), not a value.
                    if not m or float(fact["val"]) < 0:
                        continue
                    year = int(m.group(1))
                    if year >= FIRST_YEAR and year not in by_year:
                        by_year[year] = float(fact["val"])
            for year in sorted(by_year):
                yield RawRecord(
                    data={"cik": payload.label, "field": field, "year": year, "usd": by_year[year]},
                    locator=f"{payload.label}:{field}:{year}",
                )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        key = f"{record.data['cik']}.{record.data['field']}"
        mapping = self.config.mapping(key)
        if mapping is None:
            return
        year = int(record.data["year"])
        yield CanonicalRow(
            source_series_key=key,
            period_start=date(year, 1, 1),
            period_end=date(year, 12, 31),
            value=float(record.data["usd"]) / 1e6,
            original_unit=mapping.original_unit,
        )
