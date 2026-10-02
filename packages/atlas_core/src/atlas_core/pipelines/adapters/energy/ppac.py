# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Petroleum Planning & Analysis Cell (PPAC, Government of India), monthly tables.

PPAC's public pages fill their tables from JSON endpoints (`AjaxController/<name>`), one
financial year (April to March) per form POST. Each table row is a product, flow or
refinery with twelve month columns. A config's `source_key` is the row title normalised
(lower case, footnote markers dropped), prefixed by its section where a table repeats titles
("import/lpg" vs "export/lpg"). Renamed rows (BORL-BINA became BPCL-BINA) are mapped with
`options.aliases`. Every month cell is its own record, so one bad cell quarantines alone.

The endpoints return an empty body when PPAC is busy; that is retried after a pause and
then fails the run rather than publishing a partial year.
"""

from __future__ import annotations

import calendar
import json
import re
from collections.abc import AsyncIterator, Iterator
from datetime import date, datetime
from typing import Any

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

BASE = "https://ppac.gov.in/AjaxController/"
MONTHS = (
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
    "january",
    "february",
    "march",
)
_TAGS = re.compile(r"<[^>]+>")
_MARKERS = " \t*^@!$#%&,"
_FY_ROW = re.compile(r"^\d{4}-\d{2}$")
_NUMBER = re.compile(r"(-?\d+(?:\.\d+)?)\s*(\*|p|\(p\))?", re.IGNORECASE)


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    endpoint: str
    page_id: int
    report_by: int
    first_fy: int  # the calendar year the first financial year starts in
    sections: dict[str, str] = {}  # normalised header title -> key prefix
    top_level: list[str] = []  # titles that end a section (keyed without a prefix)
    fy_row_key: str | None = None  # key for a row titled with the financial year ("2025-26")
    aliases: dict[str, str] = {}  # old normalised key -> current key
    # The Indian basket's current month is an average "till date"; keep only ended months.
    drop_unfinished_month: bool = False
    empty_body_retries: int = 3
    empty_body_pause: float = 5.0


def normalise(title: str) -> str:
    text = re.sub(r"\s+", " ", _TAGS.sub("", title)).strip(_MARKERS).lower()
    return text.strip(_MARKERS)


def fy_label(start_year: int) -> str:
    return f"{start_year}-{start_year + 1}"


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _fy_start(day: date) -> int:
    return day.year if day.month >= 4 else day.year - 1


class PpacTableAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="Petroleum Planning & Analysis Cell, Ministry of Petroleum and Natural Gas",
            licence_id=self.config.licence,
            attribution="Source: Petroleum Planning & Analysis Cell (PPAC), Government of India",
            cadence="monthly",
            geography=["IN"],
            homepage_url="https://ppac.gov.in/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="financial_year", type="str"),
                FieldSpec(name="month", type="str"),
                FieldSpec(name="value", type="str"),
                FieldSpec(name="title", type="str"),
                FieldSpec(name="mislabelled", type="str", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        opts = self.options
        first = max(opts.first_fy, _fy_start(window.start) if window.start else opts.first_fy)
        for year in range(first, _fy_start(window.end) + 1):
            form = {
                "financialYear": fy_label(year),
                "reportBy": str(opts.report_by),
                "pageId": str(opts.page_id),
            }
            content = await self._fetch(BASE + opts.endpoint, form)
            yield RawPayload(
                content=content,
                content_type="application/json",
                # A form POST, not a link anyone can open: recorded as such.
                source_url=f"{BASE}{opts.endpoint} (POST "
                + ", ".join(f"{k}={v}" for k, v in form.items())
                + ")",
                retrieved_at=datetime.now().astimezone(),
                label=f"PPAC {self.config.name} FY {fy_label(year)}",
            )

    async def _fetch(self, url: str, form: dict[str, str]) -> bytes:
        opts = self.options
        for attempt in range(opts.empty_body_retries + 1):
            response = await self.http.post(url, data=form)
            try:
                json.loads(response.content)
            except ValueError:
                if attempt == opts.empty_body_retries:
                    break
                await self.http.pause(opts.empty_body_pause * (attempt + 1))
            else:
                return response.content
        raise RuntimeError(
            f"PPAC returned no table for {form['financialYear']} after "
            f"{opts.empty_body_retries + 1} attempts"
        )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        opts = self.options
        wanted = {s.source_key for s in self.config.series}
        fy = re.search(r"financialYear=(\d{4})-", payload.source_url)
        if fy is None:
            raise ValueError(f"no financial year in {payload.source_url}")
        start_year = int(fy.group(1))
        today = payload.retrieved_at.date()
        result: Any = json.loads(payload.content).get("result") or []
        rows = result.items() if isinstance(result, dict) else enumerate(result)
        section = ""
        for index, row in rows:
            title = normalise(str(row.get("title") or ""))
            if title in opts.sections:
                section = opts.sections[title]
                continue
            if title in opts.top_level:
                section = ""
            mislabelled = ""
            if opts.fy_row_key and _FY_ROW.match(title):
                key = opts.fy_row_key
                # PPAC has served another year's row for a request (FY 2022-23 returned a row
                # labelled 2023-24); those cells are quarantined, never shifted a year.
                if title != f"{start_year}-{(start_year + 1) % 100:02d}":
                    mislabelled = title
            else:
                key = f"{section}/{title}" if section else title
            key = opts.aliases.get(key, key)
            if key not in wanted:
                continue
            for offset, month in enumerate(MONTHS):
                year = start_year if offset < 9 else start_year + 1
                number = offset + 4 if offset < 9 else offset - 8
                if opts.drop_unfinished_month and today <= _month_end(year, number):
                    continue
                cell = _TAGS.sub("", str(row.get(month) if row.get(month) is not None else ""))
                cell = cell.replace(",", "").strip()
                if not cell:
                    continue
                yield RawRecord(
                    data={
                        "series": key,
                        "financial_year": fy_label(start_year),
                        "month": month,
                        "year": year,
                        "value": cell,
                        "title": row.get("title"),
                        "mislabelled": mislabelled,
                    },
                    locator=f"result[{index}].{month}",
                )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        if record.data.get("mislabelled"):
            raise ValueError(
                f"row labelled {record.data['mislabelled']} was served for financial year "
                f"{record.data['financial_year']}"
            )
        match = _NUMBER.fullmatch(record.data["value"])
        if match is None:
            raise ValueError(f"not a number: {record.data['value']!r}")
        year = int(record.data["year"])
        month = MONTHS.index(record.data["month"])
        month = month + 4 if month < 9 else month - 8
        mapping = self.config.mapping(record.data["series"])
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=date(year, month, 1),
            period_end=_month_end(year, month),
            value=float(match.group(1)),
            original_unit=mapping.original_unit if mapping else "unknown",
            attributes={
                "financial_year": record.data["financial_year"],
                "provisional": match.group(2) is not None,
            },
        )
