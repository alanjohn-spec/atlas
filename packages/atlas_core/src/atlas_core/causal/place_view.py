# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Event -> one place (causation-map plan, increment D16): for a closure and any place, every
way the closure reaches it, or a plain statement that it does not.

Three kinds of answer, kept apart because being cut off and paying more are different risks:

- Physical: the place's own routed crude and LNG flows (imports and exports) through the closed
  straits: the share cut off and the share that must detour. A state uses its country's routes
  and says so; no flow data is finer than a country.
- Price: the engine's steps for the place (India and Kerala, US and Tennessee), and the world
  crude price, which reaches everyone.
- Paths: every curated chain from the closed chokepoint to the place's own factors, with its
  confidence, lag and evidence, cut where it reaches the place.
- Fuel users: who uses the place's oil, and the crude cost a price rise adds to each group's
  bill: by sector or fuel for any US or Indian state (state_fuel.py), by the standard consumer
  template for a country (consumer_template.py).

The verdict is written from those counts by template, never by a model."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.consumer_template import country_bill
from atlas_core.causal.exposure_shares import exposure
from atlas_core.causal.scenario import Range, ScenarioResult, Step
from atlas_core.causal.service import (
    CONFIDENCE_RANK,
    PLACE_DEPTH,
    Chain,
    chains,
    graph,
)
from atlas_core.causal.state_fuel import FuelBill, fuel_bill

STEP_PLACES = {"IN": "India and Kerala", "US": "US and Tennessee"}
MIN_SHARE = 0.005
MIN_KT = 500.0  # flows under 0.5 Mt a year are not listed (as in Event -> everywhere)


class PlaceOption(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    kind: str  # country, state


class PlaceFlow(BaseModel):
    model_config = ConfigDict(frozen=True)
    commodity: str  # crude, lng
    side: str  # import, export
    mt_year: float  # its routed flow, million tonnes a year
    cut_share: float  # no sea route left
    delayed_share: float  # must detour


class PlaceImpact(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    country: str | None  # the country whose routes a state uses
    verdict: list[str]
    flows: list[PlaceFlow]
    price: Range | None
    steps: list[Step]
    paths: list[Chain]
    fuel: FuelBill | None = None


async def options(db: AsyncSession) -> list[PlaceOption]:
    """Places a closure can be asked about: countries with routed flows, the states the curated
    graph reaches (Kerala, Tennessee), every state with fuel-use data (US and India) and every
    country in the consumer template (UN data)."""
    rows = (
        await db.execute(
            text(
                """
                SELECT DISTINCT e.id, e.name, e.type_id FROM entities e
                 WHERE e.id IN (SELECT r.country_id FROM route_exposure r
                                  JOIN sources_visible s ON s.id = r.source_id)
                    OR e.id IN (SELECT n.entity_id FROM causal_nodes n
                                  JOIN entities x ON x.id = n.entity_id
                                 WHERE x.type_id = 'state')
                    OR e.id IN (SELECT x.entity_id FROM series x
                                  JOIN datasets_visible d ON d.id = x.dataset_id
                                 WHERE x.metric_id IN ('state_petroleum_use_total',
                                                       'state_products_sales',
                                                       'oil_use_by_sector'))
                 ORDER BY e.name
                """
            )
        )
    ).all()
    return [PlaceOption(id=r.id, name=r.name, kind=r.type_id) for r in rows]


def _cut(chain: Chain, upto: int) -> Chain:
    """The chain from its start to node index `upto` (a node of the place)."""
    steps = chain.steps[:upto]
    names = chain.summary.split(" → ")[: upto + 1]
    weakest = min(steps, key=lambda e: CONFIDENCE_RANK[e.confidence.value]).confidence
    return Chain(
        node_ids=chain.node_ids[: upto + 1],
        edge_ids=chain.edge_ids[:upto],
        steps=steps,
        weakest_confidence=weakest,
        lag_days_min=sum(e.lag_days_min for e in steps),
        lag_days_max=sum(e.lag_days_max for e in steps),
        summary=" → ".join(names),
    )


async def place_impact(
    db: AsyncSession,
    entity_id: UUID,
    *,
    closed: list[str],
    share: float,
    result: ScenarioResult,
) -> PlaceImpact | None:
    """None when the place is not visible to the caller."""
    place = (
        await db.execute(
            text(
                """
                SELECT e.id, e.name, e.type_id, e.country_id, c.name AS country_name,
                       coalesce(iso.value, ciso.value) AS iso2
                  FROM entities e JOIN sources_visible s ON s.id = e.source_id
                  LEFT JOIN entities c ON c.id = e.country_id
                  LEFT JOIN entity_external_ids iso ON iso.entity_id = e.id
                       AND iso.scheme = 'iso3166_1_alpha2'
                  LEFT JOIN entity_external_ids ciso ON ciso.entity_id = e.country_id
                       AND ciso.scheme = 'iso3166_1_alpha2'
                 WHERE e.id = :id
                """
            ),
            {"id": entity_id},
        )
    ).first()
    if place is None:
        return None
    is_country = place.type_id == "country"
    country_id = place.id if is_country else place.country_id

    flows: list[PlaceFlow] = []
    for commodity in ("crude", "lng"):
        ex = await exposure(db, closed, share, commodity)
        if ex is None or country_id is None:
            continue
        for side in ("import", "export"):
            k = (country_id, side)
            if ex.total.get(k, 0.0) < MIN_KT:  # too small to state a share of
                continue
            flows.append(
                PlaceFlow(
                    commodity=commodity,
                    side=side,
                    mt_year=round(ex.total[k] / 1000, 1),
                    cut_share=round(ex.cut.get(k, 0.0), 3),
                    delayed_share=round(ex.delayed.get(k, 0.0), 3),
                )
            )

    # Paths: from each closed chokepoint's node, and each shock's, to the place's own factors.
    g = await graph(db)
    linked = set(
        (
            await db.execute(
                text("SELECT id FROM causal_nodes WHERE entity_id = :id"), {"id": entity_id}
            )
        ).scalars()
    )
    mine = {n.id for n in g.nodes if n.id in linked or (place.iso2 and n.country == place.iso2)}
    paths: list[Chain] = []
    seen: set[tuple[str, ...]] = set()
    shocks = [s.node for s in result.steps if s.node in SHOCK_NODES]
    for c in [*closed, *shocks]:
        for chain in chains(g, c, direction="downstream", depth=PLACE_DEPTH, limit=500):
            hits = [i for i, n in enumerate(chain.node_ids) if i and n in mine]
            if not hits:
                continue
            cut = _cut(chain, hits[-1])
            if tuple(cut.edge_ids) not in seen:
                seen.add(tuple(cut.edge_ids))
                paths.append(cut)
    paths.sort(key=lambda p: (-CONFIDENCE_RANK[p.weakest_confidence.value], p.lag_days_min))

    label = STEP_PLACES.get(place.iso2 or "")
    steps = [s for s in result.steps if label and s.place == label]
    price = next((s.value for s in result.steps if s.node == "crude_benchmarks"), None)
    fuel = None
    if price is not None:
        rise = (price.p10, price.p90)
        fuel = await (country_bill if is_country else fuel_bill)(
            db, place.id, result.base_brent_usd, rise
        )
    words = verdict(
        place.name,
        None if is_country else place.country_name,
        flows,
        price,
        len(paths),
        [*closed, *shocks],
    )
    if fuel is not None and price is not None and max(abs(price.p10), abs(price.p90)) >= 0.1:
        lo, hi = fuel.extra_usd_m_month
        words.insert(
            -1,
            f"Its fuel users pay {_usd_m(lo)} to {_usd_m(hi)} a month more for the crude in their "
            f"fuel ({fuel.period} use; before refining margins and taxes).",
        )
    return PlaceImpact(
        id=place.id,
        name=place.name,
        country=None if is_country else place.country_name,
        verdict=words,
        flows=flows,
        price=price,
        steps=steps,
        paths=paths[:20],
        fuel=fuel,
    )


NAMES = {
    "hormuz": "Hormuz",
    "bab_el_mandeb": "Bab el-Mandeb",
    "malacca": "Malacca",
    "suez": "Suez",
    "production_outage": "the production outage",
    "oil_pipeline_outage": "the pipeline outage",
    "opec_plus_cut": "the OPEC+ cut",
}
SHOCK_NODES = {"production_outage", "oil_pipeline_outage", "opec_plus_cut"}
CHOKEPOINTS = {"hormuz", "bab_el_mandeb", "malacca", "suez"}
WHAT = {"crude": "crude", "lng": "LNG"}


def _usd_m(x: float) -> str:
    """$ million as the tables show it: $432m, $4.3bn."""
    return f"${x / 1000:.1f}bn" if x >= 1000 else f"${x:,.0f}m"


def _pct(x: float) -> str:
    return f"{x:+.1f}%" if abs(x) < 1 else f"{x:+.0f}%"


def verdict(
    name: str,
    country: str | None,
    flows: list[PlaceFlow],
    price: Range | None,
    n_paths: int,
    closed: list[str],
) -> list[str]:
    """Plain sentences from the numbers above, in order: physical, price, paths."""
    where = " and ".join(NAMES.get(c, c) for c in closed)
    via = f" (through {country}'s routes)" if country else ""
    out: list[str] = []
    physical = False
    for f in flows:
        what = WHAT[f.commodity]
        if f.side == "import" and f.cut_share >= MIN_SHARE:
            out.append(
                f"Physically cut off{via}: {f.cut_share:.0%} of its routed {what} imports "
                f"({f.mt_year:.1f} Mt a year) have no sea route left."
            )
            physical = True
        elif f.side == "import" and f.delayed_share >= MIN_SHARE:
            out.append(
                f"Not cut off, but delayed{via}: {f.delayed_share:.0%} of its routed {what} "
                "imports must take a longer route."
            )
            physical = True
        if f.side == "export" and f.cut_share >= MIN_SHARE:
            out.append(f"{f.cut_share:.0%} of its routed {what} exports cannot leave.")
            physical = True
    if not physical and not any(c in CHOKEPOINTS for c in closed):
        out.append(
            "ATLAS traces physical cut-offs through chokepoints only; this shock's oil leaves "
            f"the world market, so {name} feels it through the price."
        )
    elif not physical:
        out.append(
            f"No physical effect: none of {name}'s routed crude or LNG passes {where}"
            + (f" (using {country}'s routes)." if country else ".")
            if flows
            else f"ATLAS has no routed flows for {name}, so it cannot say whether supply is hit."
        )
    if price is not None and max(abs(price.p10), abs(price.p90)) < 0.1:
        out.append(
            "The world crude price barely moves (Brent under 0.1%), so little arrives by price."
        )
    elif price is not None:
        out.append(
            f"It still feels the world crude price: Brent {_pct(price.p10)} to {_pct(price.p90)}."
        )
    out.append(
        f"{n_paths} curated path{'s' if n_paths != 1 else ''} from {where} reach {name}'s own "
        "factors."
        if n_paths
        else f"No curated path reaches {name}'s own factors beyond the world price."
    )
    return out
