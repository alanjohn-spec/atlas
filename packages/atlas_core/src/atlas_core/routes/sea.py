# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Sea routes between two points, the chokepoints they pass, and what closing one does.

Routing uses `searoute` (Apache-2.0), a shortest-path search over a global maritime network
derived from Eurostat's SeaRoute. It names the passages a route traverses and can avoid any of
them; ATLAS maps those names to its chokepoints (data/routes/chokepoints.yaml, `searoute`).

Two physical rules the library does not know are applied here:
- A VLCC (very large crude carrier, about 2 million barrels) is too large for the Panama Canal
  and, laden, too deep for the Suez Canal, so it sails round the Cape of Good Hope (or Cape
  Horn). Northbound Gulf crude can still reach the Mediterranean through the SUMED pipeline
  (unload at Ain Sukhna, reload at Sidi Kerir); that is a pipeline bypass, modelled with the
  pipeline data, not a sea route.

Days at sea use an assumed service speed per vessel class (`Vessel.knots`), shown with the
result; a real voyage also spends days loading, unloading and waiting.
"""

from __future__ import annotations

import warnings
from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import Literal

import searoute  # type: ignore[import-untyped]  # no type information published
from pydantic import BaseModel, ConfigDict

from atlas_core.ontology.chokepoints import Chokepoint, read_chokepoints

CHOKEPOINTS_FILE = Path(__file__).resolve().parents[5] / "data" / "routes" / "chokepoints.yaml"
ALWAYS_CLOSED = ("northwest",)  # the Northwest Passage is ice-bound for tankers

VesselClass = Literal["vlcc", "suezmax", "aframax", "product_tanker", "lng_carrier"]


class Vessel(BaseModel):
    model_config = ConfigDict(frozen=True)
    name: str
    knots: float
    cannot_use: tuple[str, ...] = ()  # searoute passage names


VESSELS: dict[VesselClass, Vessel] = {
    "vlcc": Vessel(
        name="VLCC (about 2 million barrels)", knots=12.5, cannot_use=("panama", "suez")
    ),
    # The largest ship that fits the Suez Canal laden; too deep for the Panama Canal.
    "suezmax": Vessel(name="Suezmax (about 1 million barrels)", knots=13.0, cannot_use=("panama",)),
    "aframax": Vessel(name="Aframax (about 700,000 barrels)", knots=13.0),
    "product_tanker": Vessel(name="Product tanker", knots=13.0),
    "lng_carrier": Vessel(name="LNG carrier", knots=17.0),
}


class SeaRoute(BaseModel):
    model_config = ConfigDict(frozen=True)
    distance_nm: float
    days: float
    knots: float
    passages: list[str]  # chokepoint keys, in the order the ship meets them
    path: list[tuple[float, float]]  # (lon, lat) points, for drawing


class ClosureEffect(BaseModel):
    model_config = ConfigDict(frozen=True)
    vessel: VesselClass
    closed: list[str]  # chokepoint keys asked to be closed
    normal: SeaRoute | None
    rerouted: SeaRoute | None  # None: no sea route avoids the closure
    affected: bool  # the normal route uses a closed chokepoint
    added_nm: float | None
    added_days: float | None


@cache
def _chokepoints() -> dict[str, Chokepoint]:
    return {c.key: c for c in read_chokepoints(CHOKEPOINTS_FILE).chokepoints}


def passage_of(key: str) -> str:
    c = _chokepoints().get(key)
    if c is None or c.searoute is None:
        raise ValueError(f"{key} is not a chokepoint the router can close")
    return c.searoute


def closable() -> list[str]:
    """Chokepoint keys the router can close."""
    return [k for k, c in _chokepoints().items() if c.searoute]


@cache
def _route(
    origin: tuple[float, float],
    destination: tuple[float, float],
    avoid: frozenset[str],
    knots: float,
) -> SeaRoute | None:
    by_passage = {c.searoute: k for k, c in _chokepoints().items() if c.searoute}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # "no path found" is an answer here, not a warning
        feature = searoute.searoute(
            origin,
            destination,
            units="naut",
            restrictions=sorted(avoid),
            return_passages=True,
        )
    distance = float(feature.properties.get("length") or 0)
    if distance <= 0:
        return None
    coords = [(float(x), float(y)) for x, y in feature.geometry["coordinates"]]
    passed = [
        by_passage[p] for p in feature.properties.get("traversed_passages", []) if p in by_passage
    ]
    return SeaRoute(
        distance_nm=round(distance, 1),
        days=round(distance / knots / 24, 1),
        knots=knots,
        passages=sorted(passed, key=lambda k: _position_on(coords, _chokepoints()[k])),
        path=[(round(x, 3), round(y, 3)) for x, y in coords],
    )


def _position_on(path: list[tuple[float, float]], c: Chokepoint) -> int:
    """Index of the path point nearest the chokepoint: passages in the order a ship meets them."""
    return min(
        range(len(path)), key=lambda i: (path[i][0] - c.lon) ** 2 + (path[i][1] - c.lat) ** 2
    )


def route(
    origin: tuple[float, float],
    destination: tuple[float, float],
    *,
    vessel: VesselClass = "vlcc",
    closed: Iterable[str] = (),
) -> SeaRoute | None:
    """The shortest sea route for `vessel` avoiding the `closed` chokepoint keys; None if none."""
    v = VESSELS[vessel]
    avoid = frozenset({*ALWAYS_CLOSED, *v.cannot_use, *(passage_of(k) for k in closed)})
    return _route(origin, destination, avoid, v.knots)


def closure_effect(
    origin: tuple[float, float],
    destination: tuple[float, float],
    closed: Iterable[str],
    *,
    vessel: VesselClass = "vlcc",
) -> ClosureEffect:
    shut = sorted(set(closed))
    normal = route(origin, destination, vessel=vessel)
    affected = normal is not None and bool(set(normal.passages) & set(shut))
    rerouted = route(origin, destination, vessel=vessel, closed=shut) if affected else normal
    added_nm = added_days = None
    if normal is not None and rerouted is not None:
        added_nm = round(rerouted.distance_nm - normal.distance_nm, 1)
        added_days = round(rerouted.days - normal.days, 1)
    return ClosureEffect(
        vessel=vessel,
        closed=shut,
        normal=normal,
        rerouted=rerouted,
        affected=affected,
        added_nm=added_nm,
        added_days=added_days,
    )
