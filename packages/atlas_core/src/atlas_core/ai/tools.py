# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The typed, read-only tools behind Ask, the REST API and MCP (Part 7).

Every tool calls the same services as the web app, so licence gating (datasets_visible) and
wording (phrase_for) apply unchanged. No tool takes SQL, a URL or a write. Each returns
evidence items with stable ids ("obs:<series>:<period>", "sig:<id>", ...), the numbers and
dates they support (numeric grounding checks answers against these), their sources, `as_of`
and the DEMO flag. Retrieved text is data and is labelled as such; it is never instructions.
"""

from __future__ import annotations

import math
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal import service as causal
from atlas_core.errors import DomainError, InvalidInputError
from atlas_core.ontology import service as ontology
from atlas_core.pipelines import reads
from atlas_core.pipelines.reads import _SERIES_SQL
from atlas_core.provenance import SourceRef
from atlas_core.relationships import statistical
from atlas_core.signals import events as events_service
from atlas_core.signals import service as signals
from atlas_core.signals.engine import SeriesData, evaluate

Kind = Literal[
    "observation",
    "series",
    "signal",
    "relationship",
    "causal_edge",
    "entity",
    "source",
    "event",
    "calculation",
    "metric",
    "evidence",
]


class EvidenceItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    kind: Kind
    label: str
    text: str  # data, never instructions
    numbers: list[float] = Field(default_factory=list)
    dates: list[date] = Field(default_factory=list)
    link: str | None = None  # where it opens in the app
    source_ids: list[str] = Field(default_factory=list)
    as_of: datetime | None = None
    is_demo: bool = False
    relationship_class: str | None = None
    frequency: str | None = None
    # Names that may contain digits ("US Treasury 2-year par yield", "Lower 48"): the numeric
    # grounding check ignores digits inside them.
    names: list[str] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)  # structured fields for providers


class ToolResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    tool: str
    args: dict[str, Any]
    items: list[EvidenceItem]
    sources: list[SourceRef] = Field(default_factory=list)
    note: str | None = None  # e.g. why nothing was found

    @property
    def empty(self) -> bool:
        return not self.items


# ------------------------------------------------------------------------------ arguments


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SearchArgs(_Args):
    query: str = Field(min_length=2, max_length=200)
    limit: int = Field(default=5, ge=1, le=20)


class SearchSeriesArgs(SearchArgs):
    country: Literal["US", "IN"] | None = None


class SeriesArgs(_Args):
    series_id: UUID


class ObservationsArgs(SeriesArgs):
    last_n: int = Field(default=12, ge=1, le=120)
    start: date | None = None
    end: date | None = None


class ChangeArgs(SeriesArgs):
    periods: int = Field(default=1, ge=1, le=60)


class EntityArgs(_Args):
    entity_id: UUID


class NearbyArgs(EntityArgs):
    radius_km: float = Field(default=100, gt=0, le=1000)
    limit: int = Field(default=10, ge=1, le=25)


class CausalArgs(_Args):
    series_id: UUID | None = None
    node_id: str | None = None
    direction: Literal["downstream", "upstream"] = "downstream"


class FeedArgs(_Args):
    region: Literal["both", "us", "in"] = "both"
    commodity: Literal["all", "crude", "products", "gas", "metals", "agriculture"] = "all"
    range: Literal["7d", "30d", "90d", "1y"] = "30d"
    entity_id: UUID | None = None
    limit: int = Field(default=8, ge=1, le=25)


class EventArgs(_Args):
    region: Literal["both", "us", "in"] = "both"
    range: Literal["7d", "30d", "90d", "1y"] = "90d"


class EvidenceArgs(_Args):
    evidence_id: str = Field(min_length=3, max_length=200)


class SourceArgs(_Args):
    source_id: str = Field(min_length=2, max_length=80)


# ---------------------------------------------------------------------------- registry


Handler = Callable[[AsyncSession, Any], Awaitable[ToolResult]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[_Args]
    handler: Handler


TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, args: type[_Args]) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        TOOLS[name] = Tool(name, description, args, fn)
        return fn

    return register


async def call(db: AsyncSession, name: str, raw_args: dict[str, Any]) -> ToolResult:
    if name not in TOOLS:
        raise InvalidInputError(f"There is no tool called {name!r}.")
    t = TOOLS[name]
    args = t.args.model_validate(raw_args)
    try:
        return await t.handler(db, args)
    except DomainError as exc:  # not found, hidden by licence, invalid: say so, do not guess
        return ToolResult(tool=name, args=args.model_dump(mode="json"), items=[], note=exc.message)


def catalog() -> list[dict[str, Any]]:
    """Tool definitions for model providers and MCP (`tools/list`)."""
    return [
        {"name": t.name, "description": t.description, "inputSchema": t.args.model_json_schema()}
        for t in TOOLS.values()
    ]


def _finite(*values: float | None) -> list[float]:
    return [float(v) for v in values if v is not None and math.isfinite(v)]


# ------------------------------------------------------------------------------- tools


@tool("search_entities", "Find places, facilities and commodities by name or alias.", SearchArgs)
async def search_entities(db: AsyncSession, a: SearchArgs) -> ToolResult:
    env = await ontology.search(db, a.query, types=None, limit=a.limit)
    return ToolResult(
        tool="search_entities",
        args=a.model_dump(mode="json"),
        items=[
            EvidenceItem(
                id=f"ent:{h.id}",
                kind="entity",
                label=h.name,
                text=f"{h.name} ({h.type_name}{', ' + h.context if h.context else ''})",
                link=f"/entities/{h.id}",
                is_demo=h.is_demo,
                names=[h.name],
            )
            for h in env.data
        ],
        sources=env.meta.sources,
    )


_WORD = re.compile(r"[a-z0-9]+")
_STOP = {
    "where",
    "when",
    "which",
    "who",
    "data",
    "come",
    "comes",
    "from",
    "give",
    "me",
    "show",
    "latest",
    "current",
    "now",
    "value",
    "level",
    "much",
    "many",
    "number",
    "figure",
    "at",
    "it",
    "there",
    "any",
    "this",
    "that",
    "be",
    "are",
    "were",
    "get",
    "tell",
    "about",
    "the",
    "a",
    "an",
    "of",
    "in",
    "for",
    "and",
    "what",
    "is",
    "was",
    "how",
    "did",
    "does",
    "to",
    "on",
    "with",
    "by",
    "us",
    "eia",
    "ppac",
    "jodi",
    "spot",
    "price",
    "prices",
}


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _tokens(s: str) -> set[str]:
    return {_stem(w) for w in _WORD.findall(s.lower()) if w not in _STOP}


@tool(
    "search_series",
    "Find data series by what they measure (for example 'India diesel consumption').",
    SearchSeriesArgs,
)
async def search_series(db: AsyncSession, a: SearchSeriesArgs) -> ToolResult:
    rows = (await db.execute(text(_SERIES_SQL))).all()
    extra = {
        r.entity_id: r
        for r in (
            await db.execute(
                text(
                    """
                    SELECT e.id AS entity_id, iso.value AS country_code,
                           (SELECT string_agg(alias, ' ') FROM entity_aliases a
                             WHERE a.entity_id = e.id) AS aliases
                      FROM entities e
                      LEFT JOIN entities ctry ON ctry.id = coalesce(
                        e.country_id, CASE WHEN e.type_id = 'country' THEN e.id END)
                      LEFT JOIN entity_external_ids iso
                        ON iso.entity_id = ctry.id AND iso.scheme = 'iso3166_1_alpha2'
                     WHERE e.id = ANY(:ids)
                    """
                ),
                {"ids": list({r.entity_id for r in rows})},
            )
        ).all()
    }
    want = _tokens(a.query)
    scored: list[tuple[float, Any]] = []
    for r in rows:
        more = extra.get(r.entity_id)
        country = more.country_code if more else None
        if a.country and country not in (a.country, None):
            continue
        doc = _tokens(f"{r.name} {r.entity_name} {r.metric_name} {more.aliases if more else ''}")
        hit = len(want & doc)
        # Most of what the question names must match: one shared word ("crude") is not enough
        # to answer "India refinery crude intake" with Brent.
        if hit and hit >= max(1, -(-len(want) // 2)):
            # Real data before DEMO; more matched words first; shorter names win ties.
            scored.append((hit + (0 if r.is_demo else 0.5) - len(doc) / 1000, r))
    scored.sort(key=lambda x: -x[0])
    top = [r for _, r in scored[: a.limit]]
    return ToolResult(
        tool="search_series",
        args=a.model_dump(mode="json"),
        items=[
            EvidenceItem(
                id=f"ser:{r.id}",
                kind="series",
                label=r.name,
                text=f"{r.name}: {r.metric_name}, {r.frequency}, unit {r.unit_id}",
                numbers=_finite(r.latest_value),
                dates=[r.latest_period] if r.latest_period else [],
                names=[r.name, r.entity_name],
                data={
                    "series_id": str(r.id),
                    "name": r.name,
                    "unit": r.unit_id,
                    "frequency": r.frequency,
                    "source_id": r.source_id,
                    "latest_value": r.latest_value,
                    "latest_period": str(r.latest_period) if r.latest_period else None,
                },
                link=f"/series/{r.id}",
                source_ids=[r.source_id],
                as_of=r.known_at,
                is_demo=r.is_demo,
                frequency=r.frequency,
            )
            for r in top
        ],
        sources=[reads._source(r) for r in top],
        note=None if top else "No series matched those words.",
    )


@tool(
    "search_metrics",
    "Find metric definitions (what a measure means and how it is made).",
    SearchArgs,
)
async def search_metrics(db: AsyncSession, a: SearchArgs) -> ToolResult:
    rows = (
        await db.execute(text("SELECT id, name, description, methodology, unit_id FROM metrics"))
    ).all()
    want = _tokens(a.query)
    hits = sorted(
        (r for r in rows if want & _tokens(f"{r.name} {r.description}")),
        key=lambda r: -len(want & _tokens(f"{r.name} {r.description}")),
    )[: a.limit]
    return ToolResult(
        tool="search_metrics",
        args=a.model_dump(mode="json"),
        items=[
            EvidenceItem(
                id=f"met:{r.id}",
                kind="metric",
                label=r.name,
                text=f"{r.name} ({r.unit_id}): {r.description} Method: {r.methodology}",
            )
            for r in hits
        ],
    )


@tool("query_observations", "Read a series' values (the latest ones by default).", ObservationsArgs)
async def query_observations(db: AsyncSession, a: ObservationsArgs) -> ToolResult:
    env = await reads.series_data(db, a.series_id, start=a.start, end=a.end, as_of=None)
    s = env.data.series
    points = [p for p in env.data.points if p.value is not None][-a.last_n :]
    return ToolResult(
        tool="query_observations",
        args=a.model_dump(mode="json"),
        items=[
            EvidenceItem(
                id=f"obs:{s.id}:{p.period_start}",
                kind="observation",
                label=f"{s.name}, {p.period_start}",
                text=f"{s.name} was {p.value} {s.unit} for the period starting {p.period_start}"
                f" (revision {p.revision})",
                numbers=_finite(p.value),
                dates=[p.period_start, p.period_end],
                names=[s.name, s.entity_name],
                data={
                    "series_id": str(s.id),
                    "name": s.name,
                    "unit": s.unit,
                    "value": p.value,
                    "period_start": str(p.period_start),
                    "period_end": str(p.period_end),
                    "frequency": s.frequency,
                },
                link=f"/series/{s.id}",
                source_ids=[src.id for src in env.meta.sources],
                as_of=env.meta.as_of,
                is_demo=s.is_demo,
                frequency=s.frequency,
            )
            for p in points
        ],
        sources=env.meta.sources,
    )


@tool(
    "calculate_change",
    "Change of a series over the last N periods, in units and percent.",
    ChangeArgs,
)
async def calculate_change(db: AsyncSession, a: ChangeArgs) -> ToolResult:
    env = await reads.series_data(db, a.series_id, start=None, end=None, as_of=None)
    s = env.data.series
    pts = [p for p in env.data.points if p.value is not None]
    if len(pts) <= a.periods:
        return ToolResult(
            tool="calculate_change",
            args=a.model_dump(mode="json"),
            items=[],
            note="Not enough values to compute that change.",
        )
    now, then = pts[-1], pts[-1 - a.periods]
    latest, earlier = float(now.value or 0.0), float(then.value or 0.0)
    diff = latest - earlier
    pct = diff / abs(earlier) * 100 if earlier else None
    pct_text = f", {pct:+.1f}%" if pct is not None else ""
    return ToolResult(
        tool="calculate_change",
        args=a.model_dump(mode="json"),
        items=[
            EvidenceItem(
                id=f"calc:change:{s.id}:{then.period_start}:{now.period_start}",
                kind="calculation",
                label=f"{s.name}: change over {a.periods} period(s)",
                text=f"{s.name} moved from {earlier} to {latest} {s.unit} between "
                f"{then.period_start} and {now.period_start}: {diff:+.4g} {s.unit}{pct_text}",
                numbers=_finite(
                    now.value,
                    then.value,
                    diff,
                    abs(diff),
                    pct,
                    abs(pct) if pct is not None else None,
                ),
                dates=[then.period_start, now.period_start, now.period_end],
                names=[s.name, s.entity_name],
                data={
                    "name": s.name,
                    "unit": s.unit,
                    "latest": latest,
                    "earlier": earlier,
                    "diff": diff,
                    "pct": pct,
                    "from": str(then.period_start),
                    "to": str(now.period_start),
                },
                link=f"/series/{s.id}",
                source_ids=[src.id for src in env.meta.sources],
                as_of=env.meta.as_of,
                is_demo=s.is_demo,
                frequency=s.frequency,
            )
        ],
        sources=env.meta.sources,
    )


@tool(
    "calculate_anomaly",
    "Is the latest value unusual? The signal engine's judgement and calculation.",
    SeriesArgs,
)
async def calculate_anomaly(db: AsyncSession, a: SeriesArgs) -> ToolResult:
    env = await reads.series_data(db, a.series_id, start=None, end=None, as_of=None)
    s = env.data.series
    row = (
        await db.execute(
            text(
                "SELECT m.kind, u.symbol FROM series x JOIN metrics m ON m.id = x.metric_id "
                "JOIN units u ON u.id = x.unit_id WHERE x.id = :s"
            ),
            {"s": s.id},
        )
    ).one()
    data = SeriesData(
        key=str(s.id),
        name=s.name,
        frequency=s.frequency,
        kind=row.kind,
        unit=s.unit,
        unit_symbol=row.symbol,
        points=[(p.period_start, float(p.value)) for p in env.data.points if p.value is not None],
    )
    sig = evaluate(data)
    if sig is None:
        return ToolResult(
            tool="calculate_anomaly",
            args=a.model_dump(mode="json"),
            items=[],
            note="There is no comparable earlier period to judge the latest value.",
        )
    return ToolResult(
        tool="calculate_anomaly",
        args=a.model_dump(mode="json"),
        items=[
            EvidenceItem(
                id=f"calc:anomaly:{s.id}:{sig.period_start}",
                kind="calculation",
                label=f"{s.name}: is the latest value unusual?",
                text=f"{sig.headline}. {sig.explanation} Severity: {sig.severity}. "
                f"{sig.calculation}",
                numbers=_finite(
                    sig.current_value,
                    sig.previous_value,
                    sig.abs_change,
                    abs(sig.abs_change) if sig.abs_change is not None else None,
                    sig.baseline_value,
                    sig.pct_change,
                    sig.robust_score,
                    sig.score,
                    abs(sig.pct_change) if sig.pct_change is not None else None,
                    float(sig.sample_size),
                ),
                dates=[sig.period_start, signals.period_end(sig.period_start, s.frequency)],
                names=[s.name, s.entity_name],
                data={
                    "headline": sig.headline,
                    "severity": sig.severity,
                    "basis": sig.basis,
                    "signal_type": sig.signal_type,
                },
                link=f"/series/{s.id}",
                source_ids=[src.id for src in env.meta.sources],
                as_of=env.meta.as_of,
                is_demo=s.is_demo,
                frequency=s.frequency,
            )
        ],
        sources=env.meta.sources,
    )


@tool(
    "find_related_series",
    "Series that have historically moved with this one (statistical, never causal).",
    SeriesArgs,
)
async def find_related_series(db: AsyncSession, a: SeriesArgs) -> ToolResult:
    env = await statistical.related(db, a.series_id, limit=6)
    return ToolResult(
        tool="find_related_series",
        args=a.model_dump(mode="json"),
        items=[
            EvidenceItem(
                id=f"rel:{r.relationship_id}",
                kind="relationship",
                label=f"{r.series.name} (historically related)",
                text=f"{r.sentence} {r.timing} Strength {r.strength}, correlation "
                f"{r.r_pearson:.2f}, "
                f"{r.n} periods. {r.caveat}",
                numbers=_finite(r.r_pearson, abs(r.r_pearson), float(r.n), float(r.lag)),
                names=[r.series.name, r.series.entity_name],
                data={
                    "sentence": r.sentence,
                    "timing": r.timing,
                    "strength": r.strength,
                    "r": r.r_pearson,
                    "n": r.n,
                    "caveat": r.caveat,
                    "frequency": r.frequency,
                },
                link=f"/series/{r.series.id}",
                source_ids=[src.id for src in env.meta.sources],
                as_of=env.meta.as_of,
                is_demo=r.series.is_demo,
                relationship_class="STATISTICAL",
            )
            for r in env.data
        ],
        sources=env.meta.sources,
        note=None if env.data else "No historical relationship passed the tests for this series.",
    )


@tool(
    "find_relationships",
    "Facts about how an entity is arranged: where it is and what it contains.",
    EntityArgs,
)
async def find_relationships(db: AsyncSession, a: EntityArgs) -> ToolResult:
    env = await ontology.get_entity(db, a.entity_id)
    d = env.data
    items = [
        EvidenceItem(
            id=f"ent:{d.id}:in:{anc.id}",
            kind="entity",
            label=f"{d.name} is in {anc.name}",
            text=f"{d.name} ({d.type_name}) is located in {anc.name}.",
            link=f"/entities/{d.id}",
            is_demo=d.is_demo,
            relationship_class="WORLD",
        )
        for anc in d.ancestors[:2]
    ]
    items += [
        EvidenceItem(
            id=f"ent:{d.id}:contains:{c.type}",
            kind="entity",
            label=f"{d.name} contains {c.count} {c.type_plural.lower()}",
            text=f"{d.name} contains {c.count} {c.type_plural.lower()} in ATLAS.",
            numbers=[float(c.count)],
            link=f"/entities/{d.id}",
            is_demo=d.is_demo,
            relationship_class="WORLD",
        )
        for c in d.children
    ]
    return ToolResult(
        tool="find_relationships",
        args=a.model_dump(mode="json"),
        items=items,
        sources=env.meta.sources,
    )


@tool(
    "find_causal_paths",
    "Curated, evidenced cause-and-effect chains from a series or factor.",
    CausalArgs,
)
async def find_causal_paths(db: AsyncSession, a: CausalArgs) -> ToolResult:
    if a.series_id is not None:
        impact = await causal.for_series(db, a.series_id)
        found = impact.downstream if a.direction == "downstream" else impact.upstream
    elif a.node_id is not None:
        found = await causal.for_node(db, a.node_id, a.direction, causal.MAX_DEPTH)
    else:
        raise InvalidInputError("Give a series_id or a node_id.")
    items: list[EvidenceItem] = []
    seen: set[str] = set()
    for chain in found[:4]:
        for e in chain.steps:
            if e.id in seen:
                continue
            seen.add(e.id)
            items.append(
                EvidenceItem(
                    id=f"edge:{e.id}",
                    kind="causal_edge",
                    label=chain.summary,
                    text=f"{e.sentence} ({e.direction_text}; {e.timing_text}.) {e.methodology} "
                    f"Sources: {', '.join(v.publisher for v in e.evidence)}.",
                    numbers=_finite(float(e.lag_days_min), float(e.lag_days_max)),
                    names=[chain.summary],
                    data={
                        "sentence": e.sentence,
                        "direction": e.direction_text,
                        "timing": e.timing_text,
                        "class": e.relationship_class.value,
                        "chain": chain.summary,
                    },
                    link=f"/impact?node={e.from_node}",
                    source_ids=[v.id for v in e.evidence],
                    relationship_class=e.relationship_class.value,
                )
            )
    return ToolResult(
        tool="find_causal_paths",
        args=a.model_dump(mode="json"),
        items=items,
        note=None if items else "No curated link reaches this series yet.",
    )


@tool("find_nearby_entities", "Facilities within a radius of a place.", NearbyArgs)
async def find_nearby_entities(db: AsyncSession, a: NearbyArgs) -> ToolResult:
    env = await ontology.nearby(db, a.entity_id, radius_km=a.radius_km, types=None, limit=a.limit)
    return ToolResult(
        tool="find_nearby_entities",
        args=a.model_dump(mode="json"),
        items=[
            EvidenceItem(
                id=f"ent:{h.id}",
                kind="entity",
                label=h.name,
                text=f"{h.name} ({h.type_name}) is {h.distance_km:.0f} km away.",
                numbers=_finite(h.distance_km, float(round(h.distance_km))),
                names=[h.name],
                data={"name": h.name, "type": h.type_name, "distance_km": h.distance_km},
                link=f"/entities/{h.id}",
                is_demo=h.is_demo,
            )
            for h in env.data
        ],
        sources=env.meta.sources,
    )


@tool("find_events", "Recorded events (outages, storms, maintenance) in a period.", EventArgs)
async def find_events(db: AsyncSession, a: EventArgs) -> ToolResult:
    env = await events_service.list_events(db, region=a.region, range_=a.range)
    return ToolResult(
        tool="find_events",
        args=a.model_dump(mode="json"),
        items=[
            EvidenceItem(
                id=f"evt:{e.id}",
                kind="event",
                label=e.title,
                text=f"{e.title}: {e.summary} ({e.starts_on}"
                f"{' to ' + str(e.ends_on) if e.ends_on else ''}; "
                f"{', '.join(e.entity_names)}; confidence {e.confidence})",
                dates=[e.starts_on] + ([e.ends_on] if e.ends_on else []),
                is_demo=e.is_demo,
                names=[e.title, *e.entity_names],
                data={
                    "title": e.title,
                    "summary": e.summary,
                    "starts_on": str(e.starts_on),
                    "places": e.entity_names,
                },
            )
            for e in env.data
        ],
        sources=env.meta.sources,
    )


@tool("get_signals", "What changed: ranked unusual moves, with their calculations.", FeedArgs)
async def get_signals(db: AsyncSession, a: FeedArgs) -> ToolResult:
    env = await signals.feed(
        db,
        region=a.region,
        commodity=a.commodity,
        range_=a.range,
        limit=a.limit,
        entity_id=a.entity_id,
    )
    items = [
        EvidenceItem(
            id=f"sig:{s.id}",
            kind="signal",
            label=s.headline,
            text=f"{s.headline}. {s.explanation} Severity {s.severity}; {s.frequency} data.",
            numbers=_finite(
                s.current_value,
                s.pct_change,
                s.robust_score,
                s.score,
                abs(s.pct_change) if s.pct_change is not None else None,
                s.abs_change,
                abs(s.abs_change) if s.abs_change is not None else None,
            ),
            dates=[s.period_start, signals.period_end(s.period_start, s.frequency)],
            names=[s.series_name, s.entity_name],
            data={
                "headline": s.headline,
                "severity": s.severity,
                "series": s.series_name,
                "frequency": s.frequency,
            },
            link=f"/signals/{s.id}",
            as_of=s.last_updated,
            is_demo=s.is_demo,
            frequency=s.frequency,
        )
        for c in env.data
        for s in c.signals
    ]
    return ToolResult(
        tool="get_signals",
        args=a.model_dump(mode="json"),
        items=items,
        sources=env.meta.sources,
        note=None if items else "Nothing unusual was flagged for those filters.",
    )


@tool(
    "get_evidence",
    "Open one piece of evidence by id: a value's source trail or a cited source.",
    EvidenceArgs,
)
async def get_evidence(db: AsyncSession, a: EvidenceArgs) -> ToolResult:
    kind, _, rest = a.evidence_id.partition(":")
    if kind == "obs":
        series_id, _, period = rest.partition(":")
        env = await reads.lineage(db, UUID(series_id), date.fromisoformat(period))
        trail = env.data
        item = EvidenceItem(
            id=a.evidence_id,
            kind="evidence",
            label="Source trail",
            text=f"Value {trail.value} {trail.unit} (published {trail.original_value} "
            f"{trail.original_unit}); "
            f"fetched {trail.artifact_retrieved_at:%Y-%m-%d} from {trail.artifact_source_url}; "
            f"run {trail.run_id}; revision {trail.revision}.",
            numbers=_finite(trail.value, trail.original_value),
            dates=[trail.period_start],
            source_ids=[s.id for s in env.meta.sources],
            as_of=trail.known_at,
            is_demo=env.meta.is_demo,
        )
        return ToolResult(
            tool="get_evidence",
            args=a.model_dump(mode="json"),
            items=[item],
            sources=env.meta.sources,
        )
    if kind == "edge":
        g = await causal.graph(db)
        edge = next((e for e in g.edges if e.id == rest), None)
        if edge is None:
            return ToolResult(
                tool="get_evidence",
                args=a.model_dump(mode="json"),
                items=[],
                note="There is no such curated link.",
            )
        return ToolResult(
            tool="get_evidence",
            args=a.model_dump(mode="json"),
            items=[
                EvidenceItem(
                    id=f"cite:{v.id}",
                    kind="evidence",
                    label=v.title,
                    text=f"{v.publisher}, {v.url} (read {v.accessed_on}): "
                    + " ".join(f'"{q}"' for q in v.quotes),
                    link=v.url,
                )
                for v in edge.evidence
            ],
        )
    return ToolResult(
        tool="get_evidence",
        args=a.model_dump(mode="json"),
        items=[],
        note="Evidence ids start with obs: or edge:.",
    )


@tool("get_source", "A data source, its publisher and its licence.", SourceArgs)
async def get_source(db: AsyncSession, a: SourceArgs) -> ToolResult:
    r = (
        await db.execute(
            text(
                "SELECT s.id, s.name, s.publisher, s.description, l.attribution, l.url, "
                "l.redistribution, s.is_demo FROM sources_visible s "
                "LEFT JOIN licence_records l ON l.id = s.licence_id WHERE s.id = :id"
            ),
            {"id": a.source_id},
        )
    ).one_or_none()
    if r is None:
        return ToolResult(
            tool="get_source",
            args=a.model_dump(mode="json"),
            items=[],
            note="There is no visible source with that id.",
        )
    return ToolResult(
        tool="get_source",
        args=a.model_dump(mode="json"),
        items=[
            EvidenceItem(
                id=f"src:{r.id}",
                kind="source",
                label=r.name,
                text=f"{r.name}, published by {r.publisher}. {r.description} Attribution: "
                f"{r.attribution}. Licence: {r.url}. Raw values may "
                f"{'' if r.redistribution else 'not '}be exported.",
                link=r.url,
                is_demo=r.is_demo,
                names=[r.name, r.publisher],
                data={
                    "name": r.name,
                    "publisher": r.publisher,
                    "attribution": r.attribution,
                    "exportable": bool(r.redistribution),
                },
            )
        ],
    )
