# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Route exposure: the share of each importer's crude that passes each chokepoint (plan C12).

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
from atlas_core.routes.sea import route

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


@dataclass(frozen=True)
class Exposure:
    importer: str  # ISO3
    period_from: date
    period_to: date
    total_kt: float
    by_passage: dict[str, float]  # chokepoint key or 'pipeline' / 'unrouted' -> kt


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
    importer: str, flows: dict[str, float], ports: PortsFile, period: tuple[date, date]
) -> Exposure:
    by: dict[str, float] = defaultdict(float)
    into = _weights(ports, importer, "imp")
    for origin, kt in flows.items():
        if (importer, origin) in PIPELINE_PAIRS:
            by["pipeline"] += kt
            continue
        out = _weights(ports, origin, "exp")
        if not out or not into:
            by["unrouted"] += kt
            continue
        for o_xy, o_w in out:
            for i_xy, i_w in into:
                leg = route(o_xy, i_xy, vessel="suezmax")
                part = kt * o_w * i_w
                if leg is None:
                    by["unrouted"] += part
                    continue
                for passage in leg.passages:
                    by[passage] += part
    return Exposure(
        importer=importer,
        period_from=period[0],
        period_to=period[1],
        total_kt=sum(flows.values()),
        by_passage=dict(by),
    )


async def compute(db: AsyncSession, ports: PortsFile) -> dict[str, int]:
    """Recompute every importer's exposure from the last MONTHS months of Comtrade flows."""
    rows = (
        await db.execute(
            text(
                """
                WITH last AS (
                  SELECT x.entity_id, max(o.period_start) AS m
                    FROM series x JOIN observations_current o ON o.series_id = x.id
                   WHERE x.dataset_id = 'comtrade_crude_imports' AND o.period_start <= :until
                   GROUP BY x.entity_id
                )
                SELECT x.entity_id, x.source_key, last.m, sum(o.value) AS kt,
                       min(o.period_start) AS first
                  FROM series x JOIN last ON last.entity_id = x.entity_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.dataset_id = 'comtrade_crude_imports'
                   AND o.period_start > last.m - make_interval(months => :months)
                   AND o.period_start <= last.m
                 GROUP BY x.entity_id, x.source_key, last.m
                """
            ),
            {"months": MONTHS, "until": BASELINE_END},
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
    for (entity_id, importer), flows in by_importer.items():
        ex = exposure_of(importer, flows, ports, periods[entity_id])
        await db.execute(
            text("DELETE FROM route_exposure WHERE importer_id = :i"), {"i": entity_id}
        )
        for passage, kt in ex.by_passage.items():
            await db.execute(
                text(
                    """
                    INSERT INTO route_exposure (importer_id, passage, period_from, period_to,
                      crude_kt, share, source_id)
                    VALUES (:i, :p, :a, :b, :kt, :share, :s)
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
                },
            )
        stored += 1
    return {"importers": stored}
