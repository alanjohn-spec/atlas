# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Impact: the curated causal graph as the product reads it.

- `seed` loads the rule set into the database (worker role) and removes what the file dropped.
- Nodes are bound to series by metric (and country / commodity), so a chain can show which of
  its steps ATLAS has data for and where something was flagged recently.
- `chains` walks published edges from a node, depth-limited (default 3) with cycle protection,
  and ranks the chains by their weakest confidence, then by how soon the effect arrives.
- Every sentence comes from `phrase_for`; nothing here can describe a statistical link.
- `suggest_candidates` turns strong, stable statistical relationships between nodes with no
  curated edge into review items. It never creates an edge.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.evidence_check import QuoteCheck
from atlas_core.causal.rules import RuleSet
from atlas_core.errors import NotFoundError
from atlas_core.relationships.wording import Confidence, RelationshipClass, phrase_for

MAX_DEPTH = 3
PLACE_DEPTH = 6  # a place's view follows the full chokepoint -> consumer path
CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1}


class _Out(BaseModel):
    model_config = ConfigDict(frozen=True)


class EvidenceOut(_Out):
    id: str
    title: str
    publisher: str
    url: str
    accessed_on: date
    quotes: list[str]
    last_checked_at: datetime | None
    last_check_ok: bool | None


class NodeSignal(_Out):
    id: UUID
    headline: str
    severity: str
    period_start: date


class NodeOut(_Out):
    id: str
    name: str
    kind: str
    country: str | None
    description: str | None
    series_ids: list[UUID]  # the customer-visible series bound to this node
    latest_signal: NodeSignal | None


class EdgeOut(_Out):
    id: str
    from_node: str
    to_node: str
    relationship_class: RelationshipClass
    sign: int
    lag_days_min: int
    lag_days_max: int
    strength: str
    scope: str
    confidence: Confidence
    methodology: str
    sentence: str  # wording policy, e.g. "Evidence suggests crude ... affects US diesel prices."
    direction_text: str  # "higher crude oil benchmark prices, higher US diesel prices"
    timing_text: str  # "usually within 30 days"
    caveat: str
    evidence: list[EvidenceOut]


class ImpactGraph(_Out):
    rules_version: str | None
    nodes: list[NodeOut]
    edges: list[EdgeOut]


class Chain(_Out):
    node_ids: list[str]
    edge_ids: list[str]
    steps: list[EdgeOut]
    weakest_confidence: Confidence
    lag_days_min: int
    lag_days_max: int
    summary: str  # "Crude oil benchmark prices → US diesel prices → Road and rail freight costs"


class SeriesImpact(_Out):
    nodes: list[NodeOut]
    downstream: list[Chain]  # what this may affect
    upstream: list[Chain]  # what may be driving it


# ------------------------------------------------------------------------------- seeding


async def seed(db: AsyncSession, rules: RuleSet) -> dict[str, int]:
    unbound: list[str] = []
    for n in rules.nodes:
        entity_id = None
        if n.entity is not None:
            entity_id = await db.scalar(
                text("SELECT entity_id FROM entity_external_ids WHERE scheme = :s AND value = :v"),
                {"s": n.entity.scheme, "v": n.entity.value},
            )
            if entity_id is None:
                unbound.append(n.id)  # the entity's dataset is not loaded here; link later
        await db.execute(
            text(
                """
                INSERT INTO causal_nodes (id, name, kind, country, metric_ids, commodity_keys,
                  description, entity_id)
                VALUES (:id, :name, :kind, :country, :metrics, :commodities, :description,
                  :entity_id)
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, kind = EXCLUDED.kind,
                  country = EXCLUDED.country, metric_ids = EXCLUDED.metric_ids,
                  commodity_keys = EXCLUDED.commodity_keys, description = EXCLUDED.description,
                  entity_id = EXCLUDED.entity_id
                """
            ),
            {
                "id": n.id,
                "name": n.name,
                "kind": n.kind,
                "country": n.country,
                "description": n.description,
                "metrics": n.metrics,
                "commodities": n.commodities,
                "entity_id": entity_id,
            },
        )
    for ev in rules.evidence:
        await db.execute(
            text(
                """
                INSERT INTO causal_evidence (id, title, publisher, url, accessed_on, quotes)
                VALUES (:id, :title, :publisher, :url, :accessed, :quotes)
                ON CONFLICT (id) DO UPDATE SET title = EXCLUDED.title,
                  publisher = EXCLUDED.publisher, url = EXCLUDED.url,
                  accessed_on = EXCLUDED.accessed_on, quotes = EXCLUDED.quotes,
                  last_checked_at = CASE WHEN causal_evidence.quotes = EXCLUDED.quotes
                    AND causal_evidence.url = EXCLUDED.url THEN causal_evidence.last_checked_at END,
                  last_check_ok = CASE WHEN causal_evidence.quotes = EXCLUDED.quotes
                    AND causal_evidence.url = EXCLUDED.url THEN causal_evidence.last_check_ok END
                """
            ),
            ev.model_dump(),
        )
    keep_edges = [e.id for e in rules.edges]
    await db.execute(text("DELETE FROM causal_edges WHERE NOT (id = ANY(:k))"), {"k": keep_edges})
    for e in rules.edges:
        await db.execute(
            text(
                """
                INSERT INTO causal_edges (id, from_node, to_node, relationship_class, sign,
                  lag_days_min, lag_days_max, strength, scope, confidence, methodology,
                  valid_from, valid_to, rules_version, edge_type, params)
                VALUES (:id, :f, :t, :cls, :sign, :lo, :hi, :strength, :scope, :conf, :method,
                  :vf, :vt, :version, :etype, CAST(:params AS jsonb))
                ON CONFLICT (id) DO UPDATE SET from_node = EXCLUDED.from_node,
                  to_node = EXCLUDED.to_node, relationship_class = EXCLUDED.relationship_class,
                  sign = EXCLUDED.sign, lag_days_min = EXCLUDED.lag_days_min,
                  lag_days_max = EXCLUDED.lag_days_max, strength = EXCLUDED.strength,
                  scope = EXCLUDED.scope, confidence = EXCLUDED.confidence,
                  methodology = EXCLUDED.methodology, valid_from = EXCLUDED.valid_from,
                  valid_to = EXCLUDED.valid_to, rules_version = EXCLUDED.rules_version,
                  edge_type = EXCLUDED.edge_type, params = EXCLUDED.params
                """
            ),
            {
                "id": e.id,
                "f": e.from_,
                "t": e.to,
                "cls": e.relationship_class,
                "sign": e.sign,
                "lo": e.lag_days[0],
                "hi": e.lag_days[1],
                "strength": e.strength,
                "scope": e.scope,
                "conf": e.confidence.value,
                "method": e.methodology,
                "vf": e.valid_from,
                "vt": e.valid_to,
                "version": rules.version,
                "etype": e.type,
                "params": json.dumps({k: v.model_dump() for k, v in e.params.items()}),
            },
        )
        await db.execute(text("DELETE FROM causal_edge_evidence WHERE edge_id = :e"), {"e": e.id})
        for ev_id in e.evidence:
            await db.execute(
                text("INSERT INTO causal_edge_evidence (edge_id, evidence_id) VALUES (:e, :v)"),
                {"e": e.id, "v": ev_id},
            )
    keep_nodes = [n.id for n in rules.nodes]
    await db.execute(
        text(
            "DELETE FROM relationship_candidates WHERE NOT (from_node = ANY(:k)) "
            "OR NOT (to_node = ANY(:k))"
        ),
        {"k": keep_nodes},
    )
    await db.execute(text("DELETE FROM causal_nodes WHERE NOT (id = ANY(:k))"), {"k": keep_nodes})
    await db.execute(
        text(
            "DELETE FROM causal_evidence v WHERE NOT (id = ANY(:k)) AND NOT EXISTS "
            "(SELECT 1 FROM causal_edge_evidence x WHERE x.evidence_id = v.id)"
        ),
        {"k": [ev.id for ev in rules.evidence]},
    )
    return {
        "nodes": len(rules.nodes),
        "edges": len(rules.edges),
        "evidence": len(rules.evidence),
        "nodes_without_entity": len(unbound),
    }


async def record_checks(db: AsyncSession, checks: Iterable[QuoteCheck]) -> None:
    ok: dict[str, bool] = {}
    for c in checks:
        ok[c.evidence_id] = ok.get(c.evidence_id, True) and c.found
    for evidence_id, found in ok.items():
        await db.execute(
            text(
                "UPDATE causal_evidence SET last_checked_at = now(), last_check_ok = :ok "
                "WHERE id = :id"
            ),
            {"ok": found, "id": evidence_id},
        )


# ------------------------------------------------------------------------- reading the graph

_NODE_SERIES = """
    SELECT n.id AS node_id, x.id AS series_id
      FROM causal_nodes n
      JOIN series x ON x.metric_id = ANY(n.metric_ids)
      JOIN datasets_visible d ON d.id = x.dataset_id
      JOIN entities e ON e.id = x.entity_id
      LEFT JOIN entities ctry ON ctry.id = coalesce(
        e.country_id, CASE WHEN e.type_id = 'country' THEN e.id END)
      LEFT JOIN entity_external_ids iso
        ON iso.entity_id = ctry.id AND iso.scheme = 'iso3166_1_alpha2'
      LEFT JOIN entity_external_ids ck
        ON ck.entity_id = x.entity_id AND ck.scheme = 'atlas_commodity'
     WHERE (n.country IS NULL OR coalesce(iso.value, d.country) = n.country)
       AND (cardinality(n.commodity_keys) = 0 OR ck.value = ANY(n.commodity_keys))
"""


async def _node_series(db: AsyncSession) -> dict[str, list[UUID]]:
    out: dict[str, list[UUID]] = {}
    for r in (await db.execute(text(_NODE_SERIES))).all():
        out.setdefault(r.node_id, []).append(r.series_id)
    return out


async def _latest_signals(db: AsyncSession, series: Iterable[UUID]) -> dict[UUID, NodeSignal]:
    rows = (
        await db.execute(
            text(
                "SELECT DISTINCT ON (series_id) series_id, id, headline, severity, period_start "
                "FROM signals WHERE series_id = ANY(:s) AND superseded_by IS NULL "
                "AND period_start >= current_date - 90 ORDER BY series_id, period_start DESC"
            ),
            {"s": list(series)},
        )
    ).all()
    return {
        r.series_id: NodeSignal(
            id=r.id, headline=r.headline, severity=r.severity, period_start=r.period_start
        )
        for r in rows
    }


def _lower(name: str) -> str:
    """Lower-case a leading common word ("Crude oil" -> "crude oil"), never a proper name or
    acronym ("India", "US", "Henry Hub" keep their capitals)."""
    first = name.split(" ", 1)[0]
    if first.isupper() or first in PROPER_WORDS:
        return name
    return name[0].lower() + name[1:]


PROPER_WORDS = {"India", "Indian", "Gulf", "Henry"}


def _timing(lo: int, hi: int) -> str:
    if hi == 0:
        return "at the same time"
    if lo == 0:
        return f"usually within {hi} days"
    return f"usually after {lo} to {hi} days"


def _edge_out(r: Any, names: dict[str, str], evidence: list[EvidenceOut]) -> EdgeOut:
    cls = RelationshipClass(r.relationship_class)
    conf = Confidence(r.confidence)
    phrase = phrase_for(cls, conf)
    a, b = names[r.from_node], names[r.to_node]
    return EdgeOut(
        id=r.id,
        from_node=r.from_node,
        to_node=r.to_node,
        relationship_class=cls,
        sign=r.sign,
        lag_days_min=r.lag_days_min,
        lag_days_max=r.lag_days_max,
        strength=r.strength,
        scope=r.scope,
        confidence=conf,
        methodology=r.methodology,
        sentence=phrase.sentence(f"a change in {_lower(a)}", _lower(b)),
        direction_text=f"higher {_lower(a)}, {'higher' if r.sign > 0 else 'lower'} {_lower(b)}",
        timing_text=_timing(r.lag_days_min, r.lag_days_max),
        caveat=phrase.caveat,
        evidence=evidence,
    )


async def graph(db: AsyncSession) -> ImpactGraph:
    node_rows = (await db.execute(text("SELECT * FROM causal_nodes ORDER BY id"))).all()
    bound = await _node_series(db)
    signals = await _latest_signals(db, [s for ids in bound.values() for s in ids])
    nodes = []
    for n in node_rows:
        ids = bound.get(n.id, [])
        found = [signals[s] for s in ids if s in signals]
        latest = max(found, key=lambda x: (x.period_start, x.severity == "high"), default=None)
        nodes.append(
            NodeOut(
                id=n.id,
                name=n.name,
                kind=n.kind,
                country=n.country,
                description=n.description,
                series_ids=ids,
                latest_signal=latest,
            )
        )
    names = {n.id: n.name for n in node_rows}
    evidence_rows = (
        await db.execute(
            text(
                "SELECT x.edge_id, v.* FROM causal_edge_evidence x "
                "JOIN causal_evidence v ON v.id = x.evidence_id ORDER BY v.id"
            )
        )
    ).all()
    by_edge: dict[str, list[EvidenceOut]] = {}
    for v in evidence_rows:
        by_edge.setdefault(v.edge_id, []).append(
            EvidenceOut(
                id=v.id,
                title=v.title,
                publisher=v.publisher,
                url=v.url,
                accessed_on=v.accessed_on,
                quotes=list(v.quotes),
                last_checked_at=v.last_checked_at,
                last_check_ok=v.last_check_ok,
            )
        )
    edge_rows = (await db.execute(text("SELECT * FROM causal_edges_published ORDER BY id"))).all()
    version = await db.scalar(text("SELECT max(rules_version) FROM causal_edges"))
    return ImpactGraph(
        rules_version=version,
        nodes=nodes,
        edges=[_edge_out(r, names, by_edge.get(r.id, [])) for r in edge_rows],
    )


def chains(
    g: ImpactGraph,
    start: str,
    *,
    direction: Literal["downstream", "upstream"] = "downstream",
    depth: int = MAX_DEPTH,
    limit: int = 12,
) -> list[Chain]:
    """Every simple path of 1..depth edges from `start`, keeping maximal ones (a path that only
    extends to a longer listed one is dropped), ranked by weakest confidence then soonest."""
    depth = max(1, min(depth, PLACE_DEPTH))
    names = {n.id: n.name for n in g.nodes}
    nxt: dict[str, list[EdgeOut]] = {}
    for e in g.edges:
        key = e.from_node if direction == "downstream" else e.to_node
        nxt.setdefault(key, []).append(e)
    found: list[list[EdgeOut]] = []

    def walk(node: str, path: list[EdgeOut], seen: set[str]) -> None:
        extended = False
        if len(path) < depth:
            for e in nxt.get(node, []):
                other = e.to_node if direction == "downstream" else e.from_node
                if other in seen:  # cycle protection
                    continue
                extended = True
                walk(other, [*path, e], seen | {other})
        if path and not extended:
            found.append(path)

    walk(start, [], {start})
    out: list[Chain] = []
    for path in found:
        nodes = [start]
        for e in path:
            nodes.append(e.to_node if direction == "downstream" else e.from_node)
        ordered = nodes if direction == "downstream" else list(reversed(nodes))
        steps = path if direction == "downstream" else list(reversed(path))
        weakest = min(path, key=lambda e: CONFIDENCE_RANK[e.confidence.value]).confidence
        out.append(
            Chain(
                node_ids=ordered,
                edge_ids=[e.id for e in steps],
                steps=steps,
                weakest_confidence=weakest,
                lag_days_min=sum(e.lag_days_min for e in path),
                lag_days_max=sum(e.lag_days_max for e in path),
                summary=" → ".join(names[n] for n in ordered),
            )
        )
    out.sort(
        key=lambda c: (-CONFIDENCE_RANK[c.weakest_confidence.value], c.lag_days_min, len(c.steps))
    )
    return out[:limit]


async def for_node(
    db: AsyncSession, node_id: str, direction: Literal["downstream", "upstream"], depth: int
) -> list[Chain]:
    g = await graph(db)
    if node_id not in {n.id for n in g.nodes}:
        raise NotFoundError("There is no such node in the impact graph.")
    return chains(g, node_id, direction=direction, depth=depth)


async def for_series(db: AsyncSession, series_id: UUID) -> SeriesImpact:
    g = await graph(db)
    mine = [n for n in g.nodes if series_id in n.series_ids]
    down: list[Chain] = []
    up: list[Chain] = []
    for n in mine:
        down += chains(g, n.id, direction="downstream", depth=MAX_DEPTH, limit=8)
        up += chains(g, n.id, direction="upstream", depth=2, limit=6)
    return SeriesImpact(nodes=mine, downstream=down, upstream=up)


async def for_entity(db: AsyncSession, entity_id: UUID) -> SeriesImpact:
    """Place -> upstream, and what it affects: the causal factors tied to a map entity (a
    chokepoint, state or company by its own link; a country by its factors' country code), with
    the chains that lead to them and from them. Only visible entities are looked up."""
    found = (
        await db.execute(
            text(
                """
                SELECT e.type_id, iso.value AS iso2 FROM entities e
                  JOIN sources_visible s ON s.id = e.source_id
                  LEFT JOIN entity_external_ids iso ON iso.entity_id = e.id
                       AND iso.scheme = 'iso3166_1_alpha2'
                 WHERE e.id = :id
                """
            ),
            {"id": entity_id},
        )
    ).first()
    if found is None:
        return SeriesImpact(nodes=[], downstream=[], upstream=[])
    linked = set(
        (
            await db.execute(
                text("SELECT id FROM causal_nodes WHERE entity_id = :id"), {"id": entity_id}
            )
        ).scalars()
    )
    g = await graph(db)
    mine = [
        n
        for n in g.nodes
        if n.id in linked or (found.type_id == "country" and found.iso2 and n.country == found.iso2)
    ]
    down: list[Chain] = []
    up: list[Chain] = []
    for n in mine:
        down += chains(g, n.id, direction="downstream", depth=PLACE_DEPTH, limit=6)
        up += chains(g, n.id, direction="upstream", depth=PLACE_DEPTH, limit=12)
    kinds = {n.id: n.kind for n in g.nodes}
    # Chains that start at a chokepoint or event first: they answer "what is this exposed to".
    up.sort(key=lambda c: kinds.get(c.node_ids[0]) not in ("place", "event"))
    return SeriesImpact(nodes=mine, downstream=_unique(down)[:12], upstream=_unique(up)[:12])


def _unique(chains_: list[Chain]) -> list[Chain]:
    """Drop a chain already listed (two linked factors can share one)."""
    seen: set[tuple[str, ...]] = set()
    out: list[Chain] = []
    for c in chains_:
        key = tuple(c.edge_ids)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


# ---------------------------------------------------------------------------- candidates


async def suggest_candidates(db: AsyncSession, *, min_abs_r: float = 0.5) -> int:
    """Strong, stable statistical relationships between two nodes with no curated edge become
    review items; returns how many await review. Decided items keep their decision; nothing is
    ever published from here."""
    bound = await _node_series(db)
    node_of: dict[UUID, list[str]] = {}
    for node, ids in bound.items():
        for s in ids:
            node_of.setdefault(s, []).append(node)
    edges = {
        (r.from_node, r.to_node)
        for r in (await db.execute(text("SELECT from_node, to_node FROM causal_edges"))).all()
    }
    rels = (
        await db.execute(
            text(
                "SELECT * FROM series_relationships WHERE status = 'discovered' AND stable "
                "AND abs(r_pearson) >= :r AND NOT methods_disagree"
            ),
            {"r": min_abs_r},
        )
    ).all()
    for r in rels:
        leader, follower = (
            (r.leader_series_id, r.follower_series_id)
            if (r.lag or 0) >= 0
            else (r.follower_series_id, r.leader_series_id)
        )
        for a in node_of.get(leader, []):
            for b in node_of.get(follower, []):
                if a == b or (a, b) in edges or (b, a) in edges:
                    continue
                await db.execute(
                    text(
                        """
                        INSERT INTO relationship_candidates (leader_series_id, follower_series_id,
                          from_node, to_node, r_pearson, lag, frequency, n)
                        VALUES (:l, :f, :a, :b, :r, :lag, :freq, :n)
                        ON CONFLICT (from_node, to_node) DO UPDATE SET
                          leader_series_id = EXCLUDED.leader_series_id,
                          follower_series_id = EXCLUDED.follower_series_id,
                          r_pearson = EXCLUDED.r_pearson, lag = EXCLUDED.lag,
                          frequency = EXCLUDED.frequency, n = EXCLUDED.n,
                          suggested_at = now()
                        WHERE relationship_candidates.status = 'pending'
                        """
                    ),
                    {
                        "l": leader,
                        "f": follower,
                        "a": a,
                        "b": b,
                        "r": r.r_pearson,
                        "lag": abs(r.lag or 0),
                        "freq": r.frequency,
                        "n": r.n,
                    },
                )
    pending = await db.scalar(
        text("SELECT count(*) FROM relationship_candidates WHERE status = 'pending'")
    )
    return int(pending or 0)


class CandidateOut(_Out):
    id: UUID
    from_node: str
    from_name: str
    to_node: str
    to_name: str
    leader_series_id: UUID
    leader_name: str
    follower_series_id: UUID
    follower_name: str
    r_pearson: float
    lag: int
    frequency: str
    n: int
    status: str
    note: str | None
    decided_at: datetime | None
    suggested_at: datetime
    statistical_sentence: str  # how it may be described today: statistically, never causally


async def candidates(db: AsyncSession, status: str | None) -> list[CandidateOut]:
    rows = (
        await db.execute(
            text(
                """
                SELECT c.*, a.name AS from_name, b.name AS to_name, l.name AS leader_name,
                       f.name AS follower_name
                  FROM relationship_candidates c
                  JOIN causal_nodes a ON a.id = c.from_node
                  JOIN causal_nodes b ON b.id = c.to_node
                  JOIN series l ON l.id = c.leader_series_id
                  JOIN series f ON f.id = c.follower_series_id
                 WHERE CAST(:st AS text) IS NULL OR c.status = :st
                 ORDER BY c.status = 'pending' DESC, abs(c.r_pearson) DESC
                """
            ),
            {"st": status},
        )
    ).all()
    stat = phrase_for(RelationshipClass.STATISTICAL, Confidence.HIGH)
    return [
        CandidateOut(
            id=r.id,
            from_node=r.from_node,
            from_name=r.from_name,
            to_node=r.to_node,
            to_name=r.to_name,
            leader_series_id=r.leader_series_id,
            leader_name=r.leader_name,
            follower_series_id=r.follower_series_id,
            follower_name=r.follower_name,
            r_pearson=r.r_pearson,
            lag=r.lag,
            frequency=r.frequency,
            n=r.n,
            status=r.status,
            note=r.note,
            decided_at=r.decided_at,
            suggested_at=r.suggested_at,
            statistical_sentence=stat.sentence(
                r.leader_name, r.follower_name, inverse=r.r_pearson < 0
            ),
        )
        for r in rows
    ]


async def decide(
    db: AsyncSession,
    candidate_id: UUID,
    decision: Literal["accepted_for_curation", "rejected"],
    note: str | None,
    user_id: UUID | None,
) -> None:
    """A curator's decision. Accepting does not create an edge: it marks the pair for a human to
    write an evidenced rule in data/causal/rules.yaml."""
    done = await db.execute(
        text(
            "UPDATE relationship_candidates SET status = :d, note = :n, decided_by = :u, "
            "decided_at = now() WHERE id = :id"
        ),
        {"d": decision, "n": note, "u": user_id, "id": candidate_id},
    )
    if not done.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("There is no such candidate.")
