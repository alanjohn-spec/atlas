# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The curated causal graph (Slice 7 gate: no causal edge without evidence), its traversal
(depth limit, cycle protection, ranking) and its wording."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from atlas_core.causal.rules import RULES_FILE, RuleSet, load_rules
from atlas_core.causal.service import (
    PLACE_DEPTH,
    EdgeOut,
    ImpactGraph,
    NodeOut,
    _edge_out,
    chains,
)
from atlas_core.ontology.reference import load as load_reference
from atlas_core.relationships.wording import Confidence, RelationshipClass, overstates

RULES = load_rules()


def raw() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(RULES_FILE.read_text(encoding="utf-8"))
    return data


def test_the_shipped_rule_set_is_within_the_spec() -> None:
    # The first spec asked for 30-50 curated links; the causation-map plan (docs/CAUSATION_PLAN.md)
    # grows the graph slice by slice. The cap stays, so a bulk import cannot slip in uncurated.
    assert 30 <= len(RULES.edges) <= 200
    assert all(e.evidence for e in RULES.edges)
    assert {e.cls for e in RULES.edges} <= {
        RelationshipClass.DOCUMENTED_CAUSAL,
        RelationshipClass.CAUSAL_HYPOTHESIS,
    }
    for ev in RULES.evidence:
        assert ev.url.startswith("https://")
        assert all(len(q) >= 10 for q in ev.quotes)


def test_an_edge_without_evidence_cannot_be_loaded() -> None:
    data = raw()
    data["edges"][0]["evidence"] = []
    with pytest.raises(ValidationError, match="evidence"):
        RuleSet.model_validate(data)
    data = raw()
    del data["edges"][0]["evidence"]
    with pytest.raises(ValidationError):
        RuleSet.model_validate(data)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["edges"][0].update(evidence=["no-such-source"]), "unknown evidence"),
        (lambda d: d["edges"][0].update(to="nowhere"), "unknown node"),
        (lambda d: d["edges"][0].update(to=d["edges"][0]["from"]), "own node"),
        (lambda d: d["edges"].append({**d["edges"][0], "id": "dup"}), "same two nodes"),
        (lambda d: d["edges"][0].update({"class": "STATISTICAL"}), "class"),
        (lambda d: d["edges"][0].update(lag_days=[30, 0]), "lag_days"),
    ],
)
def test_incoherent_rules_are_refused(change: Any, message: str) -> None:
    data = raw()
    change(data)
    with pytest.raises(ValidationError, match=message):
        RuleSet.model_validate(data)


def test_nodes_bind_to_real_metrics_and_commodities() -> None:
    ref = load_reference()
    metrics = {m.id for m in ref.metrics}
    commodities = {c.key for c in ref.commodities}
    for n in RULES.nodes:
        assert set(n.metrics) <= metrics, n.id
        assert set(n.commodities) <= commodities, n.id
        if n.kind in {"concept", "event"}:
            assert not n.metrics  # ATLAS has no data for these; never pretend otherwise


def edge(eid: str, a: str, b: str, conf: str = "high", lo: int = 0, hi: int = 7) -> EdgeOut:
    row = SimpleNamespace(
        id=eid,
        from_node=a,
        to_node=b,
        relationship_class="DOCUMENTED_CAUSAL",
        sign=1,
        lag_days_min=lo,
        lag_days_max=hi,
        strength="strong",
        scope="US",
        confidence=conf,
        methodology="test",
    )
    names = {x: x.upper() for x in "abcde"}
    return _edge_out(row, names, [])


def node(nid: str) -> NodeOut:
    return NodeOut(
        id=nid,
        name=nid.upper(),
        kind="price",
        country=None,
        description=None,
        series_ids=[],
        latest_signal=None,
    )


def test_traversal_stops_at_depth_and_never_loops() -> None:
    g = ImpactGraph(
        rules_version="t",
        nodes=[node(x) for x in "abcde"],
        edges=[
            edge("ab", "a", "b"),
            edge("bc", "b", "c"),
            edge("ca", "c", "a"),
            edge("cd", "c", "d"),
            edge("de", "d", "e"),
        ],
    )
    found = chains(g, "a", depth=3)
    assert [c.node_ids for c in found] == [["a", "b", "c", "d"]]  # the cycle back to a is cut
    # The hard ceiling is PLACE_DEPTH (a place's view follows a whole chokepoint-to-consumer
    # path); the general views ask for MAX_DEPTH and the API caps the parameter there.
    deep = chains(g, "a", depth=10)
    assert all(len(c.steps) <= PLACE_DEPTH for c in deep)
    assert [c.node_ids for c in deep] == [["a", "b", "c", "d", "e"]]
    up = chains(g, "e", direction="upstream", depth=2)
    assert [c.node_ids for c in up] == [["c", "d", "e"]]
    assert up[0].summary == "C → D → E"


def test_chains_rank_by_weakest_confidence_then_soonest() -> None:
    g = ImpactGraph(
        rules_version="t",
        nodes=[node(x) for x in "abcd"],
        edges=[
            edge("ab", "a", "b", "low"),
            edge("ac", "a", "c", "high", 10, 20),
            edge("ad", "a", "d", "high", 0, 5),
        ],
    )
    assert [c.edge_ids for c in chains(g, "a")] == [["ad"], ["ac"], ["ab"]]
    assert chains(g, "a")[-1].weakest_confidence is Confidence.LOW


def test_every_shipped_edge_is_worded_within_its_class() -> None:
    names = {n.id: n.name for n in RULES.nodes}
    for e in RULES.edges:
        row = SimpleNamespace(
            id=e.id,
            from_node=e.from_,
            to_node=e.to,
            relationship_class=e.relationship_class,
            sign=e.sign,
            lag_days_min=e.lag_days[0],
            lag_days_max=e.lag_days[1],
            strength=e.strength,
            scope=e.scope,
            confidence=e.confidence.value,
            methodology=e.methodology,
        )
        out = _edge_out(row, names, [])
        assert not overstates(out.sentence, e.cls), out.sentence
        assert not overstates(out.direction_text, RelationshipClass.STATISTICAL)
        if e.cls is RelationshipClass.CAUSAL_HYPOTHESIS:
            assert "may affect" in out.sentence or "could possibly affect" in out.sentence
        else:
            assert out.sentence.startswith(("Evidence suggests", "Some evidence suggests"))
    sample = _edge_out(
        SimpleNamespace(
            id="x",
            from_node="crude_benchmarks",
            to_node="india_import_bill",
            relationship_class="DOCUMENTED_CAUSAL",
            sign=1,
            lag_days_min=0,
            lag_days_max=60,
            strength="strong",
            scope="IN",
            confidence="high",
            methodology="m",
        ),
        names,
        [],
    )
    assert sample.sentence == (
        "Evidence suggests a change in crude oil benchmark prices affects "
        "India oil and gas import bill."
    )
    assert sample.timing_text == "usually within 60 days"
    assert date.today() >= min(ev.accessed for ev in RULES.evidence)
