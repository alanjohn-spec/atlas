# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Synthetic DEMO series with planted anomalies and planted co-movements.

Every value is a pure function of (series key, period), seeded deterministically, so a
period never changes between runs: re-running is an honest no-op, and later slices can be
tested against known truth ("the anomaly planted in week X must be found"; "B was built to
follow A with a one-period lag"). All output is labelled DEMO by its source.

Two models:
- `level`: base + trend + annual seasonality + noise (+ beta x a leader's noise, lagged).
- `random_walk`: log price follows a walk whose daily returns may load on a leader's
  lagged returns, which is how real benchmark pairs co-move.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import AsyncIterator, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas_core.pipelines.framework.contracts import (
    CanonicalRow,
    FieldSpec,
    RawPayload,
    RawRecord,
    RawSchema,
    SourceDescription,
    Window,
)
from atlas_core.pipelines.framework.dataset_config import DatasetConfig


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Anomaly(_Strict):
    period: date
    add: float = 0.0  # level model: added on that period only
    pct: float = 0.0  # random walk: one-period jump, e.g. 0.25 = +25%


class Follows(_Strict):
    series: str
    lag_periods: int = Field(ge=0)
    beta: float


class SeriesSpec(_Strict):
    model: Literal["level", "random_walk"]
    base: float
    noise: float = Field(ge=0, description="level: SD of noise; random_walk: SD of log return")
    trend_per_year: float = 0.0
    seasonal_amplitude: float = 0.0
    floor: float | None = None
    ceiling: float | None = None
    anomalies: list[Anomaly] = Field(default_factory=list)
    follows: Follows | None = None
    decimals: int = 2


class Options(_Strict):
    start: date
    series: dict[str, SeriesSpec]


def periods(frequency: str, start: date, end: date) -> list[tuple[date, date]]:
    """(period_start, period_end) pairs. Daily = business days; weekly = Saturday..Friday
    (EIA's week ending Friday); monthly = calendar months."""
    out: list[tuple[date, date]] = []
    if frequency == "daily":
        d = start
        while d <= end:
            if d.weekday() < 5:
                out.append((d, d))
            d += timedelta(days=1)
    elif frequency == "weekly":
        friday = start + timedelta(days=(4 - start.weekday()) % 7)
        while friday <= end:
            out.append((friday - timedelta(days=6), friday))
            friday += timedelta(days=7)
    elif frequency == "monthly":
        d = start.replace(day=1)
        while d <= end:
            nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
            if nxt - timedelta(days=1) <= end:
                out.append((d, nxt - timedelta(days=1)))
            d = nxt
    else:
        raise ValueError(f"demo adapter does not generate {frequency} data")
    return out


def _shock(key: str, period: date) -> float:
    seed = int.from_bytes(
        hashlib.sha256(f"{key}|{period.isoformat()}".encode()).digest()[:8], "big"
    )
    return random.Random(seed).gauss(0.0, 1.0)  # noqa: S311 - demo data, not security


def generate(
    options: Options, frequency: str, end: date
) -> dict[str, list[tuple[date, date, float]]]:
    """All values from options.start to end, for every series."""
    grid = periods(frequency, options.start, end)
    shocks = {key: [_shock(key, p[0]) for p in grid] for key in options.series}
    out: dict[str, list[tuple[date, date, float]]] = {}
    per_year = {"daily": 260.0, "weekly": 52.0, "monthly": 12.0}[frequency]
    for key, spec in options.series.items():
        z = list(shocks[key])
        if spec.follows is not None:
            lead = shocks[spec.follows.series]
            lag = spec.follows.lag_periods
            z = [
                (zi + spec.follows.beta * lead[i - lag]) / math.sqrt(1 + spec.follows.beta**2)
                if i >= lag
                else zi
                for i, zi in enumerate(z)
            ]
        jumps = {a.period: a for a in spec.anomalies}
        values: list[tuple[date, date, float]] = []
        log_level = math.log(spec.base) if spec.model == "random_walk" else 0.0
        for i, (p_start, p_end) in enumerate(grid):
            years = i / per_year
            if spec.model == "random_walk":
                log_level += spec.noise * z[i]
                value = math.exp(log_level)
                anomaly = _anomaly_for(jumps, p_start, p_end)
                if anomaly:
                    value *= 1 + anomaly.pct
            else:
                season = spec.seasonal_amplitude * math.sin(
                    2 * math.pi * p_start.timetuple().tm_yday / 365.25
                )
                value = spec.base + spec.trend_per_year * years + season + spec.noise * z[i]
                anomaly = _anomaly_for(jumps, p_start, p_end)
                if anomaly:
                    value += anomaly.add
            if spec.floor is not None:
                value = max(spec.floor, value)
            if spec.ceiling is not None:
                value = min(spec.ceiling, value)
            values.append((p_start, p_end, round(value, spec.decimals)))
        out[key] = values
    return out


def _anomaly_for(jumps: Mapping[date, Anomaly], p_start: date, p_end: date) -> Anomaly | None:
    return next((a for d, a in jumps.items() if p_start <= d <= p_end), None)


class SyntheticAdapter:
    """Configured entirely by the dataset YAML's `options` block."""

    def __init__(self, config: DatasetConfig, secrets: Mapping[str, str]) -> None:
        self.config = config
        self.options = Options.model_validate(config.options)
        unknown = set(self.options.series) - {s.source_key for s in config.series}
        if unknown:
            raise ValueError(
                f"demo options define series not mapped in the config: {sorted(unknown)}"
            )

    def describe(self) -> SourceDescription:
        return SourceDescription(
            source_id=self.config.source,
            dataset_name=self.config.name,
            publisher="ATLAS",
            licence_id=self.config.licence,
            attribution="DEMO data — illustrative, not for analysis",
            cadence=self.config.cadence,
            geography=[self.config.country] if self.config.country else [],
        )

    def schema(self) -> RawSchema:
        return RawSchema(
            fields=[
                FieldSpec(name="series", type="str"),
                FieldSpec(name="period", type="date"),
                FieldSpec(name="period_end", type="date"),
                FieldSpec(name="value", type="number"),
            ]
        )

    async def extract(self, window: Window) -> AsyncIterator[RawPayload]:
        data = generate(self.options, self.config.frequency, window.end)
        start = window.start or self.options.start
        for key, values in data.items():
            points = [
                {"period": p.isoformat(), "period_end": e.isoformat(), "value": v}
                for p, e, v in values
                if p >= start
            ]
            body = {"series": key, "frequency": self.config.frequency, "points": points}
            yield RawPayload(
                content=json.dumps(body, sort_keys=True).encode(),
                content_type="application/json",
                source_url=f"demo://{self.config.id}/{key}",
                retrieved_at=datetime.now(UTC),
                label=key,
            )

    def parse(self, payload: RawPayload) -> Iterator[RawRecord]:
        body = json.loads(payload.content)
        for i, point in enumerate(body["points"]):
            yield RawRecord(data={"series": body["series"], **point}, locator=f"points[{i}]")

    def to_canonical(self, record: RawRecord) -> Iterator[CanonicalRow]:
        mapping = self.config.mapping(record.data["series"])
        yield CanonicalRow(
            source_series_key=record.data["series"],
            period_start=date.fromisoformat(record.data["period"]),
            period_end=date.fromisoformat(record.data["period_end"]),
            value=record.data["value"],
            original_unit=mapping.original_unit if mapping else "unknown",
        )
