# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Freight pressure (completion plan E13): the tanker-days a closure needs against normal, from
ATLAS's own routing of the crude it routes (route_closures, written by `atlas routes exposure`).

For each closed chokepoint, the rerouted crude sails `added_days` longer (tonne-weighted), so it
needs rerouted x added days more tanker-days; the crude with no sea route left does not sail at
all and frees its normal tanker-days (blocked x base days). Both are set against the routed
fleet's normal tonne-days (the 'fleet' row: all routed crude x its tonne-weighted voyage days).
Tonnes are a year's (each importer's last 12 months). A pressure index, not a rate: freight
also moves on war-risk premiums, insurance and where buyers turn for replacement crude, none
of which ATLAS prices. It is checked, by direction, against the share prices of listed crude
tanker owners over past closures; that is a check, not a test of size. Edge
transit-to-tanker-demand."""

from __future__ import annotations

from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.exposure_shares import KEYS
from atlas_core.causal.scenario import Edges, Range, Step

FLEET = "fleet"
TANKER_OWNERS = ("FRO", "DHT", "INSW", "TNK")  # crude tanker owners (data/companies/companies.yaml)
# A past closure for each chokepoint ATLAS can close, with the month before it and the months of
# the closure: (name, before, during).
PAST: dict[str, tuple[str, tuple[date, date], tuple[date, date]]] = {
    "suez": (
        "the Red Sea diversion, December 2023-February 2024",
        (date(2023, 11, 1), date(2023, 11, 30)),
        (date(2023, 12, 15), date(2024, 2, 29)),
    ),
    "hormuz": (
        "the Hormuz closure, March-June 2026",
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 6, 30)),
    ),
}

EXPLANATION = (
    "Of the crude ATLAS routes ({fleet_mt:,.0f} Mt a year, {fleet_days:.0f} days at sea on "
    "average), {detour_part}{blocked_part}Net {net:+.1f}% against normal. A pressure on "
    "tanker demand, not a freight rate: war-risk premiums, insurance and where buyers turn for "
    "replacement crude also move rates, and ATLAS prices none of them.{check}"
)
DETOUR = (
    "the closure reroutes {rerouted_mt:,.0f} Mt a year, {added:.1f} days longer: {detour:+.1f}% "
    "tanker-days. "
)
BLOCKED = (
    "{blocked_mt:,.0f} Mt a year has no sea route left and does not sail, freeing "
    "{blocked:.1f}% of tanker-days. "
)


def pressure(
    closed_rows: list[tuple[float, float, float, float]],
    fleet_kt: float,
    fleet_days: float,
    share: float,
) -> tuple[float, float]:
    """(detour, freed) tanker-days, % of the fleet's normal tonne-days. `closed_rows`: for each
    closed chokepoint, (rerouted kt, added days, blocked kt, base days)."""
    normal = fleet_kt * fleet_days
    if normal <= 0:
        return 0.0, 0.0
    extra = sum(r * a for r, a, _, _ in closed_rows) * share
    freed = sum(b * d for _, _, b, d in closed_rows) * share
    return extra / normal * 100, freed / normal * 100


async def freight_step(
    db: AsyncSession, edges: Edges, closed: list[str], share: float
) -> Step | None:
    """The tanker-days step for the closed chokepoints; None without routed closures (they are
    personal-use data, operator only) or with nothing closed."""
    keys = [KEYS[c] for c in closed if c in KEYS]
    if not keys:
        return None
    rows = (
        await db.execute(
            text(
                """
                SELECT r.passage, r.crude_kt, r.rerouted_kt, r.blocked_kt, r.added_days,
                       r.base_days
                  FROM route_closures r JOIN sources_visible s ON s.id = r.source_id
                 WHERE r.commodity = 'crude' AND r.passage = ANY(:p)
                """
            ),
            {"p": [*keys, FLEET]},
        )
    ).all()
    fleet = next((r for r in rows if r.passage == FLEET), None)
    hit = [r for r in rows if r.passage != FLEET]
    if fleet is None or not fleet.crude_kt or not fleet.base_days or not hit:
        return None
    detour, blocked = pressure(
        [
            (float(r.rerouted_kt), float(r.added_days), float(r.blocked_kt), float(r.base_days))
            for r in hit
        ],
        float(fleet.crude_kt),
        float(fleet.base_days),
        share,
    )
    net = detour - blocked
    rerouted = sum(float(r.rerouted_kt) for r in hit) * share
    added = sum(float(r.rerouted_kt) * float(r.added_days) for r in hit) / (
        sum(float(r.rerouted_kt) for r in hit) or 1.0
    )
    check = await _check(db, closed, net)
    return Step(
        stage="physical",
        place="World",
        node="tanker_demand",
        label="Tanker demand: tonne-days at sea against normal (crude tankers)",
        value=Range(p10=round(net, 1), p50=round(net, 1), p90=round(net, 1), unit="%"),
        direction="up" if net >= 0 else "down",
        edges=["transit-to-tanker-demand"],
        evidence=sorted(edges.evidence.get("transit-to-tanker-demand", [])),
        explanation=EXPLANATION.format(
            fleet_mt=float(fleet.crude_kt) / 1000,
            fleet_days=float(fleet.base_days),
            detour_part=DETOUR.format(rerouted_mt=rerouted / 1000, added=added, detour=detour)
            if detour
            else "",
            blocked_part=BLOCKED.format(
                blocked_mt=sum(float(r.blocked_kt) for r in hit) * share / 1000,
                blocked=blocked,
            )
            if blocked
            else "",
            net=net,
            check=f" {check}" if check else "",
        ),
    )


async def owners_move(
    db: AsyncSession, before: tuple[date, date], during: tuple[date, date]
) -> float | None:
    """The crude tanker owners' average share price move, %, from `before` to `during` (means
    of daily closes), averaged over the owners with data in both windows."""
    rows = (
        await db.execute(
            text(
                """
                SELECT x.source_key,
                       avg(o.value) FILTER (WHERE o.period_start BETWEEN :a AND :b) AS before,
                       avg(o.value) FILTER (WHERE o.period_start BETWEEN :c AND :d) AS during
                  FROM series x JOIN datasets_visible ds ON ds.id = x.dataset_id
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = 'company_share_price' AND x.source_key = ANY(:t)
                 GROUP BY x.source_key
                """
            ),
            {
                "a": before[0],
                "b": before[1],
                "c": during[0],
                "d": during[1],
                "t": list(TANKER_OWNERS),
            },
        )
    ).all()
    moves = [(float(r.during) / float(r.before) - 1) * 100 for r in rows if r.before and r.during]
    return sum(moves) / len(moves) if moves else None


OPPOSITE = (
    "the opposite direction: buyers replaced the lost cargoes with longer voyages from elsewhere, "
    "and war risk was priced, neither of which ATLAS routes or prices"
)


async def _check(db: AsyncSession, closed: list[str], net: float) -> str | None:
    """A sentence comparing the step's direction with what tanker owners' shares did in a past
    closure of the same chokepoint, when there is one and the prices are visible."""
    for c in closed:
        if c not in PAST:
            continue
        name, before, during = PAST[c]
        move = await owners_move(db, before, during)
        if move is not None:
            same = (move >= 0) == (net >= 0)
            return (
                f"Check: in {name}, listed crude tanker owners' shares moved {move:+.0f}% on the "
                "month before (Frontline, DHT, International Seaways, Teekay Tankers; Yahoo, "
                f"personal use): {'the same direction' if same else OPPOSITE}."
            )
    return None
