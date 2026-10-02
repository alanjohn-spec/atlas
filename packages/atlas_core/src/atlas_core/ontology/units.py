# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Unit conversion: a first-class, tested service (Part 4).

Conversions form a graph; a path is found breadth-first, multiplying factors (inverse
edges divide). Commodity-specific edges (barrels per tonne of crude) are used only when
the caller names that commodity, and any conversion that used an approximate factor says
so, so the UI can label it.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from functools import cache

from atlas_core.errors import InvalidInputError
from atlas_core.ontology.reference import Reference, UnitSpec
from atlas_core.ontology.reference import load as load_reference


@dataclass(frozen=True, slots=True)
class Edge:
    to: str
    factor: float
    commodity: str | None
    approximate: bool
    citation: str


@dataclass(frozen=True, slots=True)
class Conversion:
    value: float
    from_unit: str
    to_unit: str
    factor: float
    approximate: bool
    citations: tuple[str, ...]


class UnitRegistry:
    def __init__(self, reference: Reference) -> None:
        self.units: dict[str, UnitSpec] = {u.id: u for u in reference.units.units}
        self._parent: dict[str, str | None] = {c.key: c.parent for c in reference.commodities}
        self._edges: dict[str, list[Edge]] = {u: [] for u in self.units}
        for c in reference.units.conversions:
            self._edges[c.from_].append(
                Edge(c.to, c.factor, c.commodity, c.approximate, c.citation)
            )
            self._edges[c.to].append(
                Edge(c.from_, 1.0 / c.factor, c.commodity, c.approximate, c.citation)
            )

    def convert(
        self, value: float, from_unit: str, to_unit: str, *, commodity: str | None = None
    ) -> Conversion:
        for unit in (from_unit, to_unit):
            if unit not in self.units:
                raise InvalidInputError(f"Unknown unit: {unit}.")
        if from_unit == to_unit:
            return Conversion(value, from_unit, to_unit, 1.0, False, ())
        if commodity is not None and commodity not in self._parent:
            raise InvalidInputError(f"Unknown commodity: {commodity}.")
        path = self._path(from_unit, to_unit, self._lineage(commodity))
        if path is None:
            hint = "" if commodity else " Some conversions need the commodity (e.g. crude_oil)."
            raise InvalidInputError(
                f"Cannot convert {self.units[from_unit].name} to {self.units[to_unit].name}.{hint}"
            )
        factor = 1.0
        for edge in path:
            factor *= edge.factor
        return Conversion(
            value=value * factor,
            from_unit=from_unit,
            to_unit=to_unit,
            factor=factor,
            approximate=any(e.approximate for e in path),
            citations=tuple(dict.fromkeys(e.citation for e in path)),
        )

    def _lineage(self, commodity: str | None) -> frozenset[str]:
        """A grade inherits its parent's factors: WTI converts like crude oil."""
        found: list[str] = []
        while commodity is not None:
            found.append(commodity)
            commodity = self._parent[commodity]
        return frozenset(found)

    def _path(self, start: str, goal: str, lineage: frozenset[str]) -> list[Edge] | None:
        queue: deque[tuple[str, list[Edge]]] = deque([(start, [])])
        seen = {start}
        while queue:
            unit, path = queue.popleft()
            for edge in self._edges[unit]:
                if edge.commodity is not None and edge.commodity not in lineage:
                    continue
                if edge.to in seen:
                    continue
                if edge.to == goal:
                    return [*path, edge]
                seen.add(edge.to)
                queue.append((edge.to, [*path, edge]))
        return None


@cache
def registry() -> UnitRegistry:
    return UnitRegistry(load_reference())
