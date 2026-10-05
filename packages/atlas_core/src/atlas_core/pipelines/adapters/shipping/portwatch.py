# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""IMF PortWatch daily chokepoint transits, from its public ArcGIS feature service.

PortWatch counts ships crossing each chokepoint from AIS position signals and estimates the
cargo they carry. A dataset config's `source_key` is "<portid>.<field>", for example
"chokepoint6.n_tanker" (tankers through Hormuz that day) or "chokepoint6.capacity_tanker"
(their estimated cargo in metric tonnes). One query covers every configured chokepoint, paged
1,000 rows at a time, the service's limit. Data is published weekly; the latest days are
preliminary and are revised, which an incremental run picks up by re-reading recent weeks.

Personal use only (licence imf-portwatch-personal-use)."""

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

URL = (
    "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
    "Daily_Chokepoints_Data/FeatureServer/0/query"
)
PAGE = 1000  # the feature service's maxRecordCount
FIRST_DAY = date(2019, 1, 1)
FIELDS = ("n_tanker", "capacity_tanker", "n_total")


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    # PortWatch revises recent weeks; an incremental run re-reads this many days.
    revision_days: int = 42


class PortWatchChokepointAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def _ports(self) -> list[str]:
        return sorted({s.source_key.split(".", 1)[0] for s in self.config.series})

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="International Monetary Fund (IMF PortWatch)",
            licence_id=self.config.licence,
            attribution="Source: IMF PortWatch (portwatch.imf.org), based on AIS data",
            cadence="weekly",
            geography=self._ports(),
            homepage_url="https://portwatch.imf.org/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="portid", type="str"),
                FieldSpec(name="date", type="date"),
                *(FieldSpec(name=f, type="number", required=False) for f in FIELDS),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        start = max(window.start or FIRST_DAY, FIRST_DAY)
        if window.start is not None:
            start = max(FIRST_DAY, start - timedelta(days=self.options.revision_days))
        ports = ", ".join(f"'{p}'" for p in self._ports())
        where = (
            f"portid IN ({ports}) AND date >= DATE '{start.isoformat()}' "
            f"AND date <= DATE '{window.end.isoformat()}'"
        )
        offset = 0
        while True:
            response = await self.http.get(
                URL,
                params={
                    "where": where,
                    "outFields": "portid,date," + ",".join(FIELDS),
                    "orderByFields": "ObjectId",
                    "resultOffset": str(offset),
                    "resultRecordCount": str(PAGE),
                    "returnGeometry": "false",
                    "f": "json",
                },
            )
            yield RawPayload(
                content=response.content,
                content_type="application/json",
                source_url=str(response.url),
                retrieved_at=datetime.now().astimezone(),
                label=f"rows {offset}-{offset + PAGE - 1}",
            )
            body = json.loads(response.content)
            if not body.get("exceededTransferLimit") or not body.get("features"):
                return
            offset += PAGE

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        if "error" in body:
            raise ValueError(f"PortWatch returned an error: {body['error']}")
        if "features" not in body:
            raise ValueError(f"unexpected PortWatch response: {str(body)[:200]}")
        for i, feature in enumerate(body["features"]):
            a = feature["attributes"]
            yield RawRecord(
                data={"portid": a["portid"], "date": a["date"], **{f: a.get(f) for f in FIELDS}},
                locator=f"{payload.label}[{i}]",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        day = date.fromisoformat(str(record.data["date"])[:10])
        for field in FIELDS:
            key = f"{record.data['portid']}.{field}"
            mapping = self.config.mapping(key)
            value = record.data[field]
            if mapping is None or value is None:
                continue
            yield CanonicalRow(
                source_series_key=key,
                period_start=day,
                period_end=day,
                value=float(value),
                original_unit=mapping.original_unit,
            )
