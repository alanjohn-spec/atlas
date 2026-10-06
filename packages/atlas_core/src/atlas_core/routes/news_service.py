# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""News watches in the database: daily counts, spikes as alerts, the operator's decision, and
confirmed alerts published as events (plan E18).

The API (atlas_app) only reads and records a decision; the worker writes the event, so the
request path never inserts into `events`."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Literal
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.db.engine import Database
from atlas_core.errors import ConflictError, NotFoundError
from atlas_core.routes.news import ALL, BASELINE, Tally, Watch, fetch_day, spells

SOURCE = "gdelt"
VIEW_DAYS = 42


async def stored_days(db: AsyncSession) -> set[date]:
    rows = await db.execute(
        text("SELECT day FROM news_watch_days WHERE watch_key = :a"), {"a": ALL}
    )
    return set(rows.scalars())


async def store_day(db: AsyncSession, day: date, tallies: dict[str, Tally], files: int) -> None:
    for key, t in tallies.items():
        await db.execute(
            text(
                """
                INSERT INTO news_watch_days (watch_key, day, events, mentions, top_urls, files)
                VALUES (:k, :d, :e, :m, CAST(:u AS jsonb), :f)
                ON CONFLICT (watch_key, day) DO UPDATE SET events = EXCLUDED.events,
                  mentions = EXCLUDED.mentions, top_urls = EXCLUDED.top_urls,
                  files = EXCLUDED.files
                """
            ),
            {
                "k": key,
                "d": day,
                "e": t.events,
                "m": t.mentions,
                "u": json.dumps(t.top_urls()),
                "f": files,
            },
        )


async def sync(
    database: Database,
    client: httpx.AsyncClient,
    watches: list[Watch],
    *,
    days: int,
    today: date,
    start: date | None = None,
    end: date | None = None,
    recount: bool = False,
) -> dict[str, int]:
    """Count the days not yet stored (the `days` before `today`, or start..end), one transaction
    per day so a failure keeps what was done; then look for spikes. `recount` counts the days
    again (after a watch changes) and drops the undecided alerts, which detection rebuilds."""
    first = start or today - timedelta(days=days)
    last = end or today - timedelta(days=1)
    if recount:
        async with database.sessions() as db, db.begin():
            await db.execute(text("DELETE FROM news_alerts WHERE status = 'pending'"))
    async with database.sessions() as db:
        have = set() if recount else await stored_days(db)
    wanted = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    counted = 0
    for day in wanted:
        if day in have:
            continue
        tallies, files = await fetch_day(client, day, watches)
        async with database.sessions() as db, db.begin():
            await store_day(db, day, tallies, files)
        counted += 1
    async with database.sessions() as db, db.begin():
        alerts = await detect(db, watches)
        published = await publish_confirmed(db, watches)
    return {"days_counted": counted, "days_wanted": len(wanted), **alerts, "published": published}


async def detect(db: AsyncSession, watches: list[Watch]) -> dict[str, int]:
    rows = (
        await db.execute(
            text(
                """
                SELECT w.watch_key, w.day, w.mentions, a.mentions AS all_mentions, w.top_urls
                  FROM news_watch_days w
                  JOIN news_watch_days a ON a.day = w.day AND a.watch_key = :a
                 WHERE w.watch_key <> :a
                 ORDER BY w.watch_key, w.day
                """
            ),
            {"a": ALL},
        )
    ).all()
    series: dict[str, list[tuple[date, int, int]]] = {}
    urls: dict[tuple[str, date], list[str]] = {}
    for r in rows:
        series.setdefault(r.watch_key, []).append((r.day, r.mentions, r.all_mentions))
        urls[(r.watch_key, r.day)] = list(r.top_urls)
    found: set[tuple[str, date]] = set()
    for w in watches:
        for s in spells(series.get(w.key, [])):
            found.add((w.key, s.starts_on))
            # The links are the most-mentioned articles of the three days up to the peak.
            seen: list[str] = []
            for d in (s.peak_on - timedelta(days=i) for i in range(3)):
                seen += [u for u in urls.get((w.key, d), []) if u not in seen]
            await db.execute(
                text(
                    """
                    INSERT INTO news_alerts (watch_key, starts_on, ended_on, peak_on,
                      recent_mentions, normal_mentions, ratio, urls)
                    VALUES (:k, :s, :e, :p, :r, :n, :x, CAST(:u AS jsonb))
                    ON CONFLICT (watch_key, starts_on) DO UPDATE SET ended_on = EXCLUDED.ended_on,
                      peak_on = EXCLUDED.peak_on, recent_mentions = EXCLUDED.recent_mentions,
                      normal_mentions = EXCLUDED.normal_mentions, ratio = EXCLUDED.ratio,
                      urls = EXCLUDED.urls
                    """
                ),
                {
                    "k": w.key,
                    "s": s.starts_on,
                    "e": s.ended_on,
                    "p": s.peak_on,
                    "r": s.recent_mentions,
                    "n": s.normal_mentions,
                    "x": s.ratio,
                    "u": json.dumps(seen[:8]),
                },
            )
    # An undecided alert that detection no longer finds (its start moved, or its days were
    # recounted) is dropped; a decided one is kept with the operator's decision.
    stale = [
        r.id
        for r in (
            await db.execute(
                text("SELECT id, watch_key, starts_on FROM news_alerts WHERE status = 'pending'")
            )
        ).all()
        if (r.watch_key, r.starts_on) not in found
    ]
    if stale:
        await db.execute(text("DELETE FROM news_alerts WHERE id = ANY(:ids)"), {"ids": stale})
    return {"spikes": len(found), "dropped": len(stale)}


def against(a: AlertOut) -> str:
    if a.normal_mentions < 1:
        return "against almost none normally"
    return f"{a.ratio:.1f} times the normal {a.normal_mentions:.0f}"


def event_summary(w: Watch, a: AlertOut) -> str:
    when = f"from {a.starts_on}" + (f" to {a.ended_on}" if a.ended_on else ", still going")
    note = f" Operator's note: {a.note}" if a.note else ""
    return (
        f"News reports of conflict (threats, shows of force, attacks, fighting) placed within "
        f"{w.radius_km:.0f} km of {w.name} rose {when}: {a.recent_mentions:.0f} article mentions "
        f"a day at the peak ({a.peak_on}), {against(a)} (as a share of all news; normal is the "
        f"median over the {BASELINE} days before it started). Counted by ATLAS from the GDELT "
        f"Project's event files (gdeltproject.org); confirmed by the operator.{note}"
    )


async def publish_confirmed(db: AsyncSession, watches: list[Watch]) -> int:
    """Write (or refresh) the event for every confirmed alert. Run by the worker."""
    by_key = {w.key: w for w in watches}
    published = 0
    for a in await alerts(db, status="confirmed"):
        w = by_key.get(a.watch_key)
        if w is None:
            continue
        ids = await place_ids(db, w)
        event_id = await db.scalar(
            text(
                """
                INSERT INTO events (event_type, title, summary, starts_on, ends_on, entity_ids,
                  source_id, url, confidence, natural_key)
                VALUES (:t, :title, :summary, :a, :b, CAST(:ids AS uuid[]), :src, :url,
                  'medium', :k)
                ON CONFLICT (source_id, natural_key) DO UPDATE SET title = EXCLUDED.title,
                  summary = EXCLUDED.summary, ends_on = EXCLUDED.ends_on,
                  entity_ids = EXCLUDED.entity_ids, url = EXCLUDED.url
                RETURNING id
                """
            ),
            {
                "t": w.event_type,
                "title": a.title or f"Conflict reported around {w.name}",
                "summary": event_summary(w, a),
                "a": a.starts_on,
                "b": a.ended_on,
                "ids": [str(i) for i in ids],
                "src": SOURCE,
                "url": a.urls[0] if a.urls else "https://www.gdeltproject.org/",
                "k": f"gdelt-watch:{w.key}:{a.starts_on.isoformat()}",
            },
        )
        await db.execute(
            text("UPDATE news_alerts SET event_id = :e WHERE id = :id"), {"e": event_id, "id": a.id}
        )
        published += 1
    return published


async def place_ids(db: AsyncSession, w: Watch) -> list[UUID]:
    out: list[UUID] = []
    for place in w.places:
        kind, _, value = place.partition(":")
        scheme = "portwatch" if kind == "portwatch" else "iso3166_1_alpha2"
        found = await db.scalar(
            text("SELECT entity_id FROM entity_external_ids WHERE scheme = :s AND value = :v"),
            {"s": scheme, "v": value},
        )
        if found is not None:
            out.append(found)
    return out


class AlertOut(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    watch_key: str
    watch_name: str
    starts_on: date
    ended_on: date | None
    peak_on: date
    recent_mentions: float
    normal_mentions: float
    ratio: float
    urls: list[str]
    status: Literal["pending", "confirmed", "dismissed"]
    title: str | None
    note: str | None
    event_id: UUID | None
    decided_at: datetime | None


class WatchDay(BaseModel):
    model_config = ConfigDict(frozen=True)
    day: date
    mentions: int
    share_pm: float  # mentions per thousand of all mentions that day


class WatchOut(BaseModel):
    model_config = ConfigDict(frozen=True)
    key: str
    name: str
    radius_km: float
    days: list[WatchDay]


class NewsWatchesOut(BaseModel):
    model_config = ConfigDict(frozen=True)
    watches: list[WatchOut]
    alerts: list[AlertOut]
    counted_to: date | None
    method: str


METHOD = (
    "Daily mentions in news articles of conflict events (GDELT root codes 13, 15, 17-20: "
    "threats, force posture, coercion, assaults, fighting, mass violence) that GDELT places "
    "within each watch's radius. A spike is three days whose share of all mentions is at least "
    "3 times the median share over the 28 days before (frozen while it lasts), with at least 20 "
    "mentions a day; it ends below 2 times or under 20 mentions a day. GDELT places stories "
    "from their text and gets some wrong, so a spike is only an alert until the operator "
    "confirms it."
)


async def alerts(
    db: AsyncSession, *, status: str | None = None, names: dict[str, str] | None = None
) -> list[AlertOut]:
    rows = (
        await db.execute(
            text(
                """
                SELECT * FROM news_alerts
                 WHERE CAST(:st AS text) IS NULL OR status = :st
                 ORDER BY status = 'pending' DESC, peak_on DESC
                """
            ),
            {"st": status},
        )
    ).all()
    return [
        AlertOut(
            id=r.id,
            watch_key=r.watch_key,
            watch_name=(names or {}).get(r.watch_key, r.watch_key),
            starts_on=r.starts_on,
            ended_on=r.ended_on,
            peak_on=r.peak_on,
            recent_mentions=r.recent_mentions,
            normal_mentions=r.normal_mentions,
            ratio=r.ratio,
            urls=list(r.urls),
            status=r.status,
            title=r.title,
            note=r.note,
            event_id=r.event_id,
            decided_at=r.decided_at,
        )
        for r in rows
    ]


async def watches_view(db: AsyncSession, watches: list[Watch]) -> NewsWatchesOut:
    counted_to: date | None = await db.scalar(
        text("SELECT max(day) FROM news_watch_days WHERE watch_key = :a"), {"a": ALL}
    )
    rows = (
        await db.execute(
            text(
                """
                SELECT w.watch_key, w.day, w.mentions, a.mentions AS all_mentions
                  FROM news_watch_days w
                  JOIN news_watch_days a ON a.day = w.day AND a.watch_key = :a
                 WHERE w.watch_key <> :a AND w.day > CAST(:since AS date)
                 ORDER BY w.day
                """
            ),
            {"a": ALL, "since": (counted_to or date.today()) - timedelta(days=VIEW_DAYS)},
        )
    ).all()
    days: dict[str, list[WatchDay]] = {}
    for r in rows:
        days.setdefault(r.watch_key, []).append(
            WatchDay(
                day=r.day,
                mentions=r.mentions,
                share_pm=round(1000 * r.mentions / r.all_mentions, 3) if r.all_mentions else 0.0,
            )
        )
    names = {w.key: w.name for w in watches}
    return NewsWatchesOut(
        watches=[
            WatchOut(key=w.key, name=w.name, radius_km=w.radius_km, days=days.get(w.key, []))
            for w in watches
        ],
        alerts=await alerts(db, names=names),
        counted_to=counted_to,
        method=METHOD,
    )


async def decide(
    db: AsyncSession,
    alert_id: UUID,
    decision: Literal["confirmed", "dismissed"],
    title: str | None,
    note: str | None,
    user_id: UUID | None,
) -> None:
    """Record the operator's decision. A confirmed alert becomes an event at the worker's next
    minute, or the next `atlas news sync` / `atlas news publish`; a decision is final."""
    status = await db.scalar(
        text("SELECT status FROM news_alerts WHERE id = :id"), {"id": alert_id}
    )
    if status is None:
        raise NotFoundError("There is no such news alert.")
    if status != "pending":
        raise ConflictError(f"This alert was already {status}.")
    await db.execute(
        text(
            "UPDATE news_alerts SET status = :d, title = :t, note = :n, decided_by = :u, "
            "decided_at = now() WHERE id = :id"
        ),
        {"d": decision, "t": title, "n": note, "u": user_id, "id": alert_id},
    )
