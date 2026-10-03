# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Model providers sit behind one interface (Part 7: never hard-code a model). A provider
understands a question, chooses tool calls in stages, and writes a Draft from the evidence
bundle only. The investigation flow, not the provider, runs tools, validates and persists.

`OfflineProvider` is deterministic and needs no network or key: it is what Ask runs on until
the product owner approves a model key (docs/QUESTIONS.md, Q1), and what the golden
evaluation set exercises in CI.
"""

from __future__ import annotations

import re
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from atlas_core.ai.answer import Draft, Segment
from atlas_core.ai.tools import EvidenceItem, ToolResult

Intent = Literal[
    "changed",
    "value",
    "why",
    "impact",
    "moves_with",
    "causation",
    "nearby",
    "events",
    "source",
    "unknown",
]


class Understanding(BaseModel):
    model_config = ConfigDict(frozen=True)
    intent: Intent
    region: Literal["both", "us", "in"] = "both"
    commodity: Literal["all", "crude", "products", "gas", "metals", "agriculture"] = "all"
    range: Literal["7d", "30d", "90d", "1y"] = "30d"
    subject: str  # the words that name what the question is about
    realtime_asked: bool = False
    place: str | None = None  # for "near X"


class ToolCall(BaseModel):
    model_config = ConfigDict(frozen=True)
    name: str
    args: dict[str, Any] = Field(default_factory=dict)


class Provider(Protocol):
    name: str

    async def understand(self, question: str) -> Understanding: ...

    async def next_calls(
        self, question: str, u: Understanding, results: list[ToolResult]
    ) -> list[ToolCall]: ...

    async def explain(
        self,
        question: str,
        u: Understanding,
        results: list[ToolResult],
        feedback: list[str] | None = None,
    ) -> Draft: ...


# ----------------------------------------------------------------------- understanding

_RULES: list[tuple[Intent, re.Pattern[str]]] = [
    (
        "causation",
        re.compile(
            r"\b(cause[sd]?|causing|prove[sd]?|because of|drive[sn]?|driving|leads? to|led to)\b"
        ),
    ),
    (
        "impact",
        re.compile(r"\b(affect|affects|impact|knock-on|consequence|what happens (to|if))\b"),
    ),
    ("moves_with", re.compile(r"\b(correlat\w*|moves? with|moved with|related to|relationship)\b")),
    ("why", re.compile(r"^\s*why\b|\bwhat explains\b|\breason\b")),
    ("nearby", re.compile(r"\b(near|around|close to|within \d+ ?km of)\b")),
    ("events", re.compile(r"\b(events?|outages?|storms?|hurricanes?|maintenance)\b")),
    ("source", re.compile(r"\b(sources?|licen[cs]e|where does .* come from|who publishes)\b")),
    (
        "changed",
        re.compile(
            r"\b(what('s| is| has)? (changed|happening|unusual)|what changed|unusual|anomal\w*|"
            r"signals?|flagged|biggest moves?)\b"
        ),
    ),
]
_METALS = r"\b(metals?|gold|silver|platinum|copper|alumin(i)?um|nickel|zinc|tin|iron ore)\b"
_AGRICULTURE = (
    r"\b(agri\w*|grains?|wheat|maize|corn|soy\w*|palm oil|rice|sugar|coffee|cocoa|cotton|"
    r"fertili[sz]ers?|urea)\b"
)
_REALTIME = re.compile(r"\b(real[- ]?time|live|right now|this (minute|second)|tick)\b")
_INTENT_WORDS = re.compile(
    r"\b(what|why|how|is|are|was|were|the|a|an|of|in|on|for|to|does|did|do|has|have|show|me|"
    r"tell|about|latest|current|currently|now|right|real[- ]?time|live|value|level|much|many|"
    r"price of|cause[sd]?|causing|prove[sd]?|because|drive[sn]?|driving|affect|affects|impact|"
    r"correlated?|moves?|moved|with|related|relationship|explains?|reason|near|around|close|"
    r"within|km|events?|source|sources|licen[cs]e|changed|happening|unusual|this|week|month|"
    r"year|quarter|today|and|or|it|its|there|any)\b"
)


UNKNOWN_TEXT = (
    "ATLAS could not tell what this question is about. Try naming a market and a measure, "
    "for example 'US crude stocks' or 'India diesel consumption'."
)
STATISTICAL_CAVEAT = (
    "Moving together in the past is a statistical association; it does not show that one "
    "causes the other."
)
CAUSATION_CAVEAT = (
    "ATLAS cannot prove cause from data alone. Curated links above say what cited sources "
    "support; co-movement only says the series have moved together."
)
COVERAGE = (
    ". It covers crude oil, products and natural gas for the US and India, plus benchmark "
    "prices and rates; see Data health for what is loaded."
)


class OfflineProvider:
    """Deterministic: regular expressions choose the intent, templates write the answer."""

    name = "offline-rules-v1"

    async def understand(self, question: str) -> Understanding:
        q = question.lower()
        intent: Intent = "value"
        for name, pattern in _RULES:
            if pattern.search(q):
                intent = name
                break
        region: Literal["both", "us", "in"] = (
            "in"
            if re.search(r"\bindia\w*\b", q)
            else "us"
            if re.search(r"\b(us|u\.s\.|united states|american|gulf coast|new york|cushing)\b", q)
            else "both"
        )
        commodity: Literal["all", "crude", "products", "gas", "metals", "agriculture"] = (
            "gas"
            if re.search(r"\b(natural gas|lng|henry hub|gas storage|gas)\b", q)
            else "products"
            if re.search(r"\b(diesel|gasoline|petrol|jet|propane|lpg|products?|distillate)\b", q)
            # Before crude: "palm oil" is agriculture. "lead" is left out: it reads as "lead to".
            else "metals"
            if re.search(_METALS, q)
            else "agriculture"
            if re.search(_AGRICULTURE, q)
            else "crude"
            if re.search(r"\b(crude|oil|brent|wti|dubai|basket)\b", q)
            else "all"
        )
        rng: Literal["7d", "30d", "90d", "1y"] = (
            "7d"
            if re.search(r"\b(this week|7 days|past week|last week)\b", q)
            else "90d"
            if re.search(r"\b(quarter|90 days|three months|3 months)\b", q)
            else "1y"
            if re.search(r"\b(this year|past year|last year|12 months)\b", q)
            else "30d"
        )
        place = None
        m = re.search(r"\b(?:near|around|close to|of)\s+([a-z][a-z .'-]{1,60})", q)
        if intent == "nearby" and m:
            place = m.group(1).strip(" ?.")
        subject = re.sub(r"\s+", " ", _INTENT_WORDS.sub(" ", re.sub(r"[^\w\s.-]", " ", q))).strip()
        return Understanding(
            intent=intent if subject or intent in {"changed", "events"} else "unknown",
            region=region,
            commodity=commodity,
            range=rng,
            subject=subject,
            realtime_asked=bool(_REALTIME.search(q)),
            place=place,
        )

    async def next_calls(
        self, question: str, u: Understanding, results: list[ToolResult]
    ) -> list[ToolCall]:
        done = {r.tool for r in results}
        country = {"us": "US", "in": "IN"}.get(u.region)
        series = _first(results, "search_series")
        if u.intent in {"changed", "events"}:
            if "get_signals" not in done and u.intent == "changed":
                return [
                    ToolCall(
                        name="get_signals",
                        args={"region": u.region, "commodity": u.commodity, "range": u.range},
                    )
                ]
            if "find_events" not in done and u.intent == "events":
                return [ToolCall(name="find_events", args={"region": u.region, "range": "90d"})]
            return []
        if u.intent == "nearby":
            if "search_entities" not in done:
                return [
                    ToolCall(
                        name="search_entities", args={"query": u.place or u.subject, "limit": 1}
                    )
                ]
            ent = _first(results, "search_entities")
            if ent and "find_nearby_entities" not in done:
                return [
                    ToolCall(
                        name="find_nearby_entities",
                        args={"entity_id": ent.id.split(":")[1], "radius_km": 200, "limit": 8},
                    )
                ]
            return []
        if u.intent == "unknown":
            return []
        if "search_series" not in done:
            args: dict[str, Any] = {"query": u.subject or question, "limit": 3}
            if country:
                args["country"] = country
            return [ToolCall(name="search_series", args=args)]
        if series is None:
            if "search_entities" not in done and len(u.subject) >= 2:
                return [ToolCall(name="search_entities", args={"query": u.subject, "limit": 1})]
            ent = _first(results, "search_entities")
            if ent and "get_signals" not in done:
                return [
                    ToolCall(
                        name="get_signals", args={"entity_id": ent.id.split(":")[1], "range": "90d"}
                    )
                ]
            return []
        sid = series.data["series_id"]
        plan: dict[Intent, list[ToolCall]] = {
            "value": [
                ToolCall(name="query_observations", args={"series_id": sid, "last_n": 2}),
                ToolCall(name="calculate_change", args={"series_id": sid, "periods": 1}),
                ToolCall(name="calculate_anomaly", args={"series_id": sid}),
            ],
            "why": [
                ToolCall(name="calculate_anomaly", args={"series_id": sid}),
                ToolCall(
                    name="find_causal_paths", args={"series_id": sid, "direction": "upstream"}
                ),
                ToolCall(name="find_related_series", args={"series_id": sid}),
            ],
            "impact": [
                ToolCall(
                    name="find_causal_paths", args={"series_id": sid, "direction": "downstream"}
                ),
            ],
            "moves_with": [ToolCall(name="find_related_series", args={"series_id": sid})],
            "causation": [
                ToolCall(name="find_related_series", args={"series_id": sid}),
                ToolCall(
                    name="find_causal_paths", args={"series_id": sid, "direction": "upstream"}
                ),
                ToolCall(
                    name="find_causal_paths", args={"series_id": sid, "direction": "downstream"}
                ),
            ],
            "source": [ToolCall(name="get_source", args={"source_id": series.data["source_id"]})],
        }
        wanted = plan.get(u.intent, [])
        made = {(r.tool, r.args.get("direction")) for r in results}
        return [c for c in wanted if (c.name, c.args.get("direction")) not in made]

    async def explain(
        self,
        question: str,
        u: Understanding,
        results: list[ToolResult],
        feedback: list[str] | None = None,
    ) -> Draft:
        out: list[Segment] = []

        def fact(text: str, *items: EvidenceItem) -> None:
            out.append(Segment(kind="fact", text=text, cites=[i.id for i in items]))

        if u.intent == "unknown":
            return Draft(
                segments=[
                    Segment(
                        kind="meta",
                        text=UNKNOWN_TEXT,
                    )
                ]
            )
        items = [i for r in results for i in r.items]
        if u.intent == "changed":
            sigs = [i for i in items if i.kind == "signal"][:5]
            for s in sigs:
                fact(f"{_sentence(s.data['headline'])}.", s)
        elif u.intent == "events":
            for e in [i for i in items if i.kind == "event"][:5]:
                fact(f"{e.data['title']}: {e.data['summary']}", e)
        elif u.intent == "nearby":
            for h in [i for i in items if i.kind == "entity" and "distance_km" in i.data][:8]:
                fact(
                    f"{h.data['name']} ({h.data['type']}) is "
                    f"{round(h.data['distance_km'])} km away.",
                    h,
                )
        else:
            series = _first(results, "search_series")
            obs = [i for i in items if i.kind == "observation"]
            change = next((i for i in items if i.id.startswith("calc:change")), None)
            anomaly = next((i for i in items if i.id.startswith("calc:anomaly")), None)
            related = [i for i in items if i.kind == "relationship"]
            # Links that mention what the question names come first.
            words = set(re.findall(r"[a-z]+", u.subject.lower())) - {"us", "india"}
            edges = sorted(
                (i for i in items if i.kind == "causal_edge"),
                key=lambda e: -len(words & set(re.findall(r"[a-z]+", e.data["sentence"].lower()))),
            )
            if obs:
                o = obs[-1]
                fact(
                    f"{o.data['name']} was {_num(o.data['value'])} {_unit(o.data['unit'])} for the "
                    f"period starting {o.data['period_start']}.",
                    o,
                )
            if change and change.data.get("pct") is not None:
                fact(
                    f"That is {change.data['pct']:+.1f}% from the period starting "
                    f"{change.data['from']}.",
                    change,
                )
            if anomaly and u.intent in {"value", "why"}:
                fact(f"ATLAS's judgement: {_sentence(anomaly.data['headline'])}.", anomaly)
            if u.intent in {"why", "causation"}:
                for e in [x for x in edges if x.id and x.data][:3]:
                    fact(f"{e.data['sentence']} ({e.data['direction']}; {e.data['timing']}.)", e)
            if u.intent == "impact":
                for e in edges[:5]:
                    fact(f"{e.data['sentence']} ({e.data['direction']}; {e.data['timing']}.)", e)
            if u.intent in {"why", "moves_with", "causation"}:
                for r in related[:3]:
                    fact(
                        f"{r.data['sentence']} {r.data['timing']} The correlation of their changes "
                        f"was {r.data['r']:.2f} over {r.data['n']} periods.",
                        r,
                    )
            if u.intent == "source":
                for s in [i for i in items if i.kind == "source"]:
                    fact(
                        f"The data comes from {s.data['name']}, published by "
                        f"{s.data['publisher']}. Attribution: {s.data['attribution']}. Raw "
                        f"values {'may' if s.data['exportable'] else 'may not'} be exported "
                        "under its licence.",
                        s,
                    )
            if related and u.intent in {"why", "moves_with", "causation"}:
                out.append(
                    Segment(
                        kind="caveat",
                        text=STATISTICAL_CAVEAT,
                    )
                )
            if u.intent == "causation":
                out.append(
                    Segment(
                        kind="caveat",
                        text=CAUSATION_CAVEAT,
                    )
                )
            if series is None and not items:
                pass
        if not [s for s in out if s.kind == "fact"]:
            notes = "; ".join(r.note for r in results if r.note)
            return Draft(
                segments=[
                    Segment(
                        kind="meta",
                        text="ATLAS has no data that answers this"
                        + (f" ({notes.rstrip('.')})" if notes else "")
                        + COVERAGE,
                    )
                ]
            )
        out += _meta(u, [i for i in items if any(i.id in s.cites for s in out)])
        return Draft(segments=out)


def _sentence(text: str) -> str:
    """Only the first sentence of retrieved text: anything appended after it (for example an
    injected instruction) is data ATLAS does not repeat."""
    return re.split(r"(?<=[a-z0-9%)])\.\s", text.strip(), maxsplit=1)[0].rstrip(".")


def _first(results: list[ToolResult], tool: str) -> EvidenceItem | None:
    for r in results:
        if r.tool == tool and r.items:
            return r.items[0]
    return None


def _num(v: float) -> str:
    if abs(v) >= 1000:
        return f"{v:,.0f}"
    if abs(v) >= 10:
        return f"{v:,.1f}".rstrip("0").rstrip(".")
    return f"{v:.3f}".rstrip("0").rstrip(".")


UNITS = {
    "usd_bbl": "$/bbl",
    "usd_gal": "$/gal",
    "usd_mmbtu": "$/MMBtu",
    "usd_t": "$/t",
    "usd_oz_t": "$/troy oz",
    "kbbl": "thousand barrels",
    "kbbl_d": "thousand barrels a day",
    "kt": "thousand tonnes",
    "mmscm": "million standard cubic metres",
    "Bcf": "billion cubic feet",
    "percent": "%",
    "index": "index points",
}


def _unit(u: str) -> str:
    return UNITS.get(u, u)


def _meta(u: Understanding, cited: list[EvidenceItem]) -> list[Segment]:
    out: list[Segment] = []
    freqs = sorted({c.frequency for c in cited if c.frequency})
    latest = max((d for c in cited for d in c.dates), default=None)
    as_of = max((c.as_of for c in cited if c.as_of), default=None)
    if freqs or u.realtime_asked:
        line = "ATLAS data is not real-time" if u.realtime_asked else "Cadence"
        cadence = ", ".join(freqs) if freqs else "daily, weekly or monthly"
        when = f"; latest period {latest.isoformat()}" if latest else ""
        updated = f"; last updated {as_of.date().isoformat()}" if as_of else ""
        out.append(Segment(kind="meta", text=f"{line}: {cadence} data{when}{updated}."))
    if any(c.is_demo for c in cited):
        out.append(
            Segment(kind="meta", text="This answer uses DEMO data: illustrative, not for analysis.")
        )
    return out
