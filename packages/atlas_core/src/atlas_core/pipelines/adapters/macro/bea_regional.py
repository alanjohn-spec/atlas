# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""U.S. Bureau of Economic Analysis Regional data (public domain): yearly GDP by state, the
yardstick that lets US states be ranked by burden like countries (completion plan C8).

One request, table SAGDP2 (GDP in current dollars, all industry total, line 1) for every state,
from the config's first year. A config's `source_key` is the state's FIPS code with three
zeros, as BEA reports it ("47000" for Tennessee). BEA reports millions of current dollars. The
API key comes from the environment (ATLAS_BEA_API_KEY) and is never stored in an artifact's
URL."""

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

URL = "https://apps.bea.gov/api/data"


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    first_year: int = 2015
    table: str = "SAGDP2"
    line: int = 1


class BeaRegionalAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="U.S. Bureau of Economic Analysis",
            licence_id=self.config.licence,
            attribution="Source: U.S. Bureau of Economic Analysis, Regional Economic Accounts",
            cadence=self.config.cadence,
            geography=["US"],
            homepage_url="https://apps.bea.gov/regional/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="fips", type="str"),
                FieldSpec(name="year", type="number"),
                FieldSpec(name="value", type="number", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        self.http.timeout = max(self.http.timeout, 300.0)  # BEA's API can take minutes
        years = ",".join(str(y) for y in range(self.options.first_year, window.end.year + 1))
        response = await self.http.get(
            URL,
            params=(
                ("UserID", self.secrets.get("bea_api_key", "")),
                ("method", "GetData"),
                ("datasetname", "Regional"),
                ("TableName", self.options.table),
                ("LineCode", str(self.options.line)),
                ("GeoFIPS", "STATE"),
                ("Year", years),
                ("ResultFormat", "json"),
            ),
        )
        yield RawPayload(
            content=response.content,
            content_type="application/json",
            source_url=URL,  # the key never goes into a stored URL
            retrieved_at=datetime.now().astimezone(),
            label=f"{self.options.table} line {self.options.line}",
        )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        results = (body.get("BEAAPI") or {}).get("Results") or {}
        if "Error" in results or "Data" not in results:
            raise ValueError(f"BEA returned an error: {str(results)[:300]}")
        for i, r in enumerate(results["Data"]):
            raw = str(r.get("DataValue") or "").replace(",", "")
            try:
                value: float | None = float(raw)
            except ValueError:
                value = None  # "(NA)", "(D)": not published
            yield RawRecord(
                data={"fips": str(r["GeoFips"]), "year": int(r["TimePeriod"]), "value": value},
                locator=f"{payload.label}[{i}]",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        mapping = self.config.mapping(record.data["fips"])
        if mapping is None or record.data["value"] is None:
            return
        year = int(record.data["year"])
        yield CanonicalRow(
            source_series_key=record.data["fips"],
            period_start=date(year, 1, 1),
            period_end=date(year, 12, 31),
            value=float(record.data["value"]),
            original_unit=mapping.original_unit,
        )
