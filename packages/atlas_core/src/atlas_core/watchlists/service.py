# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Watchlists and alerts (Slice 9).

A watchlist holds series and places. An entity watches everything bound to it or inside it
(a state watches its refineries). Alert rules belong to a watchlist:

- `signal`: a new Notable or High signal on anything watched;
- `threshold`: a watched series' latest value goes above or below a level.

Rules only fire on information that arrived after the rule was made, so creating a rule never
floods the inbox with history. Each (rule, trigger) notifies once. Email is a separate state:
until an email service is configured (docs/QUESTIONS.md Q2) notifications wait in the outbox as
`awaiting_email_service` and are always visible in the app.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.accounts.policy import Principal
from atlas_core.entitlements.service import current_plan
from atlas_core.errors import EntitlementExceededError, InvalidInputError, NotFoundError
from atlas_core.pipelines.reads import _SERIES_SQL

SEVERITY_RANK = {"notable": 1, "high": 2}


class _Out(BaseModel):
    model_config = ConfigDict(frozen=True)


class ItemOut(_Out):
    id: UUID
    item_type: Literal["series", "entity"]
    target_id: UUID
    label: str
    detail: str | None
    latest_value: float | None = None
    unit: str | None = None
    latest_period: str | None = None
    is_demo: bool = False


class RuleOut(_Out):
    id: UUID
    name: str
    kind: Literal["signal", "threshold"]
    min_severity: str | None
    series_id: UUID | None
    comparison: str | None
    threshold: float | None
    email: bool
    active: bool
    created_at: datetime


class WatchlistOut(_Out):
    id: UUID
    name: str
    created_at: datetime
    items: list[ItemOut]
    rules: list[RuleOut]


class NotificationOut(_Out):
    id: UUID
    rule_id: UUID
    rule_name: str
    title: str
    body: str
    link: str | None
    is_demo: bool
    created_at: datetime
    read_at: datetime | None
    email_status: str


class NewItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    series_id: UUID | None = None
    entity_id: UUID | None = None


class NewRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["signal", "threshold"]
    min_severity: Literal["notable", "high"] | None = "notable"
    series_id: UUID | None = None
    comparison: Literal["above", "below"] | None = None
    threshold: float | None = None
    email: bool = True


# ------------------------------------------------------------------------------- reading


async def list_watchlists(db: AsyncSession, principal: Principal) -> list[WatchlistOut]:
    lists = (
        await db.execute(
            text(
                "SELECT id, name, created_at FROM watchlists WHERE org_id = :o ORDER BY created_at"
            ),
            {"o": principal.org_id},
        )
    ).all()
    return [await _one(db, principal, w.id, w.name, w.created_at) for w in lists]


async def get_watchlist(db: AsyncSession, principal: Principal, watchlist_id: UUID) -> WatchlistOut:
    w = (
        await db.execute(
            text("SELECT id, name, created_at FROM watchlists WHERE id = :i AND org_id = :o"),
            {"i": watchlist_id, "o": principal.org_id},
        )
    ).one_or_none()
    if w is None:
        raise NotFoundError("We could not find that watchlist.")
    return await _one(db, principal, w.id, w.name, w.created_at)


async def _one(
    db: AsyncSession, principal: Principal, wid: UUID, name: str, created: datetime
) -> WatchlistOut:
    rows = (
        await db.execute(
            text(
                """
                SELECT i.id, i.item_type, i.series_id, i.entity_id, e.name AS entity_name,
                       t.name AS type_name
                  FROM watchlist_items i
                  LEFT JOIN entities e ON e.id = i.entity_id
                  LEFT JOIN entity_types t ON t.id = e.type_id
                 WHERE i.watchlist_id = :w AND i.org_id = :o ORDER BY i.added_at
                """
            ),
            {"w": wid, "o": principal.org_id},
        )
    ).all()
    items: list[ItemOut] = []
    for r in rows:
        if r.item_type == "series":
            s = (
                await db.execute(text(_SERIES_SQL + " WHERE x.id = :id"), {"id": r.series_id})
            ).one_or_none()
            if s is None:  # no longer visible (licence, DEMO switched off): not shown
                continue
            items.append(
                ItemOut(
                    id=r.id,
                    item_type="series",
                    target_id=s.id,
                    label=s.name,
                    detail=f"{s.metric_name} · {s.frequency}",
                    latest_value=s.latest_value,
                    unit=s.unit_id,
                    latest_period=str(s.latest_period) if s.latest_period else None,
                    is_demo=s.is_demo,
                )
            )
        else:
            items.append(
                ItemOut(
                    id=r.id,
                    item_type="entity",
                    target_id=r.entity_id,
                    label=r.entity_name,
                    detail=r.type_name,
                )
            )
    rules = (
        await db.execute(
            text(
                "SELECT * FROM alert_rules WHERE watchlist_id = :w AND org_id = :o "
                "ORDER BY created_at"
            ),
            {"w": wid, "o": principal.org_id},
        )
    ).all()
    return WatchlistOut(
        id=wid,
        name=name,
        created_at=created,
        items=items,
        rules=[
            RuleOut(
                id=x.id,
                name=x.name,
                kind=x.kind,
                min_severity=x.min_severity,
                series_id=x.series_id,
                comparison=x.comparison,
                threshold=x.threshold,
                email=x.email,
                active=x.active,
                created_at=x.created_at,
            )
            for x in rules
        ],
    )


async def watched_series(db: AsyncSession, principal: Principal) -> set[UUID]:
    """Every series an organization watches, directly or through a watched place."""
    rows = (
        await db.execute(
            text(
                """
                SELECT i.series_id AS id FROM watchlist_items i
                 WHERE i.org_id = :o AND i.series_id IS NOT NULL
                UNION
                SELECT x.id FROM watchlist_items i
                  JOIN entity_hierarchy h ON h.ancestor_id = i.entity_id
                  JOIN series x ON x.entity_id = h.descendant_id
                 WHERE i.org_id = :o AND i.entity_id IS NOT NULL
                """
            ),
            {"o": principal.org_id},
        )
    ).all()
    return {r.id for r in rows}


# ------------------------------------------------------------------------------- writing


async def create_watchlist(db: AsyncSession, principal: Principal, name: str) -> UUID:
    plan = await current_plan(db, principal.tenant)
    limit = plan.entitlements.watchlists
    count = await db.scalar(
        text("SELECT count(*) FROM watchlists WHERE org_id = :o"), {"o": principal.org_id}
    )
    if limit is not None and int(count or 0) >= limit:
        raise EntitlementExceededError(f"The {plan.plan_name} plan allows {limit} watchlists.")
    wid: UUID = await db.scalar(
        text("INSERT INTO watchlists (org_id, created_by, name) VALUES (:o, :u, :n) RETURNING id"),
        {"o": principal.org_id, "u": principal.user_id, "n": name.strip()},
    )
    return wid


async def rename(db: AsyncSession, principal: Principal, wid: UUID, name: str) -> None:
    done = await db.execute(
        text("UPDATE watchlists SET name = :n WHERE id = :i AND org_id = :o"),
        {"n": name.strip(), "i": wid, "o": principal.org_id},
    )
    if not done.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("We could not find that watchlist.")


async def delete_watchlist(db: AsyncSession, principal: Principal, wid: UUID) -> None:
    done = await db.execute(
        text("DELETE FROM watchlists WHERE id = :i AND org_id = :o"),
        {"i": wid, "o": principal.org_id},
    )
    if not done.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("We could not find that watchlist.")


async def add_item(db: AsyncSession, principal: Principal, wid: UUID, item: NewItem) -> UUID:
    await get_watchlist(db, principal, wid)
    if (item.series_id is None) == (item.entity_id is None):
        raise InvalidInputError("Watch either a series or a place, not both.")
    if item.series_id is not None:
        visible = await db.scalar(
            text(
                "SELECT 1 FROM series x JOIN datasets_visible d ON d.id = x.dataset_id "
                "WHERE x.id = :s"
            ),
            {"s": item.series_id},
        )
    else:
        visible = await db.scalar(
            text(
                "SELECT 1 FROM entities e JOIN sources_visible s ON s.id = e.source_id "
                "WHERE e.id = :e"
            ),
            {"e": item.entity_id},
        )
    if not visible:
        raise NotFoundError("We could not find that item.")
    iid: UUID | None = await db.scalar(
        text(
            "INSERT INTO watchlist_items (org_id, watchlist_id, item_type, series_id, entity_id) "
            "VALUES (:o, :w, :t, :s, :e) ON CONFLICT DO NOTHING RETURNING id"
        ),
        {
            "o": principal.org_id,
            "w": wid,
            "t": "series" if item.series_id else "entity",
            "s": item.series_id,
            "e": item.entity_id,
        },
    )
    if iid is None:
        raise InvalidInputError("That is already on this watchlist.")
    return iid


async def remove_item(db: AsyncSession, principal: Principal, wid: UUID, iid: UUID) -> None:
    done = await db.execute(
        text("DELETE FROM watchlist_items WHERE id = :i AND watchlist_id = :w AND org_id = :o"),
        {"i": iid, "w": wid, "o": principal.org_id},
    )
    if not done.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("That item is not on this watchlist.")


async def add_rule(db: AsyncSession, principal: Principal, wid: UUID, rule: NewRule) -> UUID:
    await get_watchlist(db, principal, wid)
    plan = await current_plan(db, principal.tenant)
    limit = plan.entitlements.alert_rules
    count = await db.scalar(
        text("SELECT count(*) FROM alert_rules WHERE org_id = :o"), {"o": principal.org_id}
    )
    if limit is not None and int(count or 0) >= limit:
        raise EntitlementExceededError(f"The {plan.plan_name} plan allows {limit} alert rules.")
    if rule.kind == "threshold":
        if rule.series_id is None or rule.comparison is None or rule.threshold is None:
            raise InvalidInputError(
                "A threshold alert needs a series, above or below, and a level."
            )
        watched = await db.scalar(
            text("SELECT 1 FROM watchlist_items WHERE watchlist_id = :w AND series_id = :s"),
            {"w": wid, "s": rule.series_id},
        )
        if not watched:
            raise InvalidInputError("Add the series to this watchlist before setting a level.")
    rid: UUID = await db.scalar(
        text(
            """
            INSERT INTO alert_rules (org_id, watchlist_id, created_by, name, kind, min_severity,
              series_id, comparison, threshold, email)
            VALUES (:o, :w, :u, :n, :k, :sev, :s, :c, :t, :e) RETURNING id
            """
        ),
        {
            "o": principal.org_id,
            "w": wid,
            "u": principal.user_id,
            "n": rule.name.strip(),
            "k": rule.kind,
            "sev": rule.min_severity if rule.kind == "signal" else None,
            "s": rule.series_id if rule.kind == "threshold" else None,
            "c": rule.comparison if rule.kind == "threshold" else None,
            "t": rule.threshold if rule.kind == "threshold" else None,
            "e": rule.email,
        },
    )
    return rid


async def set_rule_active(db: AsyncSession, principal: Principal, rid: UUID, active: bool) -> None:
    done = await db.execute(
        text("UPDATE alert_rules SET active = :a WHERE id = :i AND org_id = :o"),
        {"a": active, "i": rid, "o": principal.org_id},
    )
    if not done.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("We could not find that alert.")


async def delete_rule(db: AsyncSession, principal: Principal, rid: UUID) -> None:
    done = await db.execute(
        text("DELETE FROM alert_rules WHERE id = :i AND org_id = :o"),
        {"i": rid, "o": principal.org_id},
    )
    if not done.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("We could not find that alert.")


async def notifications(
    db: AsyncSession, principal: Principal, *, unread: bool, limit: int
) -> list[NotificationOut]:
    rows = (
        await db.execute(
            text(
                "SELECT n.*, r.name AS rule_name FROM notifications n "
                "JOIN alert_rules r ON r.id = n.rule_id WHERE n.org_id = :o "
                "AND (NOT :unread OR n.read_at IS NULL) ORDER BY n.created_at DESC LIMIT :l"
            ),
            {"o": principal.org_id, "unread": unread, "l": limit},
        )
    ).all()
    return [
        NotificationOut(
            id=r.id,
            rule_id=r.rule_id,
            rule_name=r.rule_name,
            title=r.title,
            body=r.body,
            link=r.link,
            is_demo=r.is_demo,
            created_at=r.created_at,
            read_at=r.read_at,
            email_status=r.email_status,
        )
        for r in rows
    ]


async def mark_read(db: AsyncSession, principal: Principal, nid: UUID) -> None:
    done = await db.execute(
        text(
            "UPDATE notifications SET read_at = coalesce(read_at, now()) "
            "WHERE id = :i AND org_id = :o"
        ),
        {"i": nid, "o": principal.org_id},
    )
    if not done.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("We could not find that notification.")


# ---------------------------------------------------------------------- evaluation (worker)


class EvaluationReport(_Out):
    rules: int
    notified: int


async def evaluate(db: AsyncSession) -> EvaluationReport:
    """Run as the worker for every organization. Idempotent: a trigger notifies once."""
    rules = (await db.execute(text("SELECT * FROM alert_rules WHERE active"))).all()
    made = 0
    for rule in rules:
        status = "awaiting_email_service" if rule.email else "not_requested"
        if rule.kind == "signal":
            hits = (
                await db.execute(
                    text(
                        """
                        WITH watched AS (
                          SELECT i.series_id AS id FROM watchlist_items i
                           WHERE i.watchlist_id = :w AND i.series_id IS NOT NULL
                          UNION
                          SELECT x.id FROM watchlist_items i
                            JOIN entity_hierarchy h ON h.ancestor_id = i.entity_id
                            JOIN series x ON x.entity_id = h.descendant_id
                           WHERE i.watchlist_id = :w AND i.entity_id IS NOT NULL)
                        SELECT s.id, s.headline, s.explanation, s.severity, d.is_demo
                          FROM signals s JOIN watched w ON w.id = s.series_id
                          JOIN series x ON x.id = s.series_id
                          JOIN datasets d ON d.id = x.dataset_id
                         WHERE s.superseded_by IS NULL AND s.data_known_at >= :since
                           AND (s.severity = 'high' OR :sev = 'notable')
                        """
                    ),
                    {"w": rule.watchlist_id, "since": rule.created_at, "sev": rule.min_severity},
                )
            ).all()
            for h in hits:
                made += await _notify(
                    db,
                    rule,
                    f"sig:{h.id}",
                    h.headline,
                    h.explanation,
                    f"/signals/{h.id}",
                    h.is_demo,
                    status,
                )
        else:
            latest = (
                await db.execute(
                    text(
                        "SELECT o.period_start, o.value, o.known_at, x.name, u.symbol, d.is_demo "
                        "FROM observations_current o JOIN series x ON x.id = o.series_id "
                        "JOIN units u ON u.id = x.unit_id JOIN datasets d ON d.id = x.dataset_id "
                        "WHERE o.series_id = :s AND o.value IS NOT NULL "
                        "ORDER BY o.period_start DESC LIMIT 1"
                    ),
                    {"s": rule.series_id},
                )
            ).one_or_none()
            if latest is None or latest.known_at < rule.created_at:
                continue
            crossed = (
                latest.value > rule.threshold
                if rule.comparison == "above"
                else latest.value < rule.threshold
            )
            if crossed:
                made += await _notify(
                    db,
                    rule,
                    f"obs:{rule.series_id}:{latest.period_start}",
                    f"{latest.name} is {rule.comparison} {rule.threshold:g} {latest.symbol}",
                    f"{latest.name} was {latest.value:g} {latest.symbol} for the period starting "
                    f"{latest.period_start}, {rule.comparison} the level of {rule.threshold:g} "
                    f"set in '{rule.name}'.",
                    f"/series/{rule.series_id}",
                    latest.is_demo,
                    status,
                )
    return EvaluationReport(rules=len(rules), notified=made)


async def _notify(
    db: AsyncSession,
    rule: Any,
    key: str,
    title: str,
    body: str,
    link: str,
    demo: bool,
    status: str,
) -> int:
    inserted = await db.scalar(
        text(
            """
            INSERT INTO notifications (org_id, rule_id, trigger_key, title, body, link, is_demo,
              email_status)
            VALUES (:o, :r, :k, :t, :b, :l, :d, :s)
            ON CONFLICT (rule_id, trigger_key) DO NOTHING RETURNING id
            """
        ),
        {
            "o": rule.org_id,
            "r": rule.id,
            "k": key,
            "t": title,
            "b": body,
            "l": link,
            "d": demo,
            "s": status,
        },
    )
    return 1 if inserted else 0


class EmailSender(Protocol):
    """Implemented once an email service is chosen (Q2)."""

    async def send(self, to: list[str], subject: str, body: str) -> None: ...
