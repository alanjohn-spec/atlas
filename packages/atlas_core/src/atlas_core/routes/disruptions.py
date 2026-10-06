# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Disruption events at ports and chokepoints (causation-map plan, increments A2 and E18).

Two kinds, both stored as events under the IMF PortWatch source (operator-only for now):

- PortWatch's own disruptions database: storms, earthquakes and other hazards matched to the
  ports and chokepoints they hit (from GDACS), plus geopolitical events such as HORMUZ-26.
- ATLAS's traffic checks: a chokepoint whose traffic over the last 7 days is below half of its
  median 7-day traffic over the year before. Run on PortWatch's tanker transits (weekly) and on
  Global Fishing Watch's ships present (cargo and tankers together, about four days behind, so
  it usually speaks first). Computed from the series already loaded, so it is deterministic and
  explainable: the event says the two numbers it compared and which source it read.

An event is upserted by (source, natural key), so re-running refreshes it rather than adding
duplicates; a transit drop keeps the day it started for as long as traffic stays low."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import numpy as np
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.chokepoints import CHOKEPOINT_SOURCE, PORTWATCH_SCHEME

URL = (
    "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
    "portwatch_disruptions_database/FeatureServer/0/query"
)
TYPES = {
    "TC": "weather",
    "FL": "weather",
    "DR": "weather",
    "WF": "weather",
    "EQ": "earthquake",
    "TS": "earthquake",
    "VO": "volcano",
    "OT": "geopolitical",
}
DROP_BELOW = 0.5  # 7-day tanker traffic below half of normal
WINDOW = 7
BASELINE_DAYS = 365


class Disruption(BaseModel):
    model_config = ConfigDict(frozen=True)
    source_id: str = CHOKEPOINT_SOURCE
    url: str = "https://portwatch.imf.org/"
    key: str
    event_type: str
    title: str
    summary: str
    starts_on: date
    ends_on: date | None
    places: list[str]  # PortWatch ids: portNNN, chokepointNN
    confidence: str


def _day(ms: Any) -> date | None:
    if ms in (None, ""):
        return None
    return datetime.fromtimestamp(int(ms) / 1000, tz=UTC).date()


def parse_disruptions(body: dict[str, Any]) -> list[Disruption]:
    if "error" in body or "features" not in body:
        raise ValueError(f"PortWatch returned an error: {str(body)[:200]}")
    out: list[Disruption] = []
    for f in body["features"]:
        a = f["attributes"]
        start = _day(a.get("fromdate"))
        if start is None:
            continue
        places = [p.strip() for p in (a.get("affectedports") or "").split(";") if p.strip()]
        severity = (a.get("severitytext") or "").strip()
        alert = (a.get("alertlevel") or "").title()
        summary = " ".join(
            x
            for x in [
                f"{alert} alert." if alert else "",
                severity,
                f"{len(places)} port(s) or chokepoint(s) in the affected area." if places else "",
                "Source: IMF PortWatch disruptions database"
                + (" (natural hazards from GDACS)." if a.get("eventtype") != "OT" else "."),
            ]
            if x
        )
        out.append(
            Disruption(
                key=f"portwatch:{a['eventid']}",
                event_type=TYPES.get(str(a.get("eventtype")), "disruption"),
                title=str(a.get("eventname") or "Disruption"),
                summary=summary,
                starts_on=start,
                ends_on=_day(a.get("todate")),
                places=places,
                confidence="high" if alert == "Red" else "medium",
            )
        )
    return out


async def fetch_disruptions(client: httpx.AsyncClient) -> list[Disruption]:
    response = await client.get(
        URL,
        params={
            "where": "1=1",
            "outFields": "eventid,eventtype,eventname,alertlevel,fromdate,todate,severitytext,"
            "affectedports",
            "resultRecordCount": "2000",
            "returnGeometry": "false",
            "f": "json",
        },
        timeout=60,
    )
    response.raise_for_status()
    return parse_disruptions(json.loads(response.content))


def transit_drop(
    days: list[tuple[date, float]], *, as_of: date
) -> tuple[date, float, float] | None:
    """(start, recent 7-day mean, normal 7-day mean) if traffic is in a low spell on `as_of`.

    Walks forward through the record: a spell starts on the first day whose 7-day mean is below
    DROP_BELOW of the median 7-day mean over the BASELINE_DAYS before it, and that baseline is
    frozen for the spell, so a long closure cannot drag its own "normal" down. The spell ends
    when the 7-day mean is back at or above the threshold."""
    by_day = dict(days)
    first = min(by_day)
    span = (as_of - first).days + 1
    raw = np.array([by_day.get(first + timedelta(days=i), np.nan) for i in range(span)])
    means = np.full(span, np.nan)
    for i in range(WINDOW - 1, span):
        window = raw[i - WINDOW + 1 : i + 1]
        if np.count_nonzero(~np.isnan(window)) >= WINDOW - 1:
            means[i] = np.nanmean(window)
    spell: tuple[int, float] | None = None  # (start index, frozen normal)
    for i in range(BASELINE_DAYS + WINDOW, span):
        if np.isnan(means[i]):
            continue
        if spell is None:
            base = means[i - BASELINE_DAYS - WINDOW : i - WINDOW]
            base = base[~np.isnan(base)]
            if len(base) <= BASELINE_DAYS // 2:
                continue
            normal = float(np.median(base))
            if normal > 0 and means[i] < DROP_BELOW * normal:
                spell = (i, normal)
        elif means[i] >= DROP_BELOW * spell[1]:
            spell = None
    if spell is None or np.isnan(means[-1]):
        return None
    return first + timedelta(days=spell[0]), float(means[-1]), spell[1]


class DropCheck(BaseModel):
    """One traffic series the drop check runs on."""

    model_config = ConfigDict(frozen=True)
    dataset: str
    metric: str
    source_id: str
    url: str
    key_prefix: str
    what: str  # "Tanker traffic" / "Ships present"
    unit: str  # per day: "tankers" / "ships"
    reader: str  # how the event names its source


CHECKS = (
    DropCheck(
        dataset="portwatch_chokepoints",
        metric="chokepoint_tanker_transits",
        source_id=CHOKEPOINT_SOURCE,
        url="https://portwatch.imf.org/",
        key_prefix="atlas-transit-drop",
        what="Tanker traffic through",
        unit="tankers",
        reader="IMF PortWatch transit counts",
    ),
    DropCheck(
        dataset="gfw_chokepoint_presence",
        metric="chokepoint_vessels_present",
        source_id="global_fishing_watch",
        url="https://globalfishingwatch.org/map",
        key_prefix="atlas-gfw-drop",
        what="Cargo ships and tankers near",
        unit="ships",
        reader="Global Fishing Watch AIS presence (cargo ships and tankers together)",
    ),
)


async def detect_transit_drops(
    db: AsyncSession, *, as_of: date | None = None, check: DropCheck = CHECKS[0]
) -> list[Disruption]:
    rows = (
        await db.execute(
            text(
                """
                SELECT x.source_key, e.name, o.period_start, o.value
                  FROM series x JOIN entities e ON e.id = x.entity_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.dataset_id = :d AND x.metric_id = :m AND o.value IS NOT NULL
                 ORDER BY x.source_key, o.period_start
                """
            ),
            {"d": check.dataset, "m": check.metric},
        )
    ).all()
    series: dict[str, tuple[str, list[tuple[date, float]]]] = {}
    for r in rows:
        series.setdefault(r.source_key.split(".")[0], (r.name, []))[1].append(
            (r.period_start, float(r.value))
        )
    out: list[Disruption] = []
    for portid, (name, days) in series.items():
        last = as_of or max(d for d, _ in days)
        found = transit_drop(days, as_of=last)
        if found is None:
            continue
        start, recent, normal = found
        out.append(
            Disruption(
                source_id=check.source_id,
                url=check.url,
                key=f"{check.key_prefix}:{portid}:{start.isoformat()}",
                event_type="chokepoint_disruption",
                title=f"{check.what} {name} at {recent / normal:.0%} of normal",
                summary=(
                    f"{check.what} {name}: {recent:.1f} {check.unit} a day over the 7 days to "
                    f"{last}, against a normal {normal:.1f} a day (median 7-day mean over the year "
                    f"before {start}). Detected by ATLAS from {check.reader}."
                ),
                starts_on=start,
                ends_on=None,
                places=[portid],
                confidence="high",
            )
        )
    return out


async def store(db: AsyncSession, events: list[Disruption]) -> dict[str, int]:
    linked = 0
    for ev in events:
        ids = list(
            (
                await db.execute(
                    text(
                        "SELECT entity_id FROM entity_external_ids "
                        "WHERE scheme = :s AND value = ANY(:v)"
                    ),
                    {"s": PORTWATCH_SCHEME, "v": ev.places},
                )
            ).scalars()
        )
        linked += len(ids)
        await db.execute(
            text(
                """
                INSERT INTO events (event_type, title, summary, starts_on, ends_on, entity_ids,
                  source_id, url, confidence, natural_key)
                VALUES (:t, :title, :summary, :a, :b, CAST(:ids AS uuid[]), :src, :url, :c, :k)
                ON CONFLICT (source_id, natural_key) DO UPDATE SET
                  event_type = EXCLUDED.event_type, title = EXCLUDED.title,
                  summary = EXCLUDED.summary, starts_on = EXCLUDED.starts_on,
                  ends_on = EXCLUDED.ends_on, entity_ids = EXCLUDED.entity_ids,
                  confidence = EXCLUDED.confidence
                """
            ),
            {
                "t": ev.event_type,
                "title": ev.title,
                "summary": ev.summary,
                "a": ev.starts_on,
                "b": ev.ends_on,
                "ids": [str(i) for i in ids],
                "src": ev.source_id,
                "url": ev.url,
                "c": ev.confidence,
                "k": ev.key,
            },
        )
    return {"events": len(events), "places_linked": linked}
