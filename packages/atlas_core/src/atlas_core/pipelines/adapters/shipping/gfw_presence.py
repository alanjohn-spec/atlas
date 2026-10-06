# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Global Fishing Watch AIS presence near the oil chokepoints (causation-map plan, A1 follow-up).

GFW combines satellite and shore AIS, so it sees the Gulf and the Red Sea, where free shore-only
feeds (aisstream) see nothing. Its vessel classes do not separate tankers from other cargo
ships, so this counts both: distinct `cargo` vessels in a box around each chokepoint per day,
and the hours they spent there. It is presence, not transits (PortWatch counts tankers
crossing), and arrives about four days after the day, against PortWatch's weekly update.

A config's `source_key` is "<portid>.vessels" or "<portid>.vessel_hours"; its options give each
chokepoint's box. One report request per chokepoint per calendar month, grouped by vessel, so
a day's distinct ships can be counted. The token travels in the Authorization header only.
Non-commercial use only (licence gfw-non-commercial), so operator-only."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field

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

URL = "https://gateway.api.globalfishingwatch.org/v3/4wings/report"
DATASET = "public-global-presence:latest"
FIRST_DAY = date(2024, 1, 1)
FIELDS = ("vessels", "vessel_hours")


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    # portid -> [lon_min, lat_min, lon_max, lat_max]
    boxes: dict[str, list[float]] = Field(min_length=1)
    # GFW fills in recent days late; an incremental run re-reads this many days.
    revision_days: int = 14


def _months(start: date, end: date) -> Iterator[tuple[date, date]]:
    first = start.replace(day=1)
    while first <= end:
        nxt = (first + timedelta(days=32)).replace(day=1)
        yield max(first, start), min(nxt - timedelta(days=1), end)
        first = nxt


def _polygon(box: list[float]) -> dict[str, object]:
    lon0, lat0, lon1, lat1 = box
    ring = [[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]]
    return {"geojson": {"type": "Polygon", "coordinates": [ring]}}


class GfwPresenceAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Global Fishing Watch",
            licence_id=self.config.licence,
            attribution="Source: Global Fishing Watch (globalfishingwatch.org), AIS presence",
            cadence="daily",
            geography=sorted(self.options.boxes),
            homepage_url="https://globalfishingwatch.org/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="portid", type="str"),
                FieldSpec(name="date", type="date"),
                FieldSpec(name="vessels", type="number"),
                FieldSpec(name="vessel_hours", type="number"),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        key = self.secrets.get("gfw_api_key", "")
        if not key:
            raise ValueError("ATLAS_GFW_API_KEY is not set")
        self.http.timeout = max(self.http.timeout, 300.0)  # a month of daily rows is slow
        start = max(window.start or FIRST_DAY, FIRST_DAY)
        if window.start is not None:
            start = max(FIRST_DAY, start - timedelta(days=self.options.revision_days))
        for portid, box in sorted(self.options.boxes.items()):
            for first, last in _months(start, window.end):
                response = await self.http.post_json(
                    URL,
                    params={
                        "spatial-resolution": "LOW",
                        "temporal-resolution": "DAILY",
                        "group-by": "VESSEL_ID",
                        "datasets[0]": DATASET,
                        "filters[0]": "vessel_type in ('cargo')",
                        # GFW's end date is exclusive.
                        "date-range": f"{first.isoformat()},{last + timedelta(days=1)}",
                        "format": "JSON",
                    },
                    body=_polygon(box),
                    headers={"Authorization": f"Bearer {key}"},
                )
                yield RawPayload(
                    content=response.content,
                    content_type="application/json",
                    source_url=URL,  # never the query: it is harmless, but keep URLs uniform
                    retrieved_at=datetime.now().astimezone(),
                    label=f"{portid} {first.isoformat()} {last.isoformat()}",
                )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        if "entries" not in body:
            raise ValueError(f"unexpected Global Fishing Watch response: {str(body)[:200]}")
        portid = payload.label.split(" ", 1)[0]
        rows: list[dict[str, object]] = []
        for entry in body["entries"]:
            for value in entry.values():
                rows += value or []
        vessels: dict[str, set[str]] = defaultdict(set)
        hours: dict[str, float] = defaultdict(float)
        for r in rows:
            day = str(r["date"])[:10]
            vessels[day].add(str(r.get("vesselId") or r.get("mmsi")))
            hours[day] += float(r.get("hours") or 0)  # type: ignore[arg-type]
        # A day inside the request with no ships is a zero, but only up to the last day GFW has
        # data for: later days are not yet processed, and a zero there would look like a closure.
        first = date.fromisoformat(payload.label.split(" ")[1])
        seen = sorted(vessels)
        days = (
            [
                (first + timedelta(days=k)).isoformat()
                for k in range((date.fromisoformat(seen[-1]) - first).days + 1)
            ]
            if seen
            else []
        )
        for i, day in enumerate(days):
            yield RawRecord(
                data={
                    "portid": portid,
                    "date": day,
                    "vessels": len(vessels[day]),
                    "vessel_hours": round(hours[day], 1),
                },
                locator=f"{payload.label}[{i}]",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        day = date.fromisoformat(str(record.data["date"]))
        for field in FIELDS:
            key = f"{record.data['portid']}.{field}"
            mapping = self.config.mapping(key)
            if mapping is None:
                continue
            yield CanonicalRow(
                source_series_key=key,
                period_start=day,
                period_end=day,
                value=float(record.data[field]),
                original_unit=mapping.original_unit,
            )
