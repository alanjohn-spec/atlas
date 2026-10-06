# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""U.S. Energy Information Administration, API v2 (Tier A, public domain).

Series are fetched by their v1-compatible id (`/v2/seriesid/PET.RWTC.D`), which returns the
newest observations first and pages with `offset`/`length`; that route ignores date filters,
so the adapter pages back until it passes the window start. The API key comes from the
environment (ATLAS_EIA_API_KEY) and never appears in stored artifacts' URLs.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime, timedelta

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

BASE = "https://api.eia.gov/v2/seriesid/"
PAGE = 5000


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    max_pages: int = 10
    # STEO series carry EIA's forecast after the latest history; keep months before this one.
    history_only: bool = False


class EiaSeriesAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="U.S. Energy Information Administration",
            licence_id=self.config.licence,
            attribution="Source: U.S. Energy Information Administration",
            cadence=self.config.cadence,
            geography=["US"],
            homepage_url="https://www.eia.gov/opendata/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="period", type="date"),
                FieldSpec(name="value", type="number", required=False),
                FieldSpec(name="units", type="str", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        key = self.secrets.get("eia_api_key", "")
        if not key:
            raise RuntimeError("ATLAS_EIA_API_KEY is not set; EIA datasets cannot run")
        for mapping in self.config.series:
            for page in range(self.options.max_pages):
                response = await self.http.get(
                    BASE + mapping.source_key,
                    params={"api_key": key, "offset": str(page * PAGE), "length": str(PAGE)},
                )
                body = response.json().get("response", {})
                rows = body.get("data") or []
                yield RawPayload(
                    content=json.dumps(
                        {"series": mapping.source_key, "data": rows}, sort_keys=True
                    ).encode(),
                    content_type="application/json",
                    # Never store the key: the artifact URL is rebuilt without it.
                    source_url=f"{BASE}{mapping.source_key}?offset={page * PAGE}&length={PAGE}",
                    retrieved_at=datetime.now().astimezone(),
                    label=f"{mapping.source_key} page {page + 1}",
                )
                oldest = min((r["period"] for r in rows), default=None)
                done = len(rows) < PAGE or (
                    window.start is not None and oldest is not None and _day(oldest) < window.start
                )
                if done:
                    break

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        for i, row in enumerate(body["data"]):
            # EIA's own short code ("RWTC") is kept separately: the mapping uses the full id.
            yield RawRecord(
                data={**row, "eia_code": row.get("series"), "series": body["series"]},
                locator=f"data[{i}]",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        value = record.data.get("value")
        if value is None or value == "":
            return
        start = _day(record.data["period"])
        if self.options.history_only and start >= date.today().replace(day=1):
            return  # a forecast (or the month in progress), not an observation
        mapping = self.config.mapping(record.data["series"])
        end = start + timedelta(days=6) if self.config.frequency == "weekly" else start
        if self.config.frequency == "weekly":
            # EIA dates a week by its last day (Friday); we store Saturday..Friday.
            start, end = start - timedelta(days=6), start
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=start,
            period_end=end,
            value=float(value),
            original_unit=mapping.original_unit if mapping else "unknown",
            attributes={"units": record.data.get("units")},
        )


def _day(text: str) -> date:
    """An EIA period as its first day: 2026-09-29 (daily, weekly) or 2026-09 (monthly)."""
    return date.fromisoformat(text[:10] if len(text) >= 10 else f"{text[:7]}-01")
