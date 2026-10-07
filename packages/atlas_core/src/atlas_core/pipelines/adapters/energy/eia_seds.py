# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""U.S. EIA State Energy Data System (SEDS), API v2 `seds/data` (public domain): yearly energy
use by state, sector and fuel.

A dataset config's `source_key` is "STATE.SERIES", e.g. "TN.PAACP": Tennessee, all petroleum
products consumed by transport, thousand barrels. One request covers every configured state and
series, paged 5,000 rows at a time. SEDS runs about 18 months behind; a year's figures are
revised when the next release comes out. The API key comes from the environment
(ATLAS_EIA_API_KEY) and is never stored in an artifact's URL."""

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

URL = "https://api.eia.gov/v2/seds/data/"
PAGE = 5000


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    first_year: int = 2000


class EiaSedsAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def _parts(self) -> tuple[list[str], list[str]]:
        keys = [s.source_key.split(".") for s in self.config.series]
        return sorted({k[0] for k in keys}), sorted({k[1] for k in keys})

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="U.S. Energy Information Administration",
            licence_id=self.config.licence,
            attribution="Source: U.S. Energy Information Administration, State Energy Data System",
            cadence=self.config.cadence,
            geography=self._parts()[0],
            homepage_url="https://www.eia.gov/state/seds/",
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
        states, codes = self._parts()
        params: list[tuple[str, str]] = [
            ("frequency", "annual"),
            ("data[0]", "value"),
            *(("facets[seriesId][]", c) for c in codes),
            *(("facets[stateId][]", s) for s in states),
            ("start", str(self.options.first_year)),
            ("end", str(window.end.year)),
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
                value = None  # not published
            yield RawRecord(
                data={
                    "series": f"{r['stateId']}.{r['seriesId']}",
                    "period": r["period"],
                    "value": value,
                },
                locator=f"{payload.label}[{i}]",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        mapping = self.config.mapping(record.data["series"])
        if mapping is None or record.data["value"] is None:
            return
        year = int(record.data["period"])
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=date(year, 1, 1),
            period_end=date(year, 12, 31),
            value=record.data["value"],
            original_unit=mapping.original_unit,
        )
