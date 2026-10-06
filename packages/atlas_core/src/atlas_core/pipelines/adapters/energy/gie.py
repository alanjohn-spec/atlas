# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Gas Infrastructure Europe transparency APIs: AGSI+ (gas storage) and ALSI (LNG terminals).

A dataset config's `options.api` picks the platform; a series `source_key` is
"<area>.<field>", where area is a country code (DE) or EU, and field is one the platform reports
for a gas day: AGSI+ `full` (% of working gas capacity) or `gasInStorage` (TWh); ALSI
`inventory.gwh` (LNG in tanks) or `sendOut` (GWh). One paged request per area for the window;
the key travels in the x-key header only. Personal use (licence gie-personal-use)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime
from typing import Any, Literal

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

URLS = {"agsi": "https://agsi.gie.eu/api", "alsi": "https://alsi.gie.eu/api"}
PAGE = 300


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    api: Literal["agsi", "alsi"]
    first_day: date = date(2019, 1, 1)


def _field(row: dict[str, Any], path: str) -> float | None:
    value: Any = row
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    try:
        return float(value) if value not in (None, "", "-") else None
    except (TypeError, ValueError):
        return None


class GieAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def _areas(self) -> list[str]:
        return sorted({s.source_key.split(".", 1)[0] for s in self.config.series})

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Gas Infrastructure Europe",
            licence_id=self.config.licence,
            attribution="Source: GIE AGSI+ / ALSI",
            cadence=self.config.cadence,
            geography=self._areas(),
            homepage_url=URLS[self.options.api].removesuffix("/api"),
        )

    def _fields(self) -> list[str]:
        return sorted({s.source_key.split(".", 1)[1] for s in self.config.series})

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="area", type="str"),
                FieldSpec(name="day", type="date"),
                *(FieldSpec(name=f, type="number", required=False) for f in self._fields()),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        key = self.secrets.get("gie_api_key", "")
        if not key:
            raise ValueError("ATLAS_GIE_API_KEY is not set")
        start = max(window.start or self.options.first_day, self.options.first_day)
        url = URLS[self.options.api]
        for area in self._areas():
            scope = {"type": "eu"} if area == "EU" else {"country": area}
            page, last = 1, 1
            while page <= last:
                response = await self.http.get(
                    url,
                    params={
                        **scope,
                        "from": start.isoformat(),
                        "to": window.end.isoformat(),
                        "size": str(PAGE),
                        "page": str(page),
                    },
                    headers={"x-key": key},
                )
                body = json.loads(response.content)
                last = int(body.get("last_page") or 1)
                yield RawPayload(
                    content=response.content,
                    content_type="application/json",
                    source_url=f"{url}?area={area}&page={page}",
                    retrieved_at=datetime.now().astimezone(),
                    label=f"{area} page {page}",
                )
                page += 1

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        if "data" not in body:
            raise ValueError(f"unexpected GIE response: {str(body)[:200]}")
        area = payload.label.split(" ", 1)[0]
        for i, row in enumerate(body["data"]):
            yield RawRecord(
                data={
                    "area": area,
                    "day": row["gasDayStart"],
                    **{f: _field(row, f) for f in self._fields()},
                },
                locator=f"{payload.label}[{i}]",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        day = date.fromisoformat(str(record.data["day"]))
        for mapping in self.config.series:
            area, field = mapping.source_key.split(".", 1)
            if area != record.data["area"]:
                continue
            value = record.data.get(field)
            if value is None:
                continue
            yield CanonicalRow(
                source_series_key=mapping.source_key,
                period_start=day,
                period_end=day,
                value=value,
                original_unit=mapping.original_unit,
            )
