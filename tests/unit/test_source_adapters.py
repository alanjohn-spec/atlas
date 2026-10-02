# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Real-source adapters against recorded responses (offline), and the HTTP resilience
they share: retries with backoff, giving up, and the circuit breaker."""

from __future__ import annotations

import io
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import httpx
import openpyxl
import pytest

from atlas_core.pipelines.adapters.commodities.world_bank import PinkSheetAdapter
from atlas_core.pipelines.adapters.energy.eia import EiaSeriesAdapter
from atlas_core.pipelines.adapters.energy.jodi import JodiPrimaryAdapter
from atlas_core.pipelines.adapters.macro.fred import FredSeriesAdapter
from atlas_core.pipelines.adapters.rates.us_treasury import TreasuryYieldCurveAdapter
from atlas_core.pipelines.framework.contracts import CanonicalRow, Window
from atlas_core.pipelines.framework.dataset_config import CONFIG_DIR, load_config
from atlas_core.pipelines.framework.http import SourceHttp, SourceUnavailableError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sources"


async def _no_sleep(_: float) -> None:
    return None


def http(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    attempts: int = 4,
    breaker_threshold: int = 5,
) -> SourceHttp:
    return SourceHttp(
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        sleep=_no_sleep,
        attempts=attempts,
        breaker_threshold=breaker_threshold,
    )


async def rows_from(adapter: object, window: Window) -> list[CanonicalRow]:
    out: list[CanonicalRow] = []
    async for payload in adapter.extract(window):  # type: ignore[attr-defined]
        for record in adapter.parse(payload):  # type: ignore[attr-defined]
            out.extend(adapter.to_canonical(record))  # type: ignore[attr-defined]
    return out


async def test_treasury_reads_columns_by_name() -> None:
    body = (FIXTURES / "treasury_2026_head.csv").read_bytes()
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=body)

    cfg = load_config(CONFIG_DIR / "us_treasury_par_yields.yaml")
    adapter = TreasuryYieldCurveAdapter(cfg, {}, http(handler))
    rows = await rows_from(adapter, Window(start=date(2026, 9, 1), end=date(2026, 10, 2)))
    ten = {r.period_start: r.value for r in rows if r.source_series_key == "10 Yr"}
    assert ten[date(2026, 10, 1)] == 5.24  # matches the recorded file's first row
    assert ten[date(2026, 9, 30)] == 5.29
    assert {r.original_unit for r in rows} == {"percent"}
    assert len(seen) == 1
    assert "2026" in seen[0]


async def test_fred_skips_missing_value_marker() -> None:
    body = (FIXTURES / "fred_dtwexbgs_sample.csv").read_bytes()
    cfg = load_config(CONFIG_DIR / "fred_dollar_index.yaml")
    adapter = FredSeriesAdapter(cfg, {}, http(lambda _: httpx.Response(200, content=body)))
    rows = await rows_from(adapter, Window(start=None, end=date(2026, 10, 2)))
    days = {r.period_start for r in rows}
    assert date(2026, 1, 1) not in days  # "." in the file: no observation, not a null
    assert rows[0].period_start == date(2006, 1, 2)
    assert rows[0].value == pytest.approx(101.4155)
    assert all(r.original_unit == "index" for r in rows)


def pink_sheet_xlsx() -> bytes:
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Monthly Prices"
    sheet.append(["World Bank Commodity Price Data (The Pink Sheet)"])
    sheet.append(["monthly prices in nominal US dollars, 1960 to present"])
    sheet.append(["(monthly series are available only in nominal US dollars)"])
    sheet.append(["Updated on September 02, 2026"])
    names = [
        "Crude oil, Brent",
        "Crude oil, Dubai",
        "Crude oil, WTI",
        "Coal, Australian",
        "Natural gas, US",
        "Copper",
        "Gold",
        "Wheat, US HRW",
    ]
    sheet.append([None, *names])
    sheet.append(
        [
            None,
            "($/bbl)",
            "($/bbl)",
            "($/bbl)",
            "($/mt)",
            "($/mmbtu)",
            "($/mt)",
            "($/troy oz)",
            "($/mt)",
        ]
    )
    sheet.append(["1960M01", 1.63, 1.63, "…", "…", 0.14, 678.0, 35.27, 60.0])
    sheet.append(["2026M08", 90.9, 89.1, 86.4, 135.2, 2.77, 14326.0, 4411.0, 330.0])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


async def test_pink_sheet_finds_link_reads_headers_and_skips_unpublished() -> None:
    link = "https://thedocs.worldbank.org/en/doc/abc-0050012026/related/CMO-Historical-Data-Monthly.xlsx"

    def handler(request: httpx.Request) -> httpx.Response:
        if "commodity-markets" in str(request.url):
            return httpx.Response(200, text=f'<a href="{link}">Monthly prices</a>')
        assert str(request.url) == link
        return httpx.Response(200, content=pink_sheet_xlsx())

    cfg = load_config(CONFIG_DIR / "world_bank_pink_sheet.yaml")
    adapter = PinkSheetAdapter(cfg, {}, http(handler))
    rows = await rows_from(adapter, Window(start=None, end=date(2026, 10, 2)))
    by = {(r.source_series_key, r.period_start): r for r in rows}
    assert by[("Copper", date(2026, 8, 1))].value == 14326.0
    assert by[("Copper", date(2026, 8, 1))].period_end == date(2026, 8, 31)
    assert by[("Gold", date(2026, 8, 1))].original_unit == "usd_oz_t"
    assert ("Coal, Australian", date(1960, 1, 1)) not in by  # "…" is not an observation
    assert by[("Crude oil, WTI", date(2026, 8, 1))].value == 86.4


async def test_pink_sheet_fails_loudly_when_layout_changes() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<p>no links today</p>")

    cfg = load_config(CONFIG_DIR / "world_bank_pink_sheet.yaml")
    adapter = PinkSheetAdapter(cfg, {}, http(handler))
    with pytest.raises(ValueError, match="expected one monthly Pink Sheet link"):
        await rows_from(adapter, Window(start=None, end=date(2026, 10, 2)))


async def test_http_retries_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] < 3 else httpx.Response(200, text="ok")

    client = http(handler)
    assert (await client.get("https://example.org/x")).text == "ok"
    assert calls["n"] == 3


async def test_http_does_not_retry_client_errors() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(404)

    with pytest.raises(httpx.HTTPStatusError):
        await http(handler).get("https://example.org/missing")
    assert calls["n"] == 1


async def test_http_circuit_breaker_opens_after_repeated_failures() -> None:
    calls = {"n": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(502)

    client = http(handler, attempts=2, breaker_threshold=2)
    for _ in range(2):
        with pytest.raises(SourceUnavailableError, match="did not answer"):
            await client.get("https://flaky.example/data")
    with pytest.raises(SourceUnavailableError, match="pausing requests"):
        await client.get("https://flaky.example/data")
    assert calls["n"] == 4  # the third call never reached the network


async def test_jodi_filters_country_and_skips_confidential_values() -> None:
    body = (FIXTURES / "jodi_2025_sample.csv").read_bytes()
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=body)

    cfg = load_config(CONFIG_DIR / "jodi_india_oil.yaml")
    adapter = JodiPrimaryAdapter(cfg, {}, http(handler))
    rows = await rows_from(adapter, Window(start=date(2025, 1, 1), end=date(2025, 12, 31)))
    assert seen == [
        "https://www.jodidata.org/_resources/files/downloads/oil-data/annual-csv/primary/primaryyear2025.csv"
    ]
    keys = {(r.source_series_key, r.period_start) for r in rows}
    assert ("CRUDEOIL.TOTIMPSB.KTONS", date(2025, 1, 1)) in keys
    assert ("CRUDEOIL.TOTIMPSB.KTONS", date(2025, 3, 1)) not in keys  # "x": confidential
    assert ("CRUDEOIL.INDPROD.KTONS", date(2025, 3, 1)) not in keys  # "-": not applicable
    assert all(r.original_unit == "kt" for r in rows)  # KBD rows are not mapped
    assert {r.attributes["assessment_code"] for r in rows} <= {"1", "2", "3"}
    assert len({r.period_start for r in rows}) == 2  # UAE rows filtered out by country


async def test_eia_weekly_dates_by_week_end_and_never_stores_the_key() -> None:
    body = (FIXTURES / "eia_wcestus1_page.json").read_bytes()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=body)

    cfg = load_config(CONFIG_DIR / "eia_weekly_petroleum.yaml")
    only_stocks = cfg.model_copy(update={"series": [cfg.series[0]]})
    adapter = EiaSeriesAdapter(only_stocks, {"eia_api_key": "SECRET-KEY"}, http(handler))
    payloads = [
        p async for p in adapter.extract(Window(start=date(2026, 9, 1), end=date(2026, 10, 2)))
    ]
    assert "SECRET-KEY" in str(seen[0].url)  # sent to EIA...
    assert all("SECRET-KEY" not in p.source_url for p in payloads)  # ...never stored
    assert all(b"SECRET-KEY" not in p.content for p in payloads)
    rows = [r for p in payloads for rec in adapter.parse(p) for r in adapter.to_canonical(rec)]
    first = rows[0]
    assert first.source_series_key == "PET.WCESTUS1.W"  # EIA's short code does not override it
    assert first.period_end.weekday() == 4  # EIA dates weeks by their Friday
    assert first.period_start == first.period_end - timedelta(days=6)
    assert first.original_unit == "kbbl"


async def test_eia_refuses_to_run_without_a_key() -> None:
    cfg = load_config(CONFIG_DIR / "eia_weekly_petroleum.yaml")
    adapter = EiaSeriesAdapter(cfg, {}, http(lambda _: httpx.Response(200, json={})))
    with pytest.raises(RuntimeError, match="ATLAS_EIA_API_KEY"):
        await rows_from(adapter, Window(start=None, end=date(2026, 10, 2)))
