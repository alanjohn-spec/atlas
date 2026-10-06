# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""UN Comtrade monthly trade by reporter and partner (personal use, free subscription).

A dataset config's `source_key` is "<reporter ISO3><<partner ISO3>", e.g. "IND<IRQ" for India's
imports from Iraq. One request per year covers every configured reporter and month (well under
the 100,000-record and 500-calls-a-day limits). Only totals are kept: all customs procedures
(C00), all transport modes (0) and no second partner (0). The key travels only in the
Ocp-Apim-Subscription-Key header, so no stored URL or error ever contains it.

Monthly data lag: most customs report within two to four months; a few only annually."""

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

URL = "https://comtradeapi.un.org/data/v1/get/C/M/HS"


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    commodity: str = "2709"
    flow: str = "M"  # imports
    first_year: int = 2019
    reporter_codes: dict[str, int]  # ISO3 -> Comtrade (M49) reporter code


class ComtradeAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="United Nations Statistics Division (UN Comtrade)",
            licence_id=self.config.licence,
            attribution="Source: UN Comtrade Database",
            cadence=self.config.cadence,
            geography=sorted(self.options.reporter_codes),
            homepage_url="https://comtradeplus.un.org/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="period", type="str"),
                FieldSpec(name="net_kg", type="number", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        o = self.options
        key = self.secrets.get("comtrade_api_key", "")
        if not key:
            raise ValueError("ATLAS_COMTRADE_API_KEY is not set")
        first = max(window.start.year if window.start else o.first_year, o.first_year)
        reporters = ",".join(str(c) for c in sorted(o.reporter_codes.values()))
        for year in range(first, window.end.year + 1):
            months = ",".join(f"{year}{m:02d}" for m in range(1, 13))
            response = await self.http.get(
                URL,
                params={
                    "reporterCode": reporters,
                    "period": months,
                    "cmdCode": o.commodity,
                    "flowCode": o.flow,
                    "partner2Code": "0",
                    "customsCode": "C00",
                    "motCode": "0",
                    "includeDesc": "true",  # without it the ISO codes come back null
                },
                headers={"Ocp-Apim-Subscription-Key": key},
            )
            yield RawPayload(
                content=response.content,
                content_type="application/json",
                source_url=f"{URL}?period={year}&cmdCode={o.commodity}&flowCode={o.flow}",
                retrieved_at=datetime.now().astimezone(),
                label=f"{year}",
            )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        if "data" not in body:
            raise ValueError(f"unexpected UN Comtrade response: {str(body)[:200]}")
        rows = body["data"]
        if rows and not any(r.get("reporterISO") for r in rows):
            raise ValueError("UN Comtrade rows carry no ISO codes (was includeDesc dropped?)")
        for i, r in enumerate(rows):
            if not r.get("reporterISO") or not r.get("partnerISO"):
                continue
            yield RawRecord(
                data={
                    "series": f"{r['reporterISO']}<{r['partnerISO']}",
                    "period": str(r["period"]),
                    "net_kg": r.get("netWgt"),
                },
                locator=f"{payload.label}[{i}]",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        mapping = self.config.mapping(record.data["series"])
        if mapping is None or record.data["net_kg"] in (None, 0):
            return  # an origin not configured, or a row without a weight
        period = record.data["period"]
        year, month = int(period[:4]), int(period[4:6])
        start = date(year, month, 1)
        end = date(year + (month == 12), month % 12 + 1, 1)
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=start,
            period_end=date.fromordinal(end.toordinal() - 1),
            value=float(record.data["net_kg"]),
            original_unit=mapping.original_unit,
        )
