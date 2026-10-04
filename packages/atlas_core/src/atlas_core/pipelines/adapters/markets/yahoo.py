# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Yahoo Finance chart endpoint: daily closes of world equity indices.

Personal use only (licence `yahoo-personal-use`, display false): the product owner's own
analysis until a licensed market-data feed replaces it. The request identifies ATLAS honestly
(the shared User-Agent); nothing here imitates a browser or works around access controls.

A close is dated by the exchange's own calendar: Yahoo stamps each bar at the session open in
UTC, and the payload's `gmtoffset` turns that into the local trading day."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta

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

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class YahooChartAdapter(HttpAdapter):
    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Yahoo Finance",
            licence_id=self.config.licence,
            attribution="Market data: Yahoo Finance (personal use)",
            cadence=self.config.cadence,
            geography=sorted({s.entity.value or "" for s in self.config.series} - {""}),
            homepage_url="https://finance.yahoo.com/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="symbol", type="str"),
                FieldSpec(name="date", type="date"),
                FieldSpec(name="close", type="number", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        start = window.start or date(2016, 1, 1)
        end = window.end + timedelta(days=1)
        for mapping in self.config.series:
            params = {
                "period1": str(
                    int(
                        (
                            datetime(start.year, start.month, start.day, tzinfo=UTC) - EPOCH
                        ).total_seconds()
                    )
                ),
                "period2": str(
                    int(
                        (datetime(end.year, end.month, end.day, tzinfo=UTC) - EPOCH).total_seconds()
                    )
                ),
                "interval": "1d",
            }
            response = await self.http.get(URL.format(symbol=mapping.source_key), params=params)
            yield RawPayload(
                content=response.content,
                content_type="application/json",
                source_url=str(response.url),
                retrieved_at=datetime.now().astimezone(),
                label=mapping.source_key,
            )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        chart = body.get("chart") or {}
        if chart.get("error"):
            raise ValueError(f"Yahoo returned an error: {chart['error']}")
        result = (chart.get("result") or [None])[0]
        if not result:
            raise ValueError("Yahoo returned no result")
        meta = result["meta"]
        symbol = meta["symbol"]
        offset = timedelta(seconds=int(meta.get("gmtoffset") or 0))
        stamps = result.get("timestamp") or []
        closes = result["indicators"]["quote"][0].get("close") or []
        if len(stamps) != len(closes):
            raise ValueError(f"{symbol}: {len(stamps)} timestamps but {len(closes)} closes")
        # The latest session can come twice: the daily bar and a live bar stamped later the same
        # local day (seen for ^NZ50). One close per day: the latest non-null one.
        by_day: dict[date, tuple[int, float | None]] = {}
        for i, (ts, close) in enumerate(zip(stamps, closes, strict=True)):
            day = (EPOCH + timedelta(seconds=int(ts)) + offset).date()
            if day not in by_day or close is not None:
                by_day[day] = (i, close)
        for day, (i, close) in sorted(by_day.items()):
            yield RawRecord(
                data={"symbol": symbol, "date": day.isoformat(), "close": close},
                locator=f"{symbol}[{i}]",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        close = record.data["close"]
        if close is None:
            return  # a session Yahoo lists without a close (a holiday or a half-built bar)
        mapping = self.config.mapping(record.data["symbol"])
        day = date.fromisoformat(record.data["date"])
        yield CanonicalRow(
            source_series_key=record.data["symbol"],
            period_start=day,
            period_end=day,
            value=float(close),
            original_unit=mapping.original_unit if mapping else "index",
        )
