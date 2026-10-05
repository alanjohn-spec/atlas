# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""U.S. EIA international energy statistics, API v2 `international/data` (public domain).

Fills the countries JODI lacks (Russia, Iraq, Iran, the UAE, Brazil and others report no crude
quantities to JODI). A dataset config's `source_key` is "ISO3.PRODUCT.ACTIVITY.UNIT", e.g.
"IRQ.57.1.TBPD": Iraq, crude oil including lease condensate (57), production (1), thousand
barrels per day. One request covers every configured country, paged 5,000 rows at a time.
EIA marks missing months "--" or "NA"; those are gaps, not zeros. The API key comes from the
environment (ATLAS_EIA_API_KEY) and is never stored in an artifact's URL."""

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

URL = "https://api.eia.gov/v2/international/data/"
PAGE = 5000


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    first_year: int = 2015


class EiaInternationalAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def _parts(self) -> tuple[list[str], str, str, str]:
        keys = [s.source_key.split(".") for s in self.config.series]
        combos = {tuple(k[1:]) for k in keys}
        if len(combos) != 1:
            raise ValueError("one product, activity and unit per dataset")
        product, activity, unit = combos.pop()
        return sorted({k[0] for k in keys}), product, activity, unit

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="U.S. Energy Information Administration",
            licence_id=self.config.licence,
            attribution="Source: U.S. Energy Information Administration",
            cadence=self.config.cadence,
            geography=self._parts()[0],
            homepage_url="https://www.eia.gov/international/data/world",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="period", type="str"),
                FieldSpec(name="value", type="number", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        countries, product, activity, unit = self._parts()
        start = max(window.start.year if window.start else 0, self.options.first_year)
        params: list[tuple[str, str]] = [
            ("frequency", "monthly"),
            ("data[0]", "value"),
            ("facets[productId][]", product),
            ("facets[activityId][]", activity),
            ("facets[unit][]", unit),
            *(("facets[countryRegionId][]", c) for c in countries),
            ("start", f"{start}-01"),
            ("end", f"{window.end.year}-{window.end.month:02d}"),
            ("sort[0][column]", "period"),
            ("sort[0][direction]", "asc"),
            ("length", str(PAGE)),
        ]
        offset = 0
        while True:
            response = await self.http.get(
                URL,
                params=(
                    *params,
                    ("offset", str(offset)),
                    ("api_key", self.secrets.get("eia_api_key", "")),
                ),
            )
            body = json.loads(response.content)
            yield RawPayload(
                content=response.content,
                content_type="application/json",
                source_url=URL,  # the key never goes into a stored URL
                retrieved_at=datetime.now().astimezone(),
                label=f"rows {offset}-{offset + PAGE - 1}",
            )
            total = int((body.get("response") or {}).get("total") or 0)
            offset += PAGE
            if offset >= total:
                return

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        if "error" in body or "response" not in body:
            raise ValueError(f"EIA returned an error: {str(body)[:200]}")
        for i, r in enumerate(body["response"]["data"]):
            try:
                value: float | None = float(r["value"])
            except (TypeError, ValueError):
                value = None  # "--" or "NA": not published
            key = ".".join(
                str(r[k]) for k in ("countryRegionId", "productId", "activityId", "unit")
            )
            yield RawRecord(
                data={
                    "series": key,
                    "period": r["period"],
                    "value": value,
                },
                locator=f"{payload.label}[{i}]",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        mapping = self.config.mapping(record.data["series"])
        if mapping is None or record.data["value"] is None:
            return
        year, month = (int(x) for x in str(record.data["period"]).split("-"))
        start = date(year, month, 1)
        end = date(year + (month == 12), month % 12 + 1, 1)
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=start,
            period_end=date.fromordinal(end.toordinal() - 1),
            value=record.data["value"],
            original_unit=mapping.original_unit,
        )
