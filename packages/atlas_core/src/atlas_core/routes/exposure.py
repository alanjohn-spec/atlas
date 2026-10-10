# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Route exposure: the share of each importer's crude oil or LNG that passes each chokepoint.

Computed for each commodity in COMMODITIES (crude oil routed for a Suezmax, LNG for an LNG
carrier) from its own UN Comtrade dataset. Crude oil (plan C12) is described below; LNG works the
same way without pipeline pairs.

For an importer, every origin's tonnes (UN Comtrade, the last `MONTHS` months it reported up to
February 2026, before the Hormuz closure changed who bought from whom) are
split across the origin's export ports and the importer's import ports in proportion to their
tanker tonnage (PortWatch, data/routes/ports.yaml), each port pair is routed for a Suezmax (the
largest tanker that fits Suez laden), and the tonnes are added to every chokepoint the route
passes. Origin-importer pairs that move mainly by pipeline are counted as 'pipeline', not
routed. Shares are of the routed and pipeline total, so they say "of this country's crude
imports, x% passed Hormuz". An estimate, labelled as one: Comtrade records the country of
origin, not the loading port, and port weights are annual tanker tonnage of all cargoes."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.ports import PortsFile
from atlas_core.routes.sea import VesselClass, closable, route

MONTHS = 12
# Exposure is the normal pattern, so windows end before the 2026 Hormuz closure distorted it.
BASELINE_END = date(2026, 2, 1)
MAX_PORTS = 4  # per country side: the busiest tanker ports
COVER = 0.9  # ...until they hold 90% of the country's tanker tonnage
SOURCE = "un_comtrade"
# Pairs whose crude moves mainly by pipeline (then no sea route applies).
PIPELINE_PAIRS = {
    ("USA", "CAN"),  # Canadian crude reaches US refiners mostly by pipeline
    ("CHN", "RUS"),  # ESPO pipeline and its Skovorodino-Mohe spur carry most of it
    ("CHN", "KAZ"),  # Kazakhstan-China pipeline
    ("DEU", "RUS"),  # Druzhba (historical flows in the window)
    ("POL", "RUS"),  # Druzhba (historical flows in the window)
}
# commodity -> (Comtrade dataset, vessel it is routed for, origin-importer pipeline pairs)
COMMODITIES: dict[str, tuple[str, VesselClass, set[tuple[str, str]]]] = {
    "crude": ("comtrade_crude_imports", "suezmax", PIPELINE_PAIRS),
    "lng": ("comtrade_lng_imports", "lng_carrier", set()),
}


@dataclass(frozen=True)
class Leg:
    """One routed share of a flow: from an export port to an import port."""

    origin: tuple[float, float]
    destination: tuple[float, float]
    kt: float
    days: float
    passages: tuple[str, ...]


@dataclass(frozen=True)
class Exposure:
    importer: str  # ISO3
    period_from: date
    period_to: date
    total_kt: float
    by_passage: dict[str, float]  # chokepoint key or 'pipeline' / 'unrouted' -> kt
    legs: tuple[Leg, ...] = ()
    by_origin: dict[str, dict[str, float]] | None = None  # origin ISO3 -> passage -> kt


@dataclass(frozen=True)
class Closure:
    passage: str
    crude_kt: float  # through it over the window
    rerouted_kt: float
    blocked_kt: float  # no sea route avoids it
    added_days: float  # tonne-weighted over the rerouted crude
    base_days: float = 0.0  # tonne-weighted normal voyage days of what passes it


def closures(exposures: list[Exposure], vessel: VesselClass = "suezmax") -> list[Closure]:
    """For each chokepoint the router can close: of the crude through it, what reroutes (and how
    many days longer it sails) and what has no sea route left."""
    out: list[Closure] = []
    for passage in closable():
        through = [leg for ex in exposures for leg in ex.legs if passage in leg.passages]
        rerouted = blocked = weighted = base = 0.0
        for leg in through:
            base += leg.kt * leg.days
            alt = route(leg.origin, leg.destination, vessel=vessel, closed=[passage])
            if alt is None:
                blocked += leg.kt
            else:
                rerouted += leg.kt
                weighted += leg.kt * max(alt.days - leg.days, 0.0)
        if through:
            out.append(
                Closure(
                    passage=passage,
                    crude_kt=rerouted + blocked,
                    rerouted_kt=rerouted,
                    blocked_kt=blocked,
                    added_days=weighted / rerouted if rerouted else 0.0,
                    base_days=base / (rerouted + blocked) if rerouted + blocked else 0.0,
                )
            )
    return out


FLEET = "fleet"  # the route_closures row for every routed flow, closed or not


def fleet(exposures: list[Exposure]) -> Closure:
    """Every routed leg: its tonnes and tonne-weighted normal voyage days, the yardstick for a
    detour's extra tanker-days (completion plan E13)."""
    legs = [leg for ex in exposures for leg in ex.legs]
    kt = sum(leg.kt for leg in legs)
    days = sum(leg.kt * leg.days for leg in legs) / kt if kt else 0.0
    return Closure(
        passage=FLEET, crude_kt=kt, rerouted_kt=0.0, blocked_kt=0.0, added_days=0.0, base_days=days
    )


def _weights(ports: PortsFile, country: str, side: str) -> list[tuple[tuple[float, float], float]]:
    """[(lon, lat), weight] for a country's busiest tanker ports on one side (exp or imp)."""
    rows = sorted(
        ((p, p.exp_t if side == "exp" else p.imp_t) for p in ports.ports if p.country == country),
        key=lambda pw: -pw[1],
    )
    rows = [(p, w) for p, w in rows if w > 0]
    total = sum(w for _, w in rows)
    picked: list[tuple[tuple[float, float], float]] = []
    acc = 0.0
    for p, w in rows[:MAX_PORTS]:
        picked.append(((p.lon, p.lat), w))
        acc += w
        if acc >= COVER * total:
            break
    norm = sum(w for _, w in picked)
    return [(xy, w / norm) for xy, w in picked] if norm else []


def exposure_of(
    importer: str,
    flows: dict[str, float],
    ports: PortsFile,
    period: tuple[date, date],
    *,
    vessel: VesselClass = "suezmax",
    pipeline_pairs: set[tuple[str, str]] = PIPELINE_PAIRS,
) -> Exposure:
    by: dict[str, float] = defaultdict(float)
    by_origin: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    legs: list[Leg] = []
    into = _weights(ports, importer, "imp")
    for origin, kt in flows.items():
        by_origin[origin]["total"] += kt
        if (importer, origin) in pipeline_pairs:
            by["pipeline"] += kt
            by_origin[origin]["pipeline"] += kt
            continue
        out = _weights(ports, origin, "exp")
        if not out or not into:
            by["unrouted"] += kt
            by_origin[origin]["unrouted"] += kt
            continue
        for o_xy, o_w in out:
            for i_xy, i_w in into:
                leg = route(o_xy, i_xy, vessel=vessel)
                part = kt * o_w * i_w
                if leg is None:
                    by["unrouted"] += part
                    by_origin[origin]["unrouted"] += part
                    continue
                for passage in leg.passages:
                    by[passage] += part
                    by_origin[origin][passage] += part
                legs.append(Leg(o_xy, i_xy, part, leg.days, tuple(leg.passages)))
    return Exposure(
        importer=importer,
        period_from=period[0],
        period_to=period[1],
        total_kt=sum(flows.values()),
        by_passage=dict(by),
        legs=tuple(legs),
        by_origin={o: dict(p) for o, p in by_origin.items()},
    )


async def compute(db: AsyncSession, ports: PortsFile) -> dict[str, int]:
    """Recompute every importer's and exporter's exposure, for each commodity."""
    out: dict[str, int] = {}
    for commodity in COMMODITIES:
        for k, v in (await _compute(db, ports, commodity)).items():
            out[f"{commodity}_{k}"] = v
    return out


async def _compute(db: AsyncSession, ports: PortsFile, commodity: str) -> dict[str, int]:
    """One commodity's exposure from the last MONTHS months of its Comtrade flows."""
    dataset, vessel, pipeline_pairs = COMMODITIES[commodity]
    rows = (
        await db.execute(
            text(
                """
                WITH last AS (
                  SELECT x.entity_id, max(o.period_start) AS m
                    FROM series x JOIN observations_current o ON o.series_id = x.id
                   WHERE x.dataset_id = :dataset AND o.period_start <= :until
                   GROUP BY x.entity_id
                )
                SELECT x.entity_id, x.source_key, last.m, sum(o.value) AS kt,
                       min(o.period_start) AS first
                  FROM series x JOIN last ON last.entity_id = x.entity_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.dataset_id = :dataset
                   AND o.period_start > last.m - make_interval(months => :months)
                   AND o.period_start <= last.m
                 GROUP BY x.entity_id, x.source_key, last.m
                """
            ),
            {"months": MONTHS, "until": BASELINE_END, "dataset": dataset},
        )
    ).all()
    by_importer: dict[tuple[object, str], dict[str, float]] = defaultdict(dict)
    periods: dict[object, tuple[date, date]] = {}
    for r in rows:
        importer, origin = r.source_key.split("<")
        by_importer[(r.entity_id, importer)][origin] = float(r.kt)
        first, last = periods.get(r.entity_id, (r.first, r.m))
        periods[r.entity_id] = (min(first, r.first), max(last, r.m))
    stored = 0
    computed: list[Exposure] = []
    for (entity_id, importer), flows in by_importer.items():
        ex = exposure_of(
            importer,
            flows,
            ports,
            periods[entity_id],
            vessel=vessel,
            pipeline_pairs=pipeline_pairs,
        )
        computed.append(ex)
        await db.execute(
            text(
                "DELETE FROM route_exposure WHERE country_id = :i AND side = 'import' "
                "AND commodity = :c"
            ),
            {"i": entity_id, "c": commodity},
        )
        for passage, kt in ex.by_passage.items():
            await db.execute(
                text(
                    """
                    INSERT INTO route_exposure (country_id, commodity, side, passage,
                      period_from, period_to, crude_kt, share, source_id)
                    VALUES (:i, :c, 'import', :p, :a, :b, :kt, :share, :s)
                    """
                ),
                {
                    "i": entity_id,
                    "p": passage,
                    "a": ex.period_from,
                    "b": ex.period_to,
                    "kt": kt,
                    "share": min(kt / ex.total_kt, 1.0) if ex.total_kt else 0.0,
                    "s": SOURCE,
                    "c": commodity,
                },
            )
        stored += 1
    exporters = await _store_exports(db, computed, commodity)
    found = [*closures(computed, vessel), fleet(computed)]
    await db.execute(text("DELETE FROM route_closures WHERE commodity = :c"), {"c": commodity})
    if computed:
        first = min(ex.period_from for ex in computed)
        last = max(ex.period_to for ex in computed)
        for c in found:
            await db.execute(
                text(
                    """
                    INSERT INTO route_closures (commodity, passage, crude_kt, rerouted_kt,
                      blocked_kt, added_days, base_days, importers, period_from, period_to,
                      source_id)
                    VALUES (:c, :p, :kt, :r, :b, :d, :base, :n, :a, :z, :s)
                    """
                ),
                {
                    "p": c.passage,
                    "kt": c.crude_kt,
                    "r": c.rerouted_kt,
                    "b": c.blocked_kt,
                    "d": c.added_days,
                    "base": c.base_days,
                    "n": len(computed),
                    "a": first,
                    "z": last,
                    "s": SOURCE,
                    "c": commodity,
                },
            )
    return {"importers": stored, "exporters": exporters, "closures": len(found)}


async def _store_exports(db: AsyncSession, computed: list[Exposure], commodity: str) -> int:
    """The export side: each origin's crude (to the importers routed) by the passages it uses."""
    totals: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for ex in computed:
        for origin, passages in (ex.by_origin or {}).items():
            for passage, kt in passages.items():
                totals[origin][passage] += kt
    ids = {
        r.value: r.entity_id
        for r in (
            await db.execute(
                text(
                    "SELECT value, entity_id FROM entity_external_ids "
                    "WHERE scheme = 'iso3166_1_alpha3' AND value = ANY(:v)"
                ),
                {"v": list(totals)},
            )
        ).all()
    }
    await db.execute(
        text("DELETE FROM route_exposure WHERE side = 'export' AND commodity = :c"),
        {"c": commodity},
    )
    first = min(ex.period_from for ex in computed)
    last = max(ex.period_to for ex in computed)
    stored = 0
    for origin, passages in totals.items():
        total = passages.pop("total", 0.0)
        if origin not in ids or total <= 0:
            continue
        for passage, kt in passages.items():
            await db.execute(
                text(
                    """
                    INSERT INTO route_exposure (country_id, commodity, side, passage,
                      period_from, period_to, crude_kt, share, source_id)
                    VALUES (:i, :c, 'export', :p, :a, :b, :kt, :share, :s)
                    """
                ),
                {
                    "i": ids[origin],
                    "p": passage,
                    "a": first,
                    "b": last,
                    "kt": kt,
                    "share": min(kt / total, 1.0),
                    "s": SOURCE,
                    "c": commodity,
                },
            )
        # A row with the passage 'total' keeps the exporter's routed total for ranking.
        await db.execute(
            text(
                """
                INSERT INTO route_exposure (country_id, commodity, side, passage, period_from,
                  period_to, crude_kt, share, source_id)
                VALUES (:i, :c, 'export', 'total', :a, :b, :kt, 1, :s)
                """
            ),
            {"i": ids[origin], "a": first, "b": last, "kt": total, "s": SOURCE, "c": commodity},
        )
        stored += 1
    return stored
