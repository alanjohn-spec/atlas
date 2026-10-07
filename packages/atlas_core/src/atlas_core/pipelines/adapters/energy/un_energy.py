# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""UN Energy Statistics Database through UNdata's SDMX service (dataflow DF_UNDATA_ENERGY):
yearly use of each oil product by sector, for every country (free to copy and redistribute with
UNdata cited).

A config's `source_key` is "AREA.COMMODITY.TRANSACTION" in UN codes: AREA is the UN M49 code,
COMMODITY e.g. 4670 (gas oil/diesel), TRANSACTION e.g. 1221 (consumption by road), 1232F (by
fishing) or NA (final consumption). One request per commodity covers every area and the
transactions configured for it. Quantities must be thousand metric tons (unit TN, multiplier 3):
anything else stops the run rather than being mixed in. How completely a country splits its use
by sector varies a great deal; the consumer template shows the unspecified share beside it."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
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

BASE = "https://data.un.org/ws/rest/data/DF_UNDATA_ENERGY/"
CSV = "application/vnd.sdmx.data+csv;version=1.0.0"


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    first_year: int = 2015


class UnEnergyAdapter(HttpAdapter):
    @property
    def options(self) -> Options:
        return Options.model_validate(self.config.options)

    def _by_commodity(self) -> dict[str, list[str]]:
        found: dict[str, set[str]] = defaultdict(set)
        for s in self.config.series:
            _, commodity, transaction = s.source_key.split(".")
            found[commodity].add(transaction)
        return {c: sorted(t) for c, t in sorted(found.items())}

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="United Nations Statistics Division",
            licence_id=self.config.licence,
            attribution="Source: UNdata, UN Energy Statistics Database",
            cadence=self.config.cadence,
            geography=sorted({s.source_key.split(".")[0] for s in self.config.series}),
            homepage_url="https://unstats.un.org/unsd/energystats/",
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="year", type="number"),
                FieldSpec(name="value", type="number", required=False),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        for commodity, transactions in self._by_commodity().items():
            url = f"{BASE}A..{commodity}.{'+'.join(transactions)}/all"
            response = await self.http.get(
                url,
                params={"startPeriod": str(self.options.first_year)},
                headers={"Accept": CSV},
            )
            yield RawPayload(
                content=response.content,
                content_type="text/csv",
                source_url=url,
                retrieved_at=datetime.now().astimezone(),
                label=f"commodity {commodity}",
            )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        text = payload.content.decode("utf-8-sig")
        if text.strip() == "NoRecordsFound":
            return
        for line, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
            if (row["UNIT_MEASURE"], row["UNIT_MULT"]) != ("TN", "3"):
                raise ValueError(
                    f"line {line}: unit {row['UNIT_MEASURE']} x10^{row['UNIT_MULT']}, "
                    "not thousand metric tons"
                )
            try:
                value: float | None = float(row["OBS_VALUE"])
            except ValueError:
                value = None
            yield RawRecord(
                data={
                    "series": f"{row['REF_AREA']}.{row['COMMODITY']}.{row['TRANSACTION']}",
                    "year": int(row["TIME_PERIOD"]),
                    "value": value,
                },
                locator=f"{payload.label} line {line}",
            )

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        mapping = self.config.mapping(record.data["series"])
        if mapping is None or record.data["value"] is None:
            return
        year = int(record.data["year"])
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=date(year, 1, 1),
            period_end=date(year, 12, 31),
            value=float(record.data["value"]),
            original_unit=mapping.original_unit,
        )
