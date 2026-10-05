# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The curated causal rule set (data/causal/rules.yaml), validated on load.

An edge without evidence, an edge that names an unknown node or evidence item, a statistical
class, a self-loop or a duplicate is a load error: the rule set cannot be published that way.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from atlas_core.relationships.wording import Confidence, RelationshipClass

RULES_FILE = Path(__file__).resolve().parents[5] / "data" / "causal" / "rules.yaml"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Evidence(_Strict):
    id: str
    title: str
    publisher: str
    url: str = Field(pattern=r"^https://")
    accessed: date
    quotes: list[str] = Field(min_length=1)


NodeKind = Literal[
    "price", "stock", "flow", "concept", "event", "place", "asset", "company", "consumer", "gate"
]
EdgeType = Literal[
    "influences",
    "supplies",
    "transits",
    "stores",
    "prices_into",
    "gated_by",
    "exposes",
    "substitutes_for",
    "grade_compatible",
]


class EntityRef(_Strict):
    """The map entity a node stands for, by external id (e.g. portwatch chokepoint6)."""

    scheme: str
    value: str


class Param(_Strict):
    """A magnitude the propagation engine uses, as a range from a cited source. `low` and `high`
    are the plausible bounds, not a confidence interval unless the note says so."""

    low: float
    high: float
    unit: str  # e.g. "ratio", "% per 1% of world supply", "days", "mb/d", "share"
    evidence: str  # evidence id the range comes from
    note: str = ""

    @model_validator(mode="after")
    def _ordered(self) -> Param:
        if self.low > self.high:
            raise ValueError("a range needs low <= high")
        return self


class Node(_Strict):
    id: str
    name: str
    kind: NodeKind
    country: str | None = None
    entity: EntityRef | None = None
    metrics: list[str] = Field(default_factory=list)
    commodities: list[str] = Field(default_factory=list)  # limit to these commodity keys
    description: str | None = None


class Edge(_Strict):
    id: str
    from_: str = Field(alias="from")
    to: str
    relationship_class: Literal["DOCUMENTED_CAUSAL", "CAUSAL_HYPOTHESIS"] = Field(alias="class")
    sign: Literal[1, -1]
    lag_days: tuple[int, int]
    strength: Literal["strong", "moderate", "weak"]
    scope: str
    confidence: Confidence
    methodology: str
    evidence: list[str] = Field(min_length=1)  # no evidence, no edge
    type: EdgeType = "influences"
    params: dict[str, Param] = Field(default_factory=dict)
    valid_from: date | None = None
    valid_to: date | None = None

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    @model_validator(mode="after")
    def _shape(self) -> Edge:
        if self.from_ == self.to:
            raise ValueError(f"{self.id}: an edge cannot point at its own node")
        if not 0 <= self.lag_days[0] <= self.lag_days[1]:
            raise ValueError(f"{self.id}: lag_days must be [min, max] with 0 <= min <= max")
        return self

    @property
    def cls(self) -> RelationshipClass:
        return RelationshipClass(self.relationship_class)


class RuleSet(_Strict):
    version: str
    evidence: list[Evidence]
    nodes: list[Node]
    edges: list[Edge]

    @model_validator(mode="after")
    def _coherent(self) -> RuleSet:
        nodes = {n.id for n in self.nodes}
        evidence = {e.id for e in self.evidence}
        for kind, ids in (
            ("node", [n.id for n in self.nodes]),
            ("edge", [e.id for e in self.edges]),
            ("evidence", [e.id for e in self.evidence]),
        ):
            if len(ids) != len(set(ids)):
                raise ValueError(f"duplicate {kind} ids")
        pairs: set[tuple[str, str]] = set()
        for e in self.edges:
            if e.from_ not in nodes or e.to not in nodes:
                raise ValueError(f"{e.id}: unknown node")
            missing = [x for x in e.evidence if x not in evidence]
            if missing:
                raise ValueError(f"{e.id}: unknown evidence {missing}")
            for name, p in e.params.items():
                if p.evidence not in e.evidence:
                    raise ValueError(f"{e.id}: parameter {name} cites evidence the edge does not")
            if (e.from_, e.to) in pairs:
                raise ValueError(f"{e.id}: a second edge between the same two nodes")
            pairs.add((e.from_, e.to))
        return self


def load_rules(path: Path = RULES_FILE) -> RuleSet:
    return RuleSet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
