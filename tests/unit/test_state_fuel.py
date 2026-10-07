# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""State fuel users (offline): the extra crude cost, and the two state sources' parsing."""

from __future__ import annotations

import io
import json
from datetime import UTC, date, datetime

import httpx
import openpyxl

from atlas_core.causal.state_fuel import bill
from atlas_core.pipelines.adapters.energy.eia_seds import EiaSedsAdapter
from atlas_core.pipelines.adapters.energy.ppac_state import PpacStateSalesAdapter
from atlas_core.pipelines.framework.contracts import RawPayload
from atlas_core.pipelines.framework.dataset_config import CONFIG_DIR, load_config
from atlas_core.pipelines.framework.http import SourceHttp


def _http() -> SourceHttp:
    return SourceHttp(
        client=httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200)))
    )


def test_extra_bill_is_a_months_barrels_times_brent_times_the_rise() -> None:
    # Tennessee 2024: 136.45 million barrels; Brent $70.89; +54% to +112%.
    assert bill(136.45, 70.89, (54.0, 112.0)) == [435.3, 902.8]
    assert bill(0, 70.89, (54.0, 112.0)) == [0.0, 0.0]


def test_seds_rows_become_yearly_values_by_state_and_series() -> None:
    cfg = load_config(CONFIG_DIR / "eia_seds_state_petroleum.yaml")
    adapter = EiaSedsAdapter(cfg, {}, _http())
    body = {"response": {"total": 2, "data": [
        {"period": "2024", "stateId": "TN", "seriesId": "PAACP", "value": "121502"},
        {"period": "2024", "stateId": "TN", "seriesId": "PARCP", "value": None},
    ]}}  # fmt: skip
    payload = RawPayload(
        content=json.dumps(body).encode(),
        content_type="application/json",
        source_url="https://api.eia.gov/v2/seds/data/",
        retrieved_at=datetime.now(UTC),
        label="rows 0-4999",
    )
    rows = [r for rec in adapter.parse(payload) for r in adapter.to_canonical(rec)]
    assert [(r.source_series_key, r.period_start, r.value) for r in rows] == [
        ("TN.PAACP", date(2024, 1, 1), 121502.0)
    ]  # a missing value is a gap


def test_ppac_state_sales_are_dated_by_financial_year_and_totals_are_not_states() -> None:
    book = openpyxl.Workbook()
    first = book.active
    assert first is not None
    for title in ("PT_Cons_Statewise", "PT_Cons_Statewise MS", "PT_Cons_Statewise HSD"):
        sheet = first if title == "PT_Cons_Statewise" else book.create_sheet(title)
        sheet.title = title
        sheet.append(["(`000 Metric Tonnes)"])
        sheet.append(["STATE/UT", "2024-25", "2025-26"])
        sheet.append(["REGION - SOUTH"])
        sheet.append(["KERALA", 7000.5, 7260.0])
        sheet.append(["LADAKH", None, 210.0])
        sheet.append(["Region Total", 9000, 9500])
    buf = io.BytesIO()
    book.save(buf)
    cfg = load_config(CONFIG_DIR / "ppac_state_sales.yaml")
    adapter = PpacStateSalesAdapter(cfg, {}, _http())
    payload = RawPayload(
        content=buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        source_url="https://ppac.gov.in/uploads/page-images/x_Statewise_Sales.xlsx",
        retrieved_at=datetime.now(UTC),
        label="x_Statewise_Sales.xlsx",
    )
    rows = [r for rec in adapter.parse(payload) for r in adapter.to_canonical(rec)]
    kerala = {
        (r.period_start, r.period_end): r.value for r in rows if r.source_series_key == "hsd|KERALA"
    }
    assert kerala == {
        (date(2024, 4, 1), date(2025, 3, 31)): 7000.5,
        (date(2025, 4, 1), date(2026, 3, 31)): 7260.0,
    }
    ladakh = [r for r in rows if r.source_series_key == "all|LADAKH"]
    assert [r.period_start.year for r in ladakh] == [2025]  # a blank year is a gap
    assert not [r for r in rows if "Region Total" in r.source_series_key]
