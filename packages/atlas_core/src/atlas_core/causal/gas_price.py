# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The gas price where LNG sets it (completion plan E12): Europe's TTF and Asia's JKM.

Lost LNG (million tonnes a year) is the routed LNG a closure keeps in, from the importers ATLAS
routes (low end), scaled to world LNG trade for the high end (IGU: 437 Mt in 2025). In bcm at
OAPEC's 1.36 a tonne, it is a share of the gas the LNG-priced markets use (Europe, and every
country whose LNG is a tenth or more of its gas: dataset ei_gas_lng_market, Energy Institute).
Within months nothing replaces it (liquefaction runs full), so demand must fall by that share:
price change = lost share / demand elasticity, the elasticity drawn from the cited short-run
range (edge lng-to-gas-price). Draws use the engine's seed, so a scenario repeats exactly."""

from __future__ import annotations

from datetime import date

import numpy as np
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.scenario import DRAWS, Edges, Range, Step

WORLD_LNG_MT_2025 = 437.0  # IGU World LNG Report 2026 (evidence igu-wlr-2026)
SEED = 7  # scenario.run's default seed, so the draws repeat

EXPLANATION = (
    "{lost_lo:.0f} to {lost_hi:.0f} million tonnes a year of LNG kept in or not made "
    "({bcm_lo:.0f} to {bcm_hi:.0f} bcm at 1.36 bcm a tonne, OAPEC), out of {market:,.0f} bcm a "
    "year used by the markets LNG prices ({n} countries: Europe, and every country whose LNG is a"
    " tenth or more of its gas; Energy Institute {year}). Nothing replaces it within months, so "
    "demand must fall by that share: price change = lost share / demand elasticity, {e_lo:.2f} to"
    " {e_hi:.2f} (the short-run range the Bank of Italy reports; it finds Italy's use barely "
    "moves in the first year, so the low end of this range, the largest price move, is the better"
    " guide to a short closure)."
)
ROUTED = (
    " The low end of the lost LNG counts only the importers ATLAS routes; the high end scales "
    "them to world trade (IGU: 437 Mt)."
)


def price_rise(
    lost_mt: tuple[float, float],
    market_bcm: float,
    elasticity: tuple[float, float],
    bcm_per_mt: float,
    seed: int = SEED,
) -> np.ndarray:
    """Draws of the gas price change, %: lost LNG in bcm over the market's use, divided by a
    demand elasticity (magnitude). Both drawn uniformly over their ranges."""
    rng = np.random.default_rng(seed)
    lost = (
        rng.uniform(lost_mt[0], lost_mt[1], DRAWS)
        if lost_mt[1] > lost_mt[0]
        else np.full(DRAWS, lost_mt[0])
    )
    e = rng.uniform(elasticity[0], elasticity[1], DRAWS)
    share = lost * bcm_per_mt / market_bcm
    return np.asarray(share / e * 100)


async def lng_market(db: AsyncSession) -> tuple[float, int, int] | None:
    """The LNG-priced market's gas use in its latest year: (bcm, countries, year); None when
    the Energy Institute data is not visible (it is operator-only)."""
    row = (
        await db.execute(
            text(
                """
                WITH latest AS (
                  SELECT max(o.period_start) AS d FROM series x
                    JOIN datasets_visible ds ON ds.id = x.dataset_id
                    JOIN observations_current o ON o.series_id = x.id
                   WHERE x.dataset_id = 'ei_gas_lng_market'
                )
                SELECT sum(o.value) AS bcm, count(*) AS n,
                       extract(year FROM max(o.period_start))::int AS year
                  FROM series x JOIN datasets_visible ds ON ds.id = x.dataset_id
                  JOIN observations_current o ON o.series_id = x.id
                  JOIN latest l ON o.period_start = l.d
                 WHERE x.dataset_id = 'ei_gas_lng_market' AND o.value IS NOT NULL
                """
            )
        )
    ).first()
    if row is None or not row.bcm:
        return None
    return float(row.bcm), int(row.n), int(row.year)


TERMINAL_RUN = (437 / 501, 1.0)  # a stopped terminal's lost output, share of its capacity
TERMINAL = (
    " {name} stops: {cap:.1f} Mt a year of capacity (GEM), {lo:.0%} to {hi:.0%} of it lost (the "
    "world's 437 Mt traded in 2025, IGU, over 501 Mt a year of operating export capacity, GEM, "
    "up to running full)."
)


class StoppedTerminal(BaseModel):
    """An LNG export terminal a terminal outage stops, with its operating capacity (GEM)."""

    model_config = ConfigDict(frozen=True)
    name: str
    capacity_mt: float


async def gas_price_step(
    db: AsyncSession,
    edges: Edges,
    trapped_mt: float,
    routed_mt: float,
    terminal: StoppedTerminal | None = None,
) -> tuple[Step, np.ndarray] | None:
    """The TTF and JKM step for LNG a closure keeps in or a stopped export terminal does not
    make, with its draws; None with nothing lost, or when the market data is not visible."""
    stopped = (
        (terminal.capacity_mt * TERMINAL_RUN[0], terminal.capacity_mt * TERMINAL_RUN[1])
        if terminal is not None
        else (0.0, 0.0)
    )
    if (trapped_mt <= 0 or routed_mt <= 0) and stopped[1] <= 0:
        return None
    market = await lng_market(db)
    if market is None:
        return None
    bcm, n, year = market
    elasticity = edges.get("lng-to-gas-price", "demand_elasticity")
    per_mt = edges.get("lng-to-gas-price", "bcm_per_mt").low
    scale = max(WORLD_LNG_MT_2025 / routed_mt, 1.0) if routed_mt > 0 else 1.0
    trapped = (max(trapped_mt, 0.0), max(trapped_mt, 0.0) * scale)
    lost = (trapped[0] + stopped[0], trapped[1] + stopped[1])
    draws = price_rise(lost, bcm, (elasticity.low, elasticity.high), per_mt)
    step = Step(
        stage="market",
        place="World",
        node="lng_gas_price",
        label="Gas price where LNG sets it (Europe's TTF, Asia's JKM)",
        value=Range.of(draws, "%"),
        direction="up",
        edges=[*(["hormuz-to-lng"] if trapped[1] > 0 else []), "lng-to-gas-price"],
        evidence=sorted(
            set(edges.evidence.get("hormuz-to-lng", []) if trapped[1] > 0 else [])
            | set(edges.evidence.get("lng-to-gas-price", []))
            | ({"igu-wlr-2026"} if terminal is not None else set())
        ),
        explanation=EXPLANATION.format(
            lost_lo=lost[0],
            lost_hi=lost[1],
            bcm_lo=lost[0] * per_mt,
            bcm_hi=lost[1] * per_mt,
            market=bcm,
            n=n,
            year=year,
            e_lo=elasticity.low,
            e_hi=elasticity.high,
        )
        + (ROUTED if trapped[1] > 0 else "")
        + (
            TERMINAL.format(
                name=terminal.name, cap=terminal.capacity_mt, lo=TERMINAL_RUN[0], hi=TERMINAL_RUN[1]
            )
            if terminal is not None
            else ""
        ),
    )
    return step, draws


# Windows of the 2026 Hormuz closure against February 2026, the month before it; the engine's
# range for a full closure is scored against each, and a miss is kept with its reading.
CHECKS = (
    ("March-June 2026", "2026-03-01", "2026-06-30"),
    ("September 2026", "2026-09-01", "2026-09-30"),
)
MISS_ABOVE = (
    "above: by late summer Europe was refilling storage that stood well below a year earlier, "
    "a pull the one-month price-out does not model"
)


async def ttf_checks(db: AsyncSession, step: Step) -> list[tuple[str, str]]:
    """(label, value) lines scoring the step's range against TTF's move from February 2026;
    empty without the TTF series (operator-only)."""
    if step.value is None:
        return []
    feb = await _ttf_mean(db, "2026-02-01", "2026-02-28")
    if not feb:
        return []
    out = []
    for label, start, end in CHECKS:
        mean = await _ttf_mean(db, start, end)
        if not mean:
            continue
        move = (mean / feb - 1) * 100
        lo, hi = step.value.p10, step.value.p90
        verdict = "inside" if lo <= move <= hi else MISS_ABOVE if move > hi else "below"
        out.append(
            (
                f"Engine against TTF, {label} (Hormuz closed)",
                f"TTF {move:+.0f}% on February (€{feb:.0f} to €{mean:.0f}/MWh); the engine "
                f"{lo:+.0f}% to {hi:+.0f}%: {verdict}",
            )
        )
    return out


async def _ttf_mean(db: AsyncSession, start: str, end: str) -> float | None:
    found = await db.scalar(
        text(
            """
            SELECT avg(o.value) FROM series x
              JOIN datasets_visible d ON d.id = x.dataset_id
              JOIN observations_current o ON o.series_id = x.id
             WHERE x.metric_id = 'european_gas_futures_price'
               AND o.period_start BETWEEN :a AND :b
            """
        ),
        {"a": date.fromisoformat(start), "b": date.fromisoformat(end)},
    )
    return float(found) if found is not None else None


FERTILISER = (
    "Gas is {lo:.0%} to {hi:.0%} of the cost of making ammonia (2003-05 figures; GAO: up to 90%), "
    "and nitrogen fertiliser prices rise when gas prices do (GAO). The fertiliser price moves by "
    "that share of the gas price step above, as if the marginal plant buys LNG-priced gas. Not "
    "modelled: where urea is made (most of it outside Europe, on cheaper gas or coal) and Gulf "
    "urea exports a Hormuz closure also strands."
)


def fertiliser_rise(
    gas_draws: np.ndarray, share: tuple[float, float], seed: int = SEED
) -> np.ndarray:
    """Draws of the nitrogen fertiliser price change, %: gas's cost share x the gas move."""
    rng = np.random.default_rng(seed + 1)
    return np.asarray(gas_draws * rng.uniform(share[0], share[1], gas_draws.size))


def fertiliser_step(edges: Edges, gas_draws: np.ndarray) -> Step:
    """The fertiliser step that follows the gas price step, from that step's draws."""
    p = edges.get("gas-to-fertiliser", "gas_cost_share")
    return Step(
        stage="market",
        place="World",
        node="nitrogen_fertiliser_price",
        label="Nitrogen fertiliser price (urea, ammonia)",
        value=Range.of(fertiliser_rise(gas_draws, (p.low, p.high)), "%"),
        direction="up",
        edges=["gas-to-fertiliser"],
        evidence=sorted(edges.evidence.get("gas-to-fertiliser", [])),
        explanation=FERTILISER.format(lo=p.low, hi=p.high),
    )


UREA_MISS_BELOW = (
    "below: urea fell back while Europe's gas stayed high; most urea is made outside Europe on "
    "cheaper gas or coal, which the pass-through does not model"
)
UREA_MISS_ABOVE = "above: Gulf urea exports were stranded too, which the gas channel does not count"


async def urea_checks(db: AsyncSession, step: Step) -> list[tuple[str, str]]:
    """(label, value) lines scoring the fertiliser step against the World Bank urea price's move
    from February 2026; empty without the Pink Sheet series."""
    if step.value is None:
        return []
    feb = await _urea_mean(db, "2026-02-01", "2026-02-28")
    if not feb:
        return []
    out = []
    for label, start, end in CHECKS:
        mean = await _urea_mean(db, start, end)
        if not mean:
            continue
        move = (mean / feb - 1) * 100
        lo, hi = step.value.p10, step.value.p90
        verdict = (
            "inside" if lo <= move <= hi else UREA_MISS_ABOVE if move > hi else UREA_MISS_BELOW
        )
        out.append(
            (
                f"Engine against urea, {label} (Hormuz closed)",
                f"Urea {move:+.0f}% on February (${feb:.0f} to ${mean:.0f} a tonne); the engine "
                f"{lo:+.0f}% to {hi:+.0f}%: {verdict}",
            )
        )
    return out


async def _urea_mean(db: AsyncSession, start: str, end: str) -> float | None:
    found = await db.scalar(
        text(
            """
            SELECT avg(o.value) FROM series x
              JOIN datasets_visible d ON d.id = x.dataset_id
              JOIN observations_current o ON o.series_id = x.id
             WHERE x.dataset_id = 'world_bank_pink_sheet' AND x.source_key = 'Urea'
               AND o.period_start BETWEEN :a AND :b
            """
        ),
        {"a": date.fromisoformat(start), "b": date.fromisoformat(end)},
    )
    return float(found) if found is not None else None
