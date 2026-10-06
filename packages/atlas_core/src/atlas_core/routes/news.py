# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""GDELT news watches (causation-map plan, increment E18).

Each watch is a point and a radius around a chokepoint, port or producing region. Every day ATLAS
reads GDELT 2.0's 96 fifteen-minute event files and counts, per watch, the news-article mentions
of conflict events (threats, force posture, coercion, assaults, fighting, mass violence) geocoded
inside the radius. Counting is deterministic and the files are plain downloads: GDELT's search
API throttles hard and is not used.

A spike is a run of days whose mentions, as a share of all mentions that day (so a busy news day
everywhere is not a spike), reach SPIKE times the median share over the BASELINE days before it.
That baseline is frozen when the spike starts, so a long crisis cannot drag its own "normal" up.
The spike ends when the share falls below CALM times it, or the mentions below the MIN_MENTIONS a
spike needs (a near-silent place's normal is tiny, so the share alone would never end it). A
spike is only an alert: the operator confirms it as an event or dismisses it. GDELT geocodes
from text and makes mistakes, which is why a person decides."""

from __future__ import annotations

import asyncio
import io
import math
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Literal

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, Field

WATCHES_FILE = Path(__file__).resolve().parents[5] / "data" / "events" / "watches.yaml"
FILE_URL = "https://data.gdeltproject.org/gdeltv2/{stamp}.export.CSV.zip"
FILES_A_DAY = 96
CONFLICT_ROOTS = frozenset({"13", "15", "17", "18", "19", "20"})
# ActionGeo_Type 1 is a country centroid ("Iran"), too coarse for a radius; 2-5 are places.
PLACE_TYPES = frozenset({"2", "3", "4", "5"})
ALL = "_all"  # the row that holds every mention that day, the denominator of a share

RECENT = 3  # days averaged to decide if today is a spike
BASELINE = 28  # days before that window whose median share is "normal"
SPIKE = 3.0
CALM = 2.0
MIN_MENTIONS = 20.0  # a day's mean mentions below this is never a spike, whatever the ratio
TOP_URLS = 5

# GDELT 2.0 event file columns (0-based).
ROOT, ARTICLES, GEO_TYPE, LAT, LON, URL = 28, 33, 51, 56, 57, 60


class Watch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    name: str
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    radius_km: float = Field(gt=0, le=1000)
    places: list[str] = Field(min_length=1)
    event_type: Literal["chokepoint_disruption", "supply_disruption"]


class WatchesFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    watches: list[Watch]


def read_watches(path: Path = WATCHES_FILE) -> list[Watch]:
    parsed = WatchesFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    keys = [w.key for w in parsed.watches]
    if len(set(keys)) != len(keys):
        raise ValueError("watch keys must be unique")
    for w in parsed.watches:
        bad = [p for p in w.places if not p.startswith(("portwatch:", "country:"))]
        if bad:
            raise ValueError(f"{w.key}: places must be portwatch:<id> or country:<ISO2>: {bad}")
    return parsed.watches


def km_between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


@dataclass
class Tally:
    events: int = 0
    mentions: int = 0
    urls: dict[str, int] = field(default_factory=dict)

    def add(self, mentions: int, url: str) -> None:
        self.events += 1
        self.mentions += mentions
        if url:
            self.urls[url] = max(self.urls.get(url, 0), mentions)

    def merge(self, other: Tally) -> None:
        self.events += other.events
        self.mentions += other.mentions
        for url, n in other.urls.items():
            self.urls[url] = max(self.urls.get(url, 0), n)

    def top_urls(self) -> list[str]:
        return [u for u, _ in sorted(self.urls.items(), key=lambda kv: -kv[1])[:TOP_URLS]]


def count_lines(lines: list[str], watches: list[Watch]) -> dict[str, Tally]:
    """Tally one file: every row's mentions under ALL, conflict rows near a watch under it."""
    out = {w.key: Tally() for w in watches}
    out[ALL] = Tally()
    # A cheap box first (a degree of latitude is ~111 km), the great-circle distance second.
    boxes = [
        (w, w.radius_km / 111.0, w.radius_km / (111.0 * max(math.cos(math.radians(w.lat)), 0.05)))
        for w in watches
    ]
    for line in lines:
        cols = line.rstrip("\n").split("\t")
        if len(cols) <= URL:
            continue
        try:
            mentions = int(cols[ARTICLES] or 0)
        except ValueError:
            continue
        out[ALL].mentions += mentions
        out[ALL].events += 1
        if cols[ROOT] not in CONFLICT_ROOTS or cols[GEO_TYPE] not in PLACE_TYPES:
            continue
        try:
            lat, lon = float(cols[LAT]), float(cols[LON])
        except ValueError:
            continue
        for w, dlat, dlon in boxes:
            if abs(lat - w.lat) > dlat or abs(lon - w.lon) > dlon:
                continue
            if km_between(lat, lon, w.lat, w.lon) <= w.radius_km:
                out[w.key].add(mentions, cols[URL])
    return out


def stamps(day: date) -> list[str]:
    start = datetime(day.year, day.month, day.day)
    return [
        (start + timedelta(minutes=15 * i)).strftime("%Y%m%d%H%M%S") for i in range(FILES_A_DAY)
    ]


async def fetch_day(
    client: httpx.AsyncClient, day: date, watches: list[Watch], *, parallel: int = 8
) -> tuple[dict[str, Tally], int]:
    """The day's tallies and how many of its 96 files GDELT has (it skips a few). Any error other
    than a missing file raises, so a half-read day is never stored."""
    gate = asyncio.Semaphore(parallel)

    async def one(stamp: str) -> dict[str, Tally] | None:
        async with gate:
            response = await client.get(FILE_URL.format(stamp=stamp), timeout=60)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(response.content)) as z:
            text = z.read(z.namelist()[0]).decode("utf-8", errors="replace")
        return count_lines(text.splitlines(), watches)

    parts = await asyncio.gather(*(one(s) for s in stamps(day)))
    total = {w.key: Tally() for w in watches}
    total[ALL] = Tally()
    found = 0
    for part in parts:
        if part is None:
            continue
        found += 1
        for key, tally in part.items():
            total[key].merge(tally)
    return total, found


class Spell(BaseModel):
    model_config = ConfigDict(frozen=True)
    starts_on: date
    ended_on: date | None  # None: still going on the last day
    peak_on: date
    recent_mentions: float  # mean mentions a day over the RECENT days to the peak
    normal_mentions: float  # the frozen normal share, in mentions a day at the peak's volume
    ratio: float


def spells(days: list[tuple[date, int, int]]) -> list[Spell]:
    """Spikes in (day, watch mentions, all mentions) rows, oldest first. Windows with a missing
    day or no mentions at all are skipped rather than guessed, and end a spike in progress."""
    by_day = {d: (m, a) for d, m, a in days}
    if not by_day:
        return []
    first, last = min(by_day), max(by_day)
    span = [first + timedelta(days=i) for i in range((last - first).days + 1)]

    def share(window: list[date]) -> tuple[float, float] | None:
        rows = [by_day.get(d) for d in window]
        if any(r is None or r[1] <= 0 for r in rows):
            return None
        m = sum(r[0] for r in rows if r)
        a = sum(r[1] for r in rows if r)
        return m / a, m / len(window)

    out: list[Spell] = []
    open_: _Open | None = None
    last_seen = first
    for i in range(BASELINE + RECENT - 1, len(span)):
        recent = share(span[i - RECENT + 1 : i + 1])
        if recent is None:
            # Days not counted end a spike rather than letting it run on through the gap.
            if open_ is not None:
                out.append(open_.spell(span, by_day, ended=last_seen))
                open_ = None
            continue
        last_seen = span[i]
        r_share, r_mean = recent
        if open_ is None:
            base = [
                s[0]
                for j in range(i - RECENT - BASELINE + 1, i - RECENT + 1)
                if (s := share([span[j]])) is not None
            ]
            if len(base) < BASELINE // 2:
                continue
            # No mentions at all in the baseline counts as half a mention a day, not zero, so
            # one stray story cannot make an infinite ratio.
            normal = max(median(base), 0.5 * r_share / r_mean if r_mean else 0.0)
            if r_mean >= MIN_MENTIONS and r_share >= SPIKE * normal:
                # It started on the window's first day that was itself above the line.
                window = span[i - RECENT + 1 : i + 1]
                start = next(
                    (d for d in window if (x := share([d])) and x[0] >= SPIKE * normal), span[i]
                )
                open_ = _Open(start=start, normal=normal, peak=r_share, peak_i=i)
        elif r_share < CALM * open_.normal or r_mean < MIN_MENTIONS:
            out.append(open_.spell(span, by_day, ended=span[i - 1]))
            open_ = None
        elif r_share > open_.peak:
            open_.peak, open_.peak_i = r_share, i
    if open_ is not None:
        out.append(open_.spell(span, by_day, ended=None))
    return out


@dataclass
class _Open:
    start: date
    normal: float  # the frozen normal share
    peak: float
    peak_i: int

    def spell(
        self, span: list[date], by_day: dict[date, tuple[int, int]], *, ended: date | None
    ) -> Spell:
        window = span[self.peak_i - RECENT + 1 : self.peak_i + 1]
        m = sum(by_day[d][0] for d in window) / RECENT
        a = sum(by_day[d][1] for d in window) / RECENT
        normal = self.normal * a
        return Spell(
            starts_on=self.start,
            ended_on=ended,
            peak_on=span[self.peak_i],
            recent_mentions=round(m, 1),
            normal_mentions=round(normal, 1),
            ratio=round(m / normal, 1) if normal > 0 else 0.0,
        )
