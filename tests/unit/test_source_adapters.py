# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Real-source adapters against recorded responses (offline), and the HTTP resilience
they share: retries with backoff, giving up, and the circuit breaker."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import openpyxl
import pytest

from atlas_core.pipelines.adapters.commodities.world_bank import PinkSheetAdapter
from atlas_core.pipelines.adapters.energy.eia import EiaSeriesAdapter
from atlas_core.pipelines.adapters.energy.jodi import JodiPrimaryAdapter
from atlas_core.pipelines.adapters.energy.ppac import PpacTableAdapter, normalise
from atlas_core.pipelines.adapters.macro.fred import FredSeriesAdapter
from atlas_core.pipelines.adapters.markets.yahoo import YahooChartAdapter
from atlas_core.pipelines.adapters.rates.us_treasury import TreasuryYieldCurveAdapter
from atlas_core.pipelines.adapters.shipping.portwatch import PortWatchChokepointAdapter
from atlas_core.pipelines.framework.contracts import CanonicalRow, RawPayload, Window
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
    # The newer series, with the real file's quirks: a doubled space in "Rice, Thai 5%  ".
    extra = [
        "Silver",
        "Platinum",
        "Aluminum",
        "Nickel",
        "Zinc",
        "Lead",
        "Tin",
        "Iron ore, cfr spot",
        "Natural gas, Europe",
        "Liquefied natural gas, Japan",
        "Maize",
        "Soybeans",
        "Soybean oil",
        "Palm oil",
        "Rice, Thai 5%  ",
        "Sugar, world",
        "Coffee, Arabica",
        "Cocoa",
        "Cotton, A Index",
        "Rubber, TSR20 **",
        "Rubber, RSS3",
        "Urea",
        "DAP",
    ]
    for col, name in enumerate(extra, start=len(names) + 2):
        sheet.cell(row=5, column=col, value=name)
        sheet.cell(row=6, column=col, value="($/mt)")
    sheet.append(["1960M01", 1.63, 1.63, "…", "…", 0.14, 678.0, 35.27, 60.0, *(["…"] * len(extra))])
    sheet.append(
        [
            "2026M08",
            90.9,
            89.1,
            86.4,
            135.2,
            2.77,
            14326.0,
            4411.0,
            330.0,
            *[float(i + 10) for i in range(len(extra))],
        ]
    )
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
    assert by[("Silver", date(2026, 8, 1))].value == 10.0
    assert by[("Rice, Thai 5%", date(2026, 8, 1))].value == 24.0  # header whitespace normalised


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


def _ppac(fixture_by_year: dict[str, str], seen: list[dict[str, str]] | None = None) -> SourceHttp:
    def handler(request: httpx.Request) -> httpx.Response:
        form = dict(httpx.QueryParams(request.content.decode()))
        if seen is not None:
            seen.append(form)
        name = fixture_by_year.get(form["financialYear"])
        if name is None:
            return httpx.Response(200, content=b'{"result":[]}')
        return httpx.Response(200, content=(FIXTURES / name).read_bytes())

    return http(handler)


def test_ppac_titles_lose_markup_and_footnote_markers() -> None:
    assert normalise('<b id="lupdateddate">PRODUCT EXPORT @</b>') == "product export"
    assert normalise("MS!") == "ms"
    assert normalise("LNG import**") == "lng import"
    assert normalise("TOTAL, ") == "total"
    assert normalise("IOCL-BARAUNI,BIHAR") == "iocl-barauni,bihar"


async def test_ppac_keys_repeated_titles_by_section_and_posts_one_form_per_year() -> None:
    seen: list[dict[str, str]] = []
    cfg = load_config(CONFIG_DIR / "ppac_india_trade.yaml")
    adapter = PpacTableAdapter(cfg, {}, _ppac({"2025-2026": "ppac_trade_2025-2026.json"}, seen))
    rows = await rows_from(adapter, Window(start=date(2025, 6, 1), end=date(2026, 5, 1)))
    by = {(r.source_series_key, r.period_start): r.value for r in rows}
    # Fixture: CRUDE OIL April 20986 and March 19389; LPG is 1606 imported and 46 exported.
    assert by[("import/crude oil", date(2025, 4, 1))] == 20986
    assert by[("import/crude oil", date(2026, 3, 1))] == 19389
    assert by[("import/lpg", date(2025, 4, 1))] == 1606
    assert by[("export/hsd", date(2025, 4, 1))] == 1296
    assert ("net import", date(2025, 4, 1)) in by  # top level again after the export section
    assert [f["financialYear"] for f in seen] == ["2025-2026", "2026-2027"]
    assert {f["pageId"] for f in seen} == {"14"}
    assert all(r.period_end.month == r.period_start.month for r in rows)


async def test_ppac_drops_the_month_in_progress_and_keys_the_financial_year_row() -> None:
    cfg = load_config(CONFIG_DIR / "ppac_indian_basket.yaml")
    adapter = PpacTableAdapter(cfg, {}, _ppac({"2026-2027": "ppac_icb_2026-2027.json"}))
    payloads = [
        p async for p in adapter.extract(Window(start=date(2026, 4, 1), end=date(2026, 9, 30)))
    ]
    early = payloads[0].model_copy(update={"retrieved_at": datetime(2026, 9, 15, tzinfo=UTC)})
    months = [adapter.to_canonical(r) for r in adapter.parse(early)]
    starts = sorted(row.period_start for rows in months for row in rows)
    assert starts[0] == date(2026, 4, 1)
    assert starts[-1] == date(2026, 8, 1)  # September was still in progress on the 15th
    late = payloads[0].model_copy(update={"retrieved_at": datetime(2026, 10, 3, tzinfo=UTC)})
    values = {
        row.period_start: row.value
        for record in adapter.parse(late)
        for row in adapter.to_canonical(record)
    }
    assert values[date(2026, 9, 1)] == pytest.approx(116.09, abs=0.005)


async def test_ppac_reads_bold_rows() -> None:
    cfg = load_config(CONFIG_DIR / "ppac_india_gas.yaml")
    adapter = PpacTableAdapter(cfg, {}, _ppac({"2026-2027": "ppac_gas_2026-2027.json"}))
    rows = await rows_from(adapter, Window(start=date(2026, 4, 1), end=date(2026, 6, 30)))
    april = {
        r.source_series_key: r.value or 0.0 for r in rows if r.period_start == date(2026, 4, 1)
    }
    assert april["net production"] + april["lng import"] == pytest.approx(
        april["total consumption (net production + lng import)"], abs=2
    )


async def test_ppac_retries_an_empty_body_then_fails_the_run() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, content=b"")

    cfg = load_config(CONFIG_DIR / "ppac_india_gas.yaml")
    adapter = PpacTableAdapter(cfg, {}, http(handler))
    with pytest.raises(RuntimeError, match="no table"):
        await rows_from(adapter, Window(start=date(2026, 4, 1), end=date(2026, 6, 30)))
    assert calls == 4


async def test_ppac_quarantines_a_row_served_for_the_wrong_year() -> None:
    # Recorded behaviour: asking for FY 2022-2023 returned a row labelled "2023-24".
    body = (FIXTURES / "ppac_icb_2026-2027.json").read_bytes()
    cfg = load_config(CONFIG_DIR / "ppac_indian_basket.yaml")
    adapter = PpacTableAdapter(cfg, {}, http(lambda _: httpx.Response(200, content=body)))
    payloads = [
        p async for p in adapter.extract(Window(start=date(2025, 4, 1), end=date(2025, 5, 1)))
    ]
    records = list(adapter.parse(payloads[0]))  # FY 2025-2026 asked, 2026-27 served
    assert records
    with pytest.raises(
        ValueError, match="labelled 2026-27 was served for financial year 2025-2026"
    ):
        list(adapter.to_canonical(records[0]))


async def test_yahoo_skips_holiday_bars_and_asks_for_the_window() -> None:
    body = (FIXTURES / "yahoo_nsei_2026-09-29.json").read_bytes()
    cfg = load_config(CONFIG_DIR / "yahoo_world_indices.yaml")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=body)

    adapter = YahooChartAdapter(cfg, {}, http(handler))
    rows = await rows_from(adapter, Window(start=date(2026, 9, 28), end=date(2026, 10, 2)))
    nifty = [r for r in rows if r.source_series_key == "^NSEI"]
    # One request per configured market, each for the window (end day included).
    assert len(seen) == len(cfg.series)
    assert seen[0].url.params["interval"] == "1d"
    assert seen[0].url.params["period2"] == str(int(datetime(2026, 10, 3, tzinfo=UTC).timestamp()))
    # 2 Oct is a holiday: Yahoo lists the bar with a null close; it is skipped, not stored.
    # (The mock answers every market with the same Nifty file, hence the set.)
    assert sorted({r.period_start for r in nifty}) == [
        date(2026, 9, 28),
        date(2026, 9, 29),
        date(2026, 9, 30),
        date(2026, 10, 1),
    ]
    assert nifty[-1].value == pytest.approx(22421.949, abs=1e-3)


def test_yahoo_dates_a_close_by_the_exchange_calendar() -> None:
    """Sydney in summer (UTC+11) opens at 23:00 UTC the day before: the bar is the local day."""
    cfg = load_config(CONFIG_DIR / "yahoo_world_indices.yaml")
    adapter = YahooChartAdapter(cfg, {}, http(lambda _: httpx.Response(500)))
    open_utc = datetime(2026, 1, 5, 23, 0, tzinfo=UTC)  # Tuesday 6 Jan 10:00 in Sydney
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {"symbol": "^AXJO", "gmtoffset": 39600},
                    "timestamp": [int(open_utc.timestamp())],
                    "indicators": {"quote": [{"close": [8700.5]}]},
                }
            ],
            "error": None,
        }
    }
    raw = RawPayload(
        content=json.dumps(payload).encode(),
        content_type="application/json",
        source_url="https://example.invalid",
        retrieved_at=datetime.now(UTC),
        label="^AXJO",
    )
    rows = [row for rec in adapter.parse(raw) for row in adapter.to_canonical(rec)]
    assert [(r.period_start, r.value) for r in rows] == [(date(2026, 1, 6), 8700.5)]


def test_yahoo_fails_loudly_on_an_error_payload() -> None:
    cfg = load_config(CONFIG_DIR / "yahoo_world_indices.yaml")
    adapter = YahooChartAdapter(cfg, {}, http(lambda _: httpx.Response(500)))
    raw = RawPayload(
        content=b'{"chart": {"result": null, "error": {"code": "Not Found"}}}',
        content_type="application/json",
        source_url="https://example.invalid",
        retrieved_at=datetime.now(UTC),
        label="^XXX",
    )
    with pytest.raises(ValueError, match="error"):
        list(adapter.parse(raw))


def test_yahoo_keeps_one_close_per_day_when_the_live_bar_repeats_it() -> None:
    """^NZ50 (UTC+13) returned the 2 Oct 2026 session twice: the daily bar at 21:00 UTC the day
    before and a live bar at 04:55 UTC; both are 2 Oct locally. One row, the later bar."""
    cfg = load_config(CONFIG_DIR / "yahoo_world_indices.yaml")
    adapter = YahooChartAdapter(cfg, {}, http(lambda _: httpx.Response(500)))
    stamps = [
        datetime(2026, 9, 30, 21, 0, tzinfo=UTC),
        datetime(2026, 10, 1, 21, 0, tzinfo=UTC),
        datetime(2026, 10, 2, 4, 55, 22, tzinfo=UTC),
    ]
    payload = {
        "chart": {
            "result": [
                {
                    "meta": {"symbol": "^NZ50", "gmtoffset": 46800},
                    "timestamp": [int(t.timestamp()) for t in stamps],
                    "indicators": {"quote": [{"close": [13600.0, 13680.49, 13680.5]}]},
                }
            ],
            "error": None,
        }
    }
    raw = RawPayload(
        content=json.dumps(payload).encode(),
        content_type="application/json",
        source_url="https://example.invalid",
        retrieved_at=datetime.now(UTC),
        label="^NZ50",
    )
    rows = [row for rec in adapter.parse(raw) for row in adapter.to_canonical(rec)]
    assert [(r.period_start, r.value) for r in rows] == [
        (date(2026, 10, 1), 13600.0),
        (date(2026, 10, 2), 13680.5),
    ]


async def test_jodi_reads_many_countries_from_one_download() -> None:
    body = (
        b"REF_AREA,TIME_PERIOD,ENERGY_PRODUCT,FLOW_BREAKDOWN,UNIT_MEASURE,OBS_VALUE,ASSESSMENT_CODE\n"
        b"SA,2025-12,CRUDEOIL,INDPROD,KTONS,42687.9694,1\n"
        b"JP,2025-12,CRUDEOIL,TOTIMPSB,KTONS,12441.0000,1\n"
        b"AE,2025-12,CRUDEOIL,INDPROD,CONVBBL,7596.0000,3\n"
        b"FR,2025-12,CRUDEOIL,INDPROD,KTONS,x,1\n"
        b"XX,2025-12,CRUDEOIL,INDPROD,KTONS,5.0,1\n"
    )
    cfg = load_config(CONFIG_DIR / "jodi_world_oil.yaml")
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=body)

    adapter = JodiPrimaryAdapter(cfg, {}, http(handler))
    rows = await rows_from(adapter, Window(start=date(2025, 1, 1), end=date(2025, 12, 31)))
    assert len(seen) == 1  # one file for every country
    got = {(r.source_series_key, r.period_start): r.value for r in rows}
    assert got == {
        ("SA.CRUDEOIL.INDPROD.KTONS", date(2025, 12, 1)): pytest.approx(42687.9694),
        ("JP.CRUDEOIL.TOTIMPSB.KTONS", date(2025, 12, 1)): 12441.0,
    }


def test_iso_codes_go_to_the_country_not_a_territory_sharing_them() -> None:
    from atlas_core.ontology.geography import iso_owners

    records = [
        {"ADM0_A3": "AUS", "ISO_A2_EH": "AU", "ISO_A3_EH": "AUS"},
        {"ADM0_A3": "ATC", "ISO_A2_EH": "AU", "ISO_A3_EH": "AUS"},  # Ashmore and Cartier Is.
        {"ADM0_A3": "CLP", "ISO_A2_EH": "FR", "ISO_A3_EH": "FRA"},  # Clipperton I. first
        {"ADM0_A3": "FRA", "ISO_A2_EH": "FR", "ISO_A3_EH": "FRA"},
        {"ADM0_A3": "KOS", "ISO_A2_EH": "XK", "ISO_A3_EH": "XKX"},  # no exact match: first
        {"ADM0_A3": "SOL", "ISO_A2_EH": "-99", "ISO_A3_EH": "-99"},
    ]
    assert iso_owners(records) == {"AU": "AUS", "FR": "FRA", "XK": "KOS"}


async def test_portwatch_pages_through_the_feature_service_and_rereads_recent_weeks() -> None:
    body = json.loads((FIXTURES / "portwatch_hormuz_malacca_2026-03.json").read_bytes())
    features = body["features"]
    pages = [
        {**body, "features": features[:7], "exceededTransferLimit": True},
        {**body, "features": features[7:]},
    ]
    cfg = load_config(CONFIG_DIR / "portwatch_chokepoints.yaml")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=pages[len(seen) - 1])

    adapter = PortWatchChokepointAdapter(cfg, {}, http(handler))
    rows = await rows_from(adapter, Window(start=date(2026, 3, 3), end=date(2026, 3, 3)))
    # Two pages, the second asked for from row 1,000; recent weeks are re-read (revisions).
    assert [r.url.params["resultOffset"] for r in seen] == ["0", "1000"]
    assert "date >= DATE '2026-01-20'" in seen[0].url.params["where"]
    assert "'chokepoint6'" in seen[0].url.params["where"]
    hormuz = {
        r.period_start: r.value for r in rows if r.source_series_key == "chokepoint6.n_tanker"
    }
    # The closure in the data: 36 tankers on 28 Feb 2026, 5 on 1 Mar, 1 on 2 Mar.
    assert hormuz[date(2026, 2, 28)] == 36
    assert hormuz[date(2026, 3, 1)] == 5
    assert hormuz[date(2026, 3, 2)] == 1
    cargo = [r for r in rows if r.source_series_key == "chokepoint6.capacity_tanker"]
    assert cargo[0].original_unit == "t"
    assert {r.source_series_key.split(".")[1] for r in rows} == {
        "n_tanker",
        "capacity_tanker",
        "n_total",
    }
    assert len(rows) == 12 * 3


def test_portwatch_fails_loudly_on_an_error_payload() -> None:
    cfg = load_config(CONFIG_DIR / "portwatch_chokepoints.yaml")
    adapter = PortWatchChokepointAdapter(cfg, {}, http(lambda _: httpx.Response(200)))
    payload = RawPayload(
        content=b'{"error": {"code": 400, "message": "Invalid query"}}',
        content_type="application/json",
        source_url="https://example.org",
        retrieved_at=datetime.now(UTC),
        label="rows 0-999",
    )
    with pytest.raises(ValueError, match="PortWatch returned an error"):
        list(adapter.parse(payload))


def test_chokepoints_file_is_consistent_with_the_portwatch_config() -> None:
    from atlas_core.ontology.chokepoints import read_chokepoints

    repo = Path(__file__).resolve().parents[2]
    data = read_chokepoints(repo / "data" / "routes" / "chokepoints.yaml")
    assert len(data.chokepoints) == 28
    hormuz = next(c for c in data.chokepoints if c.name == "Strait of Hormuz")
    assert hormuz.searoute == "ormuz"
    cfg = load_config(CONFIG_DIR / "portwatch_chokepoints.yaml")
    bound = {s.entity.value for s in cfg.series}
    assert bound == {c.portwatch for c in data.chokepoints}  # every series has its chokepoint


def test_every_share_price_series_has_its_company() -> None:
    from atlas_core.ontology.companies import read_companies

    repo = Path(__file__).resolve().parents[2]
    tickers = {
        c.ticker for c in read_companies(repo / "data" / "companies" / "companies.yaml").companies
    }
    cfg = load_config(CONFIG_DIR / "yahoo_energy_markets.yaml")
    bound = {s.entity.value for s in cfg.series if s.entity.scheme == "ticker"}
    assert len(bound) == 6
    assert bound <= tickers


async def test_eia_international_reads_monthly_rates_and_keeps_the_key_out() -> None:
    from atlas_core.pipelines.adapters.energy.eia_international import EiaInternationalAdapter

    body = (FIXTURES / "eia_international_irq_are_2026h1.json").read_bytes()
    cfg = load_config(CONFIG_DIR / "eia_world_crude_production.yaml")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=body)

    adapter = EiaInternationalAdapter(cfg, {"eia_api_key": "SECRET-KEY"}, http(handler))
    payloads = [
        p async for p in adapter.extract(Window(start=date(2026, 1, 1), end=date(2026, 6, 30)))
    ]
    # One request names every configured country; the key goes to EIA but into no stored URL.
    countries = seen[0].url.params.get_list("facets[countryRegionId][]")
    assert {"IRQ", "ARE", "RUS"} <= set(countries)
    assert seen[0].url.params["api_key"] == "SECRET-KEY"
    assert all("SECRET-KEY" not in p.source_url for p in payloads)
    rows = [r for p in payloads for rec in adapter.parse(p) for r in adapter.to_canonical(rec)]
    iraq = {r.period_start: r.value for r in rows if r.source_series_key == "IRQ.57.1.TBPD"}
    # Iraq's output in the 2026 Hormuz closure: 4,461 kb/d in February, 1,620 in March.
    assert iraq[date(2026, 2, 1)] == 4461
    assert iraq[date(2026, 3, 1)] == 1620
    march = next(r for r in rows if r.period_start == date(2026, 3, 1))
    assert march.period_end == date(2026, 3, 31)
    assert march.original_unit == "kbbl_d"


async def test_http_errors_never_carry_the_query_string() -> None:
    client = http(lambda _: httpx.Response(403), attempts=1)
    with pytest.raises(httpx.HTTPStatusError) as caught:
        await client.get("https://api.example.org/v2/data/", params={"api_key": "SECRET-KEY"})
    assert "SECRET-KEY" not in str(caught.value)
    assert "api.example.org/v2/data/" in str(caught.value)


def test_world_bank_fuel_prices_reads_national_rows_and_dates_months_on_the_first() -> None:
    from atlas_core.pipelines.adapters.commodities.world_bank_fuel import (
        WorldBankFuelPricesAdapter,
    )

    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Diesel USD"
    sheet.append(
        ["Diesel", "Country", "Country Code", "Original Units", "Converted Units", "Default MAP",
         datetime(2020, 12, 3), datetime(2022, 6, 1)]
    )  # fmt: skip
    sheet.append(["India - Delhi", "India", "IND", "INR/liter", "USD/litre", 1, 1.001, 1.148])
    sheet.append(["India - Mumbai", "India", "IND", "INR/liter", "USD/litre", 0, 1.05, 1.2])
    sheet.append(["Germany", "Germany", "DEU", "EUR/liter", "USD/litre", 1, 1.336, None])
    buf = io.BytesIO()
    book.save(buf)
    cfg = load_config(CONFIG_DIR / "world_bank_fuel_prices.yaml")
    adapter = WorldBankFuelPricesAdapter(cfg, {}, http(lambda _: httpx.Response(200)))
    payload = RawPayload(
        content=buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        source_url="https://example.org/Global_Fuel_Prices_Database.xlsx",
        retrieved_at=datetime.now(UTC),
        label="Global_Fuel_Prices_Database.xlsx",
    )
    rows = [r for rec in adapter.parse(payload) for r in adapter.to_canonical(rec)]
    india = {r.period_start: r.value for r in rows if r.source_series_key == "Diesel USD|IND"}
    assert india == {date(2020, 12, 1): 1.001, date(2022, 6, 1): 1.148}  # Delhi, not Mumbai
    germany = [r for r in rows if r.source_series_key == "Diesel USD|DEU"]
    assert [r.period_start for r in germany] == [date(2020, 12, 1)]  # a blank month is a gap
    assert germany[0].period_end == date(2020, 12, 31)


async def test_comtrade_sends_the_key_as_a_header_and_reads_flows_by_origin() -> None:
    from atlas_core.pipelines.adapters.macro.comtrade import ComtradeAdapter

    body = (FIXTURES / "comtrade_ind_crude_2026.json").read_bytes()
    cfg = load_config(CONFIG_DIR / "comtrade_crude_imports.yaml")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=body)

    adapter = ComtradeAdapter(cfg, {"comtrade_api_key": "SECRET-KEY"}, http(handler))
    payloads = [
        p async for p in adapter.extract(Window(start=date(2026, 1, 1), end=date(2026, 6, 30)))
    ]
    assert seen[0].headers["Ocp-Apim-Subscription-Key"] == "SECRET-KEY"
    assert "SECRET-KEY" not in str(seen[0].url)
    assert seen[0].url.params["includeDesc"] == "true"
    assert all("SECRET-KEY" not in p.source_url for p in payloads)
    rows = [r for p in payloads for rec in adapter.parse(p) for r in adapter.to_canonical(rec)]
    iraq = {r.period_start: r.value for r in rows if r.source_series_key == "IND<IRQ"}
    # India's Iraqi crude in the 2026 Hormuz closure: 3.78 Mt in February, 0.15 Mt in April.
    assert iraq[date(2026, 2, 1)] == pytest.approx(3.778e9, rel=1e-3)
    assert iraq[date(2026, 4, 1)] == pytest.approx(1.48e8, rel=1e-2)
    assert not any(r.source_series_key.endswith("<W00") for r in rows)  # world totals ignored


def test_comtrade_fails_loudly_when_iso_codes_are_missing() -> None:
    from atlas_core.pipelines.adapters.macro.comtrade import ComtradeAdapter

    cfg = load_config(CONFIG_DIR / "comtrade_crude_imports.yaml")
    adapter = ComtradeAdapter(cfg, {"comtrade_api_key": "k"}, http(lambda _: httpx.Response(200)))
    payload = RawPayload(
        content=b'{"data": [{"reporterISO": null, "partnerISO": null, "period": "202601"}]}',
        content_type="application/json",
        source_url="https://example.org",
        retrieved_at=datetime.now(UTC),
        label="2026",
    )
    with pytest.raises(ValueError, match="no ISO codes"):
        list(adapter.parse(payload))


async def test_gie_storage_sends_the_key_as_a_header_and_reads_each_field() -> None:
    from atlas_core.pipelines.adapters.energy.gie import GieAdapter

    body = (FIXTURES / "gie_agsi_de_2026-10.json").read_bytes()
    full = load_config(CONFIG_DIR / "gie_gas_storage.yaml")
    cfg = full.model_copy(
        update={"series": [s for s in full.series if s.source_key.startswith("DE.")]}
    )
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=body)

    adapter = GieAdapter(cfg, {"gie_api_key": "SECRET-KEY"}, http(handler))
    payloads = [
        p async for p in adapter.extract(Window(start=date(2026, 10, 1), end=date(2026, 10, 4)))
    ]
    assert seen[0].headers["x-key"] == "SECRET-KEY"
    assert "SECRET-KEY" not in str(seen[0].url)
    assert seen[0].url.params["country"] == "DE"
    rows = [r for p in payloads for rec in adapter.parse(p) for r in adapter.to_canonical(rec)]
    full_pct = {r.period_start: r.value for r in rows if r.source_series_key == "DE.full"}
    assert full_pct[date(2026, 10, 4)] == pytest.approx(59.04)  # Germany, 4 Oct 2026
    twh = [r for r in rows if r.source_series_key == "DE.gasInStorage"]
    assert twh[0].original_unit == "twh"


async def test_gfw_counts_distinct_ships_a_day_and_never_invents_later_zeros() -> None:
    from atlas_core.pipelines.adapters.shipping.gfw_presence import GfwPresenceAdapter

    full = load_config(CONFIG_DIR / "gfw_chokepoint_presence.yaml")
    cfg = full.model_copy(
        update={
            "series": [s for s in full.series if s.source_key.startswith("chokepoint6.")],
            "options": {"boxes": {"chokepoint6": full.options["boxes"]["chokepoint6"]}},
        }
    )
    rows = [
        # Two ships on 1 Sep (one seen in two cells), none on 2 Sep, one on 3 Sep; GFW has
        # nothing after 3 Sep yet.
        {"date": "2026-09-01", "vesselId": "a", "hours": 5.0},
        {"date": "2026-09-01", "vesselId": "a", "hours": 2.0},
        {"date": "2026-09-01", "vesselId": "b", "hours": 1.5},
        {"date": "2026-09-03", "vesselId": "b", "hours": 24.0},
    ]
    body = json.dumps({"entries": [{"public-global-presence:v4.0": rows}]}).encode()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=body)

    adapter = GfwPresenceAdapter(cfg, {"gfw_api_key": "SECRET-TOKEN"}, http(handler))
    payloads = [
        p
        async for p in adapter.extract(Window(start=None, end=date(2026, 9, 30)))
        if p.label.endswith("2026-09-30")
    ]
    assert seen[0].headers["Authorization"] == "Bearer SECRET-TOKEN"
    assert "SECRET-TOKEN" not in str(seen[0].url)
    assert seen[0].url.params["filters[0]"] == "vessel_type in ('cargo')"
    assert json.loads(seen[0].content)["geojson"]["type"] == "Polygon"
    out = [r for p in payloads for rec in adapter.parse(p) for r in adapter.to_canonical(rec)]
    ships = {r.period_start: r.value for r in out if r.source_series_key == "chokepoint6.vessels"}
    assert ships == {date(2026, 9, 1): 2, date(2026, 9, 2): 0, date(2026, 9, 3): 1}
    hours = {r.period_start: r.value for r in out if r.source_series_key.endswith("vessel_hours")}
    assert hours[date(2026, 9, 1)] == 8.5


async def test_gfw_refuses_to_run_without_a_token() -> None:
    from atlas_core.pipelines.adapters.shipping.gfw_presence import GfwPresenceAdapter

    cfg = load_config(CONFIG_DIR / "gfw_chokepoint_presence.yaml")
    adapter = GfwPresenceAdapter(cfg, {}, http(lambda r: httpx.Response(200)))
    with pytest.raises(ValueError, match="ATLAS_GFW_API_KEY"):
        _ = [p async for p in adapter.extract(Window(start=None, end=date(2026, 9, 30)))]


async def test_sec_keeps_calendar_years_skips_sign_errors_and_falls_back_for_revenue() -> None:
    from atlas_core.pipelines.adapters.companies.sec_facts import SecCompanyFactsAdapter

    full = load_config(CONFIG_DIR / "sec_fuel_costs.yaml")
    cik = full.series[0].source_key.split(".")[0]
    cfg = full.model_copy(
        update={"series": [s for s in full.series if s.source_key.startswith(cik)]}
    )

    def fact(val: float, frame: str | None) -> dict[str, object]:
        return {"val": val, "form": "10-K", **({"frame": frame} if frame else {})}

    body = {
        "facts": {
            "us-gaap": {
                "FuelCosts": {
                    "units": {
                        "USD": [
                            fact(11_400e6, "CY2025"),
                            fact(11_400e6, None),  # the same year in a later filing: no frame
                            fact(2_800e6, "CY2025Q3"),  # a quarter: not kept
                            fact(-2_690e6, "CY2016"),  # a sign error in the filing
                        ]
                    }
                },
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {"USD": [fact(59_070e6, "CY2025")]}
                },
            }
        }
    }
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=json.dumps(body).encode())

    adapter = SecCompanyFactsAdapter(cfg, {}, http(handler))
    payloads = [p async for p in adapter.extract(Window(start=None, end=date(2026, 10, 1)))]
    assert seen[0].url.path == f"/api/xbrl/companyfacts/CIK{cik}.json"
    rows = [r for p in payloads for rec in adapter.parse(p) for r in adapter.to_canonical(rec)]
    got = {(r.source_series_key.split(".")[1], r.period_start.year): r.value for r in rows}
    assert got == {("fuel_costs", 2025): 11_400.0, ("revenue", 2025): 59_070.0}
    assert {r.original_unit for r in rows} == {"usd_m"}


def test_ppac_export_duty_rows_keep_complete_rows_and_count_the_rest() -> None:
    from atlas_core.pipelines.adapters.energy.ppac_export_duty import rows

    page = (
        "<table><tr><th>Effective Date</th><th>Rs. /MT</th></tr>"
        "<tr><td>01.07.2022</td><td>5.00</td><td>1.00</td><td>6.00</td><td>12.00</td>"
        "<td>1.00</td><td>13.00</td><td>6.00</td><td>23,250.00</td></tr>"
        "<tr><td>01.12.2023</td><td>1.00</td><td>1.00</td><td>5,000.00</td></tr>"
        "<tr><td>11.04.2026</td><td>-</td><td>-</td><td>-</td><td>24.00</td><td>31.50</td>"
        "<td>55.50</td><td>42.00</td><td>-</td></tr>"
        "<tr><td>01.06.2026</td><td>1.50</td><td>-</td><td>1.50</td><td>13.50</td><td>-</td>"
        "<td>13.50</td><td>09.50</td></tr></table><p>Note: SAED</p>"
    )
    found, skipped = rows(page)
    assert skipped == 1  # the three-figure row is counted, not guessed
    assert [(d.isoformat(), f["diesel"], f["atf"]) for d, f in found] == [
        ("2022-07-01", 13.0, 6.0),
        ("2026-04-11", 55.5, 42.0),
        ("2026-06-01", 13.5, 9.5),
    ]


def test_ppac_export_duty_refuses_a_changed_page() -> None:
    from atlas_core.pipelines.adapters.energy.ppac_export_duty import rows

    with pytest.raises(ValueError, match="layout changed"):
        rows("<html>maintenance</html>")


def test_ei_statistical_review_reads_the_first_column_per_year_and_skips_gaps() -> None:
    from atlas_core.pipelines.adapters.energy.ei_statistical_review import (
        EiStatisticalReviewAdapter,
    )

    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Oil refinery - capacity"
    sheet.append(["Oil: Refining Capacity", "Contents"])
    # The last 2025 column is the growth rate EI prints beside the year: not a value.
    sheet.append(["Thousand barrels daily*", 2023, 2024, 2025, 2025, "2015-25"])
    sheet.append([])
    sheet.append(["India", 5085.4, 5171.6, 4924.1, -0.048, 0.01])
    sheet.append(["Curacao", 320, "n/a", 0, None, None])  # closed: zero is a value, n/a a gap
    sheet.append(["Total World", 103050, 104033, 103756, 0, 0])
    buf = io.BytesIO()
    book.save(buf)
    cfg = load_config(CONFIG_DIR / "ei_refining_capacity.yaml")
    adapter = EiStatisticalReviewAdapter(cfg, {}, http(lambda _: httpx.Response(200)))
    payload = RawPayload(
        content=buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        source_url="https://www.energyinst.org/statistical-review/resources-and-data-downloads",
        retrieved_at=datetime.now(UTC),
        label="EI-Stats-Review-ALL-data-2026.xlsx",
    )
    rows = [r for rec in adapter.parse(payload) for r in adapter.to_canonical(rec)]
    india = {r.period_start.year: r.value for r in rows if r.source_series_key.endswith("|India")}
    assert india == {2023: 5085.4, 2024: 5171.6, 2025: 4924.1}
    curacao = {r.period_start.year: r.value for r in rows if "Curacao" in r.source_series_key}
    assert curacao == {2023: 320, 2025: 0}
    assert not [r for r in rows if "Total World" in r.source_series_key]  # not configured


async def test_bea_reads_state_gdp_and_keeps_the_key_out_of_the_stored_url() -> None:
    # Built in BEA's documented GetData layout (BEAAPI.Results.Data), because the API answered
    # 504 when ATLAS first called it (2026-10-11); replace with a recording once it answers.
    from atlas_core.pipelines.adapters.macro.bea_regional import URL, BeaRegionalAdapter

    body = json.dumps(
        {
            "BEAAPI": {
                "Results": {
                    "Data": [
                        {"GeoFips": "47000", "GeoName": "Tennessee", "TimePeriod": "2024",
                         "DataValue": "547,013.4"},
                        {"GeoFips": "48000", "GeoName": "Texas", "TimePeriod": "2024",
                         "DataValue": "(NA)"},
                        {"GeoFips": "99000", "GeoName": "Not configured", "TimePeriod": "2024",
                         "DataValue": "1"},
                    ]
                }
            }
        }
    ).encode()  # fmt: skip
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, content=body)

    cfg = load_config(CONFIG_DIR / "bea_state_gdp.yaml")
    adapter = BeaRegionalAdapter(cfg, {"bea_api_key": "test-key"}, http(handler))
    rows = await rows_from(adapter, Window(start=date(2024, 1, 1), end=date(2024, 12, 31)))
    assert [(r.source_series_key, r.value) for r in rows] == [("47000", 547013.4)]
    assert rows[0].period_start == date(2024, 1, 1)
    assert "UserID=test-key" in seen[0]  # sent to BEA...
    payloads = [
        p async for p in adapter.extract(Window(start=date(2024, 1, 1), end=date(2024, 12, 31)))
    ]
    assert payloads[0].source_url == URL  # ...but never stored


def test_bea_errors_are_refused_not_read_as_empty() -> None:
    from atlas_core.pipelines.adapters.macro.bea_regional import BeaRegionalAdapter

    adapter = BeaRegionalAdapter(load_config(CONFIG_DIR / "bea_state_gdp.yaml"), {})
    bad = RawPayload(
        content=json.dumps({"BEAAPI": {"Results": {"Error": {"APIErrorCode": "3"}}}}).encode(),
        content_type="application/json",
        source_url="https://apps.bea.gov/api/data",
        retrieved_at=datetime.now(UTC),
        label="x",
    )
    with pytest.raises(ValueError, match="BEA returned an error"):
        list(adapter.parse(bad))


async def test_faostat_bulk_keeps_one_item_and_element_by_m49() -> None:
    # A zip in FAOSTAT's bulk layout (Normalized CSV, latin-1, M49 with a leading quote).
    import csv
    import zipfile

    from atlas_core.pipelines.adapters.commodities.faostat_bulk import FaostatBulkAdapter

    header = ["Area Code", "Area Code (M49)", "Area", "Item Code", "Item", "Element Code",
              "Element", "Year Code", "Year", "Unit", "Value", "Flag", "Note"]  # fmt: skip
    rows = [  # India's nitrogen use; the same row for production and phosphate; the world
        ["100", "'356", "India", "3102", "N", "5157", "Agricultural Use", "2024", "2024", "t",
         "20456370.0", "A", ""],
        ["100", "'356", "India", "3102", "N", "5510", "Production", "2024", "2024", "t", "1.0",
         "A", ""],
        ["100", "'356", "India", "3103", "P", "5157", "Agricultural Use", "2024", "2024", "t",
         "2.0", "A", ""],
        ["5000", "'001", "World", "3102", "N", "5157", "Agricultural Use", "2024", "2024", "t",
         "3.0", "A", ""],
    ]  # fmt: skip
    text = io.StringIO()
    csv.writer(text).writerows([header, *rows])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Inputs_FertilizersNutrient_E_All_Data_(Normalized).csv", text.getvalue())
    body = buf.getvalue()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=body)

    cfg = load_config(CONFIG_DIR / "fao_nitrogen_use.yaml")
    adapter = FaostatBulkAdapter(cfg, {}, http(handler))
    got = await rows_from(adapter, Window(start=date(2024, 1, 1), end=date(2024, 12, 31)))
    assert [(r.source_series_key, r.value) for r in got] == [("356", 20456370.0)]
