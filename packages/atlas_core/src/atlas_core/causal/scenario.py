# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Staged propagation of a chokepoint closure or another supply shock (causation-map plan,
increment D15; completion plan C7: production outages, pipeline outages, OPEC+ cuts).

Every magnitude comes from a cited parameter on a curated edge (data/causal/rules.yaml), as a
range; the engine draws from those ranges many times and reports the 10th, 50th and 90th
percentiles, never a single number. Stages, in order:

1. Physical: oil that cannot leave = flow through the closed chokepoint x closure share, less
   what the bypass pipelines can carry (less again if the bypass's own exit is closed), less
   OPEC spare capacity that can reach the market, less any strategic reserves released.
2. Market: the world price rises by the lost share of world supply divided by (supply elasticity
   minus demand elasticity): both are small in the short run (Fed IFDP 1173). On top, drawn-down
   stocks add to it: a size fitted from EIA data (causal/stocks.py), labelled as fitted.
3. Exposure: the crude move reaches retail diesel through a pass-through range (IMF WP/16/254);
   where a gate (managed retail prices) applies, the result is shown both ways: passed to the
   pump, or held by the oil companies and the budget.
4. Consumers: cost exposure as an elasticity (fuel share of operating cost) where the edge has
   one; direction only (from the edge signs) where it does not.

Physical shortage and price-only effects stay separate: a place whose own supply route is
closed is flagged, which a price can never show."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict

from atlas_core.ontology.ppac_refineries import BARRELS_PER_TONNE

BARREL_LITRES = 158.987  # US oil barrel = 42 US gallons = 158.987 litres (definition)
GALLON_LITRES = 3.785411784  # US gallon (NIST, exact)
DRAWS = 2000

MARKET = (
    "Lost share of world supply divided by (supply elasticity - demand elasticity), then what "
    "lower stocks add, when stock data is loaded. "
    "From ${base:.0f}/b that is ${low:.0f} to ${high:.0f}/b."
)
DIESEL = (
    "Crude's rise in cents per litre times the pass-through range. India's public-sector oil "
    "companies decide when to move pump prices, so the same amount may instead sit on their "
    "margins or the budget for months."
)
FISHING = (
    "Fuel's share of operating cost, from about 12% (small motorised boats) to about 75% "
    "(mechanised); Kerala does not subsidise fishing diesel."
)
REMITTANCES = (
    "With Hormuz shut, Gulf exporters cannot sell their oil even at a higher price; four in "
    "five Kerala emigrants work in the Gulf and remittances are 23% of the state's output. A "
    "closure elsewhere (e.g. Malacca) would raise Gulf revenue instead."
)
US_DIESEL = (
    "Crude's rise in cents times the pass-through range for the US, where pump prices move "
    "freely; per gallon."
)
TRUCKING = (
    "Fuel's share of a truck's operating cost (about 21% nationally in 2024, ATRI), applied to "
    "Tennessee as an estimate."
)
MEMPHIS = (
    "FedEx buys jet fuel unhedged, so its cost rises at once; its fuel surcharge passes most of "
    "the rise to shippers about two weeks later."
)
STOCKS = (
    "Inventories meet part of the loss (about 40-50% in 2026; the rest came from demand "
    "falling and other supply), for the months chosen."
)
STOCK_PRICE = (
    "OECD commercial stocks {oecd:.0f} million barrels further below normal ({how}; normal is the "
    "same month's average over the five years before). Size fitted by ATLAS, not cited: {fit}. "
    "An association: demand shocks move stocks and prices too."
)
SPARE = (
    "OPEC spare capacity that can reach the market replaces lost supply within 30 days: "
    "{spare:.1f} million b/d in the month the scenario starts{trapped}. The world price "
    "responds to the loss that remains."
)
RESERVES = (
    "Government reserves released into the market, averaged over the closure. {part}. They "
    "replace lost supply only while they last, and only what is still lost after spare capacity."
)
US_SPR = (
    "{rate} million b/d (the fastest sustained draws EIA's weekly SPR stocks show), "
    "starting {lead:.0f} days after the President decides, from {stock:.0f} million barrels held"
)
INDIA_SPR = (
    "ISPRL's {low:.2f}-{high:.2f} million tonnes, assumed full and drawn evenly "
    "over the closure (ISPRL publishes neither the fill level nor a drawdown rate: an upper bound)"
)
RUBBER = (
    "Dearer oil makes synthetic rubber dearer, so natural rubber gains where the two "
    "substitute (a weak, hypothesised link)."
)


class Param(BaseModel):
    model_config = ConfigDict(frozen=True)
    low: float
    high: float
    unit: str
    evidence: str
    note: str = ""


class Range(BaseModel):
    """10th, 50th and 90th percentiles of the draws."""

    model_config = ConfigDict(frozen=True)
    p10: float
    p50: float
    p90: float
    unit: str

    @classmethod
    def of(cls, draws: np.ndarray, unit: str, digits: int = 1) -> Range:
        lo, mid, hi = np.percentile(draws, [10, 50, 90])
        return cls(
            p10=round(float(lo), digits),
            p50=round(float(mid), digits),
            p90=round(float(hi), digits),
            unit=unit,
        )


class Step(BaseModel):
    """One stage's result, with the edges and evidence it used."""

    model_config = ConfigDict(frozen=True)
    stage: Literal["physical", "market", "exposure", "consumer"]
    place: Literal["World", "India and Kerala", "US and Tennessee"]
    node: str
    label: str
    value: Range | None  # None: direction only
    direction: Literal["up", "down"]
    edges: list[str]
    evidence: list[str]
    explanation: str


class ScenarioResult(BaseModel):
    model_config = ConfigDict(frozen=True)
    closed: list[str]
    closure_share: float
    base_brent_usd: float
    steps: list[Step]
    assumptions: list[str]

    def step(self, node: str) -> Step:
        return next(s for s in self.steps if s.node == node)


@dataclass(frozen=True)
class Transit:
    """What closing a transit chokepoint does to the routed crude through it (route_closures)."""

    flow_mbd: float  # crude normally through it
    rerouted_mbd: float
    blocked_mbd: float  # no sea route avoids it
    added_days: float  # extra days at sea for the rerouted crude
    importers: int  # how many importers' flows this covers


TRANSIT_NODES = {"malacca": "malacca-to-transit", "suez": "suez-to-transit"}
TRANSIT = (
    "Detours keep more crude at sea: the rerouted flow times the extra days, once, plus any flow "
    "with no sea route left. Spread over the closure to compare with a flow loss. From ATLAS's "
    "routed UN Comtrade flows for {n} importers' crude only (not products, LNG or other "
    "importers): a lower bound."
)


@dataclass(frozen=True)
class Stocks:
    """The fitted stock effect (causal/stocks.py). `observed_oecd_draw_mb` replaces the engine's
    estimate with the draw that happened (a replay)."""

    beta: tuple[float, float]  # log-points of Brent per 100 Mb of OECD stocks below normal
    oecd_share: tuple[float, float]  # of a world draw, seen in OECD commercial stocks
    fit_note: str
    observed_oecd_draw_mb: float | None = None


SHOCK_EDGES = {
    "outage": ("production_outage", "production-outage-to-world-supply"),
    "pipeline": ("oil_pipeline_outage", "pipeline-outage-to-world-supply"),
    "opec_cut": ("opec_plus_cut", "opec-cut-to-world-supply"),
}


@dataclass(frozen=True)
class Shock:
    """A supply shock beside (or instead of) closures: oil removed from the world market, as a
    range in million b/d, with how it was sized. An OPEC+ cut is held back on purpose, so spare
    capacity never replaces it."""

    kind: Literal["outage", "pipeline", "opec_cut"]
    label: str
    low_mbd: float
    high_mbd: float
    sized: str  # how the range was reached, shown with the step


@dataclass(frozen=True)
class ProductShock:
    """Refined products taken off a market: refineries stopped (crude runs lost eases crude) or a
    fuel export ban (no crude effect). Products are sized physically; their price only by
    direction until a replay gives an observed size."""

    kind: Literal["refinery", "export_ban"]
    label: str
    products_mbd: tuple[float, float]
    crude_runs_mbd: tuple[float, float]  # (0, 0) for an export ban
    sized: str
    stock_days: float | None = None  # days the country's product stocks would cover the loss


PRODUCT_EDGES = {
    "refinery": ("refinery_outage", "refinery-outage-to-margins"),
    "export_ban": ("product_export_ban", "export-ban-to-margins"),
}


@dataclass(frozen=True)
class Reserves:
    """Strategic reserves released in the scenario. `us_spr_mb`: the SPR's latest stock in
    million barrels (EIA weekly), or None when it is not released."""

    us_spr_mb: float | None = None
    india: bool = False


@dataclass(frozen=True)
class Edges:
    """The parameters the engine reads, by edge id then parameter name."""

    params: Mapping[str, Mapping[str, Param]]
    evidence: Mapping[str, list[str]]

    def get(self, edge: str, name: str) -> Param:
        try:
            return self.params[edge][name]
        except KeyError as exc:
            raise ValueError(f"the rule set has no parameter {name} on edge {edge}") from exc


def _draw(rng: np.random.Generator, p: Param) -> np.ndarray:
    return rng.uniform(p.low, p.high, DRAWS) if p.high > p.low else np.full(DRAWS, p.low)


def run(
    edges: Edges,
    *,
    closed: list[str],
    closure_share: float = 1.0,
    base_brent_usd: float,
    observed_loss_mbd: float | None = None,
    months: float = 1.0,
    transit: Mapping[str, Transit] | None = None,
    spare_mbd: float = 0.0,
    spare_behind_hormuz_mbd: float = 0.0,
    stocks: Stocks | None = None,
    reserves: Reserves | None = None,
    shocks: Sequence[Shock] = (),
    products: Sequence[ProductShock] = (),
    seed: int = 7,
) -> ScenarioResult:
    """Propagate closing `closed` chokepoint nodes (hormuz, bab_el_mandeb) by `closure_share`
    (1 = fully shut). `observed_loss_mbd` replaces the physical stage with a measured loss
    (a replay of a past event). Deterministic for a given seed."""
    if not closed and not shocks and not products and observed_loss_mbd is None:
        raise ValueError("a scenario needs a closure, a shock or an observed loss")
    if not 0 < closure_share <= 1:
        raise ValueError("closure_share must be in (0, 1]")
    if not 0 < months <= 24:
        raise ValueError("months must be in (0, 24]")
    transit = transit or {}
    unknown = set(closed) - {"hormuz", "bab_el_mandeb", *TRANSIT_NODES}
    if unknown:
        raise ValueError(f"the engine has no supply model for {sorted(unknown)} yet")
    missing = [c for c in closed if c in TRANSIT_NODES and c not in transit]
    if missing:
        raise ValueError(f"no routed flow data for {missing}: run atlas routes exposure")
    rng = np.random.default_rng(seed)
    ev: Callable[[str], list[str]] = lambda e: list(edges.evidence.get(e, []))  # noqa: E731
    steps: list[Step] = []
    assumptions: list[str] = [
        (
            "Prices come from the flow loss, plus what drawn-down stocks add (a size fitted from "
            "EIA data, not cited)."
            if stocks
            else "Prices come from the flow loss alone: no stock data is loaded to size what "
            "drawn-down stocks add, so expect more than this range once stocks run low."
        ),
        "The bypass carries anywhere from none to all of its spare capacity, with equal odds.",
    ]

    # 1. Physical
    flow = _draw(rng, edges.get("hormuz-to-gulf-exports", "flow_mbd"))
    spare = _draw(rng, edges.get("bypass-to-gulf-exports", "spare_capacity_mbd"))
    used = ["hormuz-to-gulf-exports", "bypass-to-gulf-exports", "gulf-exports-to-world-supply"]
    if "bab_el_mandeb" in closed:
        lost_share = _draw(rng, edges.get("bab-el-mandeb-to-bypass", "yanbu_exports_lost"))
        spare = spare * (1 - lost_share * closure_share)
        used.append("bab-el-mandeb-to-bypass")
    lost = np.clip(flow * closure_share - spare, 0, None) if "hormuz" in closed else np.zeros(DRAWS)
    physical_note = (
        "Hormuz flow times the closure share, less what the Saudi and UAE pipelines can carry "
        "around it"
        + (
            ", with the Red Sea exit for that bypass also under attack"
            if "bab_el_mandeb" in closed
            else ""
        )
        + "."
    )
    if observed_loss_mbd is not None:  # a replay: the loss that happened, not the model's
        physical_note = "The loss that happened (EIA's estimate of shut-in Gulf production)."
        lost = np.full(DRAWS, observed_loss_mbd)
        used = ["gulf-exports-to-world-supply"]
        assumptions.append(f"Replay: the observed loss of {observed_loss_mbd} million b/d is used.")
    # Transit closures: detours hold oil at sea (once); flows with no route left are lost.
    held_mb = np.zeros(DRAWS)
    transit_used: list[str] = []
    if observed_loss_mbd is None:
        for node in closed:
            t = transit.get(node)
            if t is None:
                continue
            edge = TRANSIT_NODES.get(node, "bab-el-mandeb-to-transit")
            held_mb = held_mb + t.rerouted_mbd * closure_share * t.added_days
            lost = lost + t.blocked_mbd * closure_share
            transit_used += [edge, "transit-to-world-supply"]
        if transit_used:
            covered = max(transit[n].importers for n in closed if n in transit)
            steps.append(
                Step(
                    stage="physical",
                    place="World",
                    node="oil_in_transit",
                    label="Extra oil held at sea by detours (once)",
                    value=Range.of(held_mb, "million barrels", 0),
                    direction="up",
                    edges=sorted(set(transit_used)),
                    evidence=sorted({x for e in transit_used for x in ev(e)}),
                    explanation=TRANSIT.format(n=covered),
                )
            )
            assumptions.append(
                "Closures are added together; crude that passes two closed chokepoints is counted "
                "in each, so a combined closure is an upper bound."
            )
            if any(n in transit for n in ("suez", "bab_el_mandeb") if n in closed):
                assumptions.append(
                    "Routes are the shortest sea routes. Since late 2023 many tankers already "
                    "avoid the Red Sea, so Suez and Bab el-Mandeb figures describe normal routing."
                )
    # The one-off oil at sea, spread over the closure, counts like a flow loss for the price.
    lost = lost + held_mb / (months * 30.4)
    # Other shocks: each its own step; a cut is kept apart so spare capacity never offsets it.
    held_back = np.zeros(DRAWS)
    shock_edges: list[str] = []
    # Product shocks: refineries that stop free the crude they would have run.
    for ps in products:
        node, edge = PRODUCT_EDGES[ps.kind]
        size = rng.uniform(*ps.products_mbd, DRAWS)
        steps.append(
            Step(
                stage="physical",
                place="World",
                node=node,
                label=f"{ps.label}: refined products off the market",
                value=Range.of(size, "million b/d", 2),
                direction="down",
                edges=[edge],
                evidence=ev(edge),
                explanation=ps.sized
                + (
                    f" The country's product stocks equal about {ps.stock_days:.0f} days of the "
                    "lost output (JODI); not all of it is usable: much of any stock is the "
                    "minimum the supply system needs to keep running."
                    if ps.stock_days
                    else ""
                ),
            )
        )
        steps.append(
            Step(
                stage="market",
                place="World",
                node="refining_margins",
                label=f"{ps.label}: product prices over crude",
                value=None,
                direction="up",
                edges=[edge],
                evidence=ev(edge),
                explanation=(
                    "Up where the products were sold"
                    + (", down in the banning country" if ps.kind == "export_ban" else "")
                    + ". Not sized: ATLAS has no cited product price response yet; the Hurricane "
                    "Harvey replay (completion plan F16) is to give one."
                ),
            )
        )
        if ps.crude_runs_mbd[1] > 0:
            runs = rng.uniform(*ps.crude_runs_mbd, DRAWS)
            lost = lost - runs  # crude not run stays on the market
            shock_edges.append("refinery-outage-to-world-supply")
            steps.append(
                Step(
                    stage="physical",
                    place="World",
                    node="refinery_outage",
                    label=f"{ps.label}: crude not run, left on the market",
                    value=Range.of(runs, "million b/d", 2),
                    direction="up",
                    edges=["refinery-outage-to-world-supply"],
                    evidence=ev("refinery-outage-to-world-supply"),
                    explanation="The refineries' crude runs, which other buyers can take: crude "
                    "eases while products tighten. Sized with the same short-run elasticities as "
                    "a supply loss, for the world price; a regional outage strands crude locally "
                    "(WTI for the US Gulf) more than it moves Brent, so this is likely an "
                    "overstatement until the Harvey replay (F16) tests it.",
                )
            )
        assumptions.append(
            "Crude-priced fuel steps below (diesel, trucking, air cargo) show crude's move only; "
            "a refinery outage or export ban pushes product prices the other way, unsized."
        )
    if observed_loss_mbd is None:
        for shock in shocks:
            node, edge = SHOCK_EDGES[shock.kind]
            size = rng.uniform(shock.low_mbd, shock.high_mbd, DRAWS)
            if shock.kind == "opec_cut":
                held_back = held_back + size
            else:
                lost = lost + size
            shock_edges.append(edge)
            steps.append(
                Step(
                    stage="physical",
                    place="World",
                    node=node,
                    label=f"{shock.label}: oil off the market",
                    value=Range.of(size, "million b/d", 2),
                    direction="down",
                    edges=[edge],
                    evidence=ev(edge),
                    explanation=shock.sized,
                )
            )
    if "hormuz" not in closed and observed_loss_mbd is None:
        physical_note = (
            "No supply is trapped: the oil the detours hold at sea, spread over the closure, "
            "plus any flow with no sea route left."
            if closed
            else "The oil the shocks above take off the market."
        )
        if closed and shocks:
            physical_note += " Plus the shocks above."
        # Without Hormuz the Gulf edges played no part: cite what did.
        used = [e for e in used if e == "bab-el-mandeb-to-bypass"] + sorted(
            set(transit_used + shock_edges)
        )
    else:
        used = used + shock_edges
    # EIA puts 20 million b/d at about 20% of world consumption: world ~100 million b/d.
    world = flow / 0.20
    share = lost / world
    surplus = bool(np.median(lost + held_back) < 0)  # refineries stopped, nothing else lost
    steps.append(
        Step(
            stage="physical",
            place="World",
            node="world_oil_supply",
            label="Oil that cannot reach the market (a day, on average)"
            if not surplus
            else "Crude left over on the market (a day, on average)",
            value=Range.of(-(lost + held_back) if surplus else lost + held_back, "million b/d"),
            direction="up" if surplus else "down",
            edges=used,
            evidence=sorted({x for e in used for x in ev(e)}),
            explanation=physical_note,
        )
    )

    # Spare capacity: what OPEC can add, unless it sits behind the closed strait.
    trapped = spare_behind_hormuz_mbd if "hormuz" in closed else 0.0
    accessible = max(spare_mbd - trapped, 0.0)
    offset = np.clip(np.minimum(lost, accessible), 0, None)  # a crude surplus needs no spare
    if spare_mbd > 0:
        steps.append(
            Step(
                stage="physical",
                place="World",
                node="opec_spare_capacity",
                label="Spare capacity used",
                value=Range.of(offset, "million b/d"),
                direction="up",
                edges=["spare-to-world-supply"],
                evidence=ev("spare-to-world-supply"),
                explanation=SPARE.format(
                    spare=spare_mbd,
                    trapped=(
                        f", of which {trapped:.1f} is in the Gulf, behind Hormuz, and cannot help"
                        if trapped
                        else ""
                    ),
                ),
            )
        )
    lost = lost - offset + held_back  # spare offsets losses, never a deliberate cut

    # Strategic reserves: released only when the scenario asks for them, the US SPR first.
    if reserves is not None and (reserves.us_spr_mb or reserves.india):
        days = months * 30.4
        offers: list[tuple[str, str, str, np.ndarray, str]] = []
        if reserves.us_spr_mb:
            rate_p = edges.get("us-spr-to-world-supply", "release_mbd")
            lead = edges.get("us-spr-to-world-supply", "lead_days").low
            active = max(0.0, 1 - lead / days)  # no oil in the first `lead` days
            rate = np.minimum(_draw(rng, rate_p) * active, reserves.us_spr_mb / days)
            text = US_SPR.format(
                rate=f"{rate_p.low:g}-{rate_p.high:g}", lead=lead, stock=reserves.us_spr_mb
            )
            offers.append(("us_spr", "US SPR released", "us-spr-to-world-supply", rate, text))
        if reserves.india:
            cap_p = edges.get("india-spr-to-world-supply", "capacity_mt")
            rate = _draw(rng, cap_p) * BARRELS_PER_TONNE / days
            text = INDIA_SPR.format(low=cap_p.low, high=cap_p.high)
            offers.append(
                ("india_spr", "India's caverns released", "india-spr-to-world-supply", rate, text)
            )
        for node, label, edge, rate, text in offers:
            used_now = np.clip(np.minimum(lost, rate), 0, None)
            steps.append(
                Step(
                    stage="physical",
                    place="World",
                    node=node,
                    label=f"{label} (a day, on average)",
                    value=Range.of(used_now, "million b/d", 2),
                    direction="up",
                    edges=[edge],
                    evidence=ev(edge),
                    explanation=RESERVES.format(part=text),
                )
            )
            lost = lost - used_now
        assumptions.append(
            "Strategic reserves are released as chosen; an IEA collective action would add other "
            "members' stocks, which ATLAS does not size."
        )
    share = lost / world

    # Buffers: what the closure draws from stocks over its duration
    stock_share = _draw(rng, edges.get("world-supply-to-inventories", "inventory_share_of_loss"))
    drawn = lost * stock_share * months * 30.4
    steps.append(
        Step(
            stage="physical",
            place="World",
            node="global_oil_inventories",
            label=f"Inventories {'built' if surplus else 'drawn'} over {months:g} "
            f"month{'s' if months != 1 else ''}",
            value=Range.of(-drawn if surplus else drawn, "million barrels", 0),
            direction="up" if surplus else "down",
            edges=["world-supply-to-inventories"],
            evidence=ev("world-supply-to-inventories"),
            explanation=STOCKS,
        )
    )
    stock_rise = np.zeros(DRAWS)
    if stocks is not None:
        if stocks.observed_oecd_draw_mb is not None:
            oecd = np.full(DRAWS, stocks.observed_oecd_draw_mb)
        else:
            # The months' average: stocks fall through the closure, from none to `drawn`.
            oecd = drawn / 2 * rng.uniform(*stocks.oecd_share, DRAWS)
        beta = rng.uniform(*stocks.beta, DRAWS)
        stock_rise = np.expm1(beta * oecd / 100) * 100
        steps.append(
            Step(
                stage="market",
                place="World",
                node="global_oil_inventories",
                label="What lower stocks add to the crude price",
                value=Range.of(stock_rise, "%"),
                direction="up",
                edges=["inventories-to-crude"],
                evidence=ev("inventories-to-crude"),
                explanation=STOCK_PRICE.format(
                    oecd=float(np.median(oecd)),
                    how="observed" if stocks.observed_oecd_draw_mb is not None else "estimated",
                    fit=stocks.fit_note,
                ),
            )
        )

    # 2. Market
    eta_s = _draw(rng, edges.get("world-supply-to-crude", "supply_elasticity"))
    eta_d = _draw(rng, edges.get("world-supply-to-crude", "demand_elasticity"))
    flow_rise = share / (eta_s - eta_d) * 100  # % change from the flow loss
    rise = ((1 + flow_rise / 100) * (1 + stock_rise / 100) - 1) * 100
    steps.append(
        Step(
            stage="market",
            place="World",
            node="crude_benchmarks",
            label="World crude price (Brent)",
            value=Range.of(rise, "%"),
            direction="up",
            edges=["world-supply-to-crude"] + (["inventories-to-crude"] if stocks else []),
            evidence=sorted(
                set(ev("world-supply-to-crude"))
                | (set(ev("inventories-to-crude")) if stocks else set())
            ),
            explanation=MARKET.format(
                base=base_brent_usd,
                low=base_brent_usd * (1 + np.percentile(rise, 10) / 100),
                high=base_brent_usd * (1 + np.percentile(rise, 90) / 100),
            ),
        )
    )

    # 3. Exposure: crude -> India diesel, gated
    crude_cents_litre = base_brent_usd * rise / 100 * 100 / BARREL_LITRES
    pass_through = _draw(rng, edges.get("crude-to-india-diesel", "pass_through"))
    diesel = crude_cents_litre * pass_through
    steps.append(
        Step(
            stage="exposure",
            place="India and Kerala",
            node="india_diesel_price",
            label="India retail diesel, if passed to the pump",
            value=Range.of(diesel, "US cents per litre"),
            direction="up",
            edges=["crude-to-india-diesel", "india-gate-to-diesel"],
            evidence=sorted(set(ev("crude-to-india-diesel")) | set(ev("india-gate-to-diesel"))),
            explanation=DIESEL,
        )
    )

    # 4. Consumers
    fuel_share = _draw(rng, edges.get("india-diesel-to-kerala-fishing", "fuel_cost_share"))
    steps.append(
        Step(
            stage="consumer",
            place="India and Kerala",
            node="kerala_fishing",
            label="Kerala fishing boats: operating cost per 10% rise in diesel",
            value=Range.of(fuel_share * 10, "%"),
            direction="up",
            edges=["india-diesel-to-kerala-fishing"],
            evidence=ev("india-diesel-to-kerala-fishing"),
            explanation=FISHING,
        )
    )
    if "hormuz" in closed:
        steps.append(
            Step(
                stage="consumer",
                place="India and Kerala",
                node="kerala_remittances",
                label="Remittances to Kerala",
                value=None,
                direction="down",
                edges=["gulf-exports-to-gulf-economies", "gulf-economies-to-kerala-remittances"],
                evidence=sorted(
                    set(ev("gulf-exports-to-gulf-economies"))
                    | set(ev("gulf-economies-to-kerala-remittances"))
                ),
                explanation=REMITTANCES,
            )
        )
    steps.append(
        Step(
            stage="consumer",
            place="India and Kerala",
            node="kerala_rubber_growers",
            label="Kerala rubber growers",
            value=None,
            direction="up",
            edges=["crude-to-natural-rubber", "rubber-demand-to-kerala-growers"],
            evidence=sorted(
                set(ev("crude-to-natural-rubber")) | set(ev("rubber-demand-to-kerala-growers"))
            ),
            explanation=RUBBER,
        )
    )
    # US and Tennessee: free pump prices, then road freight and the Memphis air hub
    us_pass = _draw(rng, edges.get("crude-to-us-diesel", "pass_through"))
    us_diesel = crude_cents_litre * us_pass * GALLON_LITRES
    steps.append(
        Step(
            stage="exposure",
            place="US and Tennessee",
            node="us_diesel_price",
            label="US diesel",
            value=Range.of(us_diesel, "US cents per gallon"),
            direction="up",
            edges=["crude-to-us-diesel"],
            evidence=ev("crude-to-us-diesel"),
            explanation=US_DIESEL,
        )
    )
    trucking = _draw(rng, edges.get("us-diesel-to-tennessee-trucking", "fuel_cost_share"))
    steps.append(
        Step(
            stage="consumer",
            place="US and Tennessee",
            node="tennessee_trucking",
            label="Tennessee trucking: operating cost per 10% rise in diesel",
            value=Range.of(trucking * 10, "%"),
            direction="up",
            edges=["us-diesel-to-tennessee-trucking"],
            evidence=ev("us-diesel-to-tennessee-trucking"),
            explanation=TRUCKING,
        )
    )
    steps.append(
        Step(
            stage="consumer",
            place="US and Tennessee",
            node="memphis_air_cargo",
            label="Memphis air cargo (FedEx) fuel cost, passed on in about two weeks",
            value=None,
            direction="up",
            edges=["crude-to-us-jet", "us-jet-to-memphis-cargo"],
            evidence=sorted(set(ev("crude-to-us-jet")) | set(ev("us-jet-to-memphis-cargo"))),
            explanation=MEMPHIS,
        )
    )
    return ScenarioResult(
        closed=sorted(closed),
        closure_share=closure_share,
        base_brent_usd=round(base_brent_usd, 2),
        steps=steps,
        assumptions=assumptions,
    )
