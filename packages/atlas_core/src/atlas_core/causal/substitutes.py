# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Substitutes (completion plan E15): what grows when oil or gas is dear, shown by direction.

Ethanol blending (EIA), electric car sales (a reported association, worded "may") and coal
burned for power instead of gas (Bank of Italy). None is sized: ATLAS has no cited short-run
size for any of them, and a substitute that is part of why demand bends (coal for gas) is
already inside the price step's elasticity, so sizing it again would count it twice. Each is a
step with no value, so the reader sees the direction and the reason, never an invented number.
Natural rubber (Kerala) is the fourth substitute and has its own curated path."""

from __future__ import annotations

from atlas_core.causal.scenario import Edges, Step

WHY = {
    "gasoline-to-ethanol": (
        "Blenders add more ethanol when it is cheaper than gasoline's petroleum part (EIA: a "
        "record 10.5% in summer 2022). Not sized: mandates and the blend wall cap it, and no "
        "short-run elasticity is cited."
    ),
    "crude-to-ev-sales": (
        "Dearer fuel may raise electric car sales by improving their running costs: Australians "
        "bought a record number after the 2026 Middle East fuel shortages. A reported "
        "association, not a measured cause; months to years, not weeks. Not sized."
    ),
    "gas-to-coal-for-power": (
        "Power plants that can switch burn coal or oil when gas spikes (Bank of Italy). Already "
        "inside the gas price step's demand elasticity, so not added again."
    ),
}


def substitute_steps(edges: Edges, crude_rise_p50: float | None, gas: Step | None) -> list[Step]:
    """Direction-only steps for the substitutes the scenario's price moves reach."""
    out: list[Step] = []
    if crude_rise_p50:
        way = "up" if crude_rise_p50 > 0 else "down"
        for edge, node, label in (
            ("gasoline-to-ethanol", "ethanol_blending", "Ethanol blended into US gasoline"),
            ("crude-to-ev-sales", "ev_sales", "Electric car sales"),
        ):
            out.append(_step(edges, edge, node, label, way))
    if gas is not None and gas.value is not None and gas.value.p50:
        way = "up" if gas.value.p50 > 0 else "down"
        out.append(
            _step(edges, "gas-to-coal-for-power", "coal_for_power", "Coal burned for power", way)
        )
    return out


def _step(edges: Edges, edge: str, node: str, label: str, way: str) -> Step:
    return Step(
        stage="market",
        place="World",
        node=node,
        label=f"Substitute: {label} (direction only)",
        value=None,
        direction="up" if way == "up" else "down",
        edges=[edge],
        evidence=sorted(edges.evidence.get(edge, [])),
        explanation=WHY[edge],
    )
