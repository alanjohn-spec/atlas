# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Refiners and producers in a scenario (completion plan, phase D).

- A refinery outage (one refinery, or every refinery a hurricane reaches) costs each owner the
  gross margin on the barrels not run: its share of the stopped capacity x how full the
  country's refineries run (the same figure the product shock uses) x its own margin per barrel,
  lowest to highest over the years its 10-K shows, x 365/12 days. Edge
  refinery-outage-to-owner-margin. An owner that files no margin per barrel (ExxonMobil,
  Chevron) is listed as hit, not sized.
- A crude move raises each producer's revenue by its crude production a day x the move at the
  starting Brent price, a month. Gross of hedges, royalties and its discount to Brent; NGLs and
  gas are not counted. Edge crude-to-us-producers.
- Refiners that keep running through a crude shock are not sized: the margin's direction is not
  known until product prices are (plan F16). Edge margins-to-us-refiners.
- India's oil marketing companies (IOC, BPCL, HPCL) pay the crude rise on the petrol and diesel
  they sell when the pump price is held: their sales (own report) x the rise a tonne (7.33
  barrels a tonne, as everywhere in ATLAS) x the share not passed on, which is 1 minus the
  pass-through on crude-to-india-diesel (0.3 to 1.2, so 0 to 70% held). Low pairs the low price
  move with nothing held, high the high move with 70% held. Edge india-gate-to-omcs.

Revenue is the yardstick: SEC XBRL (sec_energy_companies) for US filers; for an Indian company
its own report's rupees at the World Bank's official rate for the year the financial year
starts in (FY 2025-26 at the 2025 rate), as for the fuel users."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

DAYS_A_MONTH = 365 / 12
BARRELS_PER_TONNE = 7.33  # EI approximate conversion, as ppac_refineries.py
CRORE = 1e7


class StoppedRefinery(BaseModel):
    """A refinery a product shock stops, with how full it was running (0-1)."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    bpd: float
    utilisation: float


class EnergyHit(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    role: str  # refiner, producer, integrated, oil_marketing
    side: Literal["loses", "gains"]
    channel: str
    usd_m_month: list[float] | None  # [low, high]; None when listed but not sized
    revenue_usd_m: float | None  # the latest calendar year's revenue (SEC)
    revenue_year: int | None
    share_of_revenue: list[float] | None  # usd_m_month as a share of a month's revenue, 0-1
    sized: str
    edge: str
    evidence: str | None  # the filing its figures are from
    refineries: list[str] = []  # for an outage: the owner's refineries that stop
    runs_bpd: float | None = None  # for an outage: the owner's share of the runs that stop


class EnergyView(BaseModel):
    model_config = ConfigDict(frozen=True)
    hits: list[EnergyHit]
    # Of the capacity a product shock stops, the share whose owner ATLAS lists (0-1); None
    # without a refinery shock. The rest belongs to owners with no filed figures here.
    outage_owned_share: float | None = None
    note: str


NOTE = (
    "Refiners and producers from their 10-K filings (each figure quoted). A refinery outage "
    "costs the owner its gross margin on the barrels not run (its own margin per barrel, lowest "
    "to highest over the years filed); operating costs mostly continue. A crude rise adds a "
    "producer's crude production x the price move, gross of hedges, royalties and its discount "
    "to Brent; NGLs and gas are not counted. Refiners still running through a crude shock are "
    "not sized: whether their margin rises or falls depends on product prices, which ATLAS sizes "
    "by direction only. India's oil marketing companies pay the crude rise on their petrol and "
    "diesel that a held pump price does not pass on (0 to 70% held, the pass-through on "
    "crude-to-india-diesel), before any tax cut and before their refining gain; their revenue "
    "is converted at the World Bank's official rupee rate."
)


def margin_loss(owned_runs_bpd: float, margin_usd_bbl: tuple[float, float]) -> list[float]:
    """[low, high] gross margin forgone a month, $ million."""
    lo, hi = sorted(margin_usd_bbl)
    month = owned_runs_bpd * DAYS_A_MONTH / 1e6
    return [round(month * lo, 1), round(month * hi, 1)]


def crude_gain(crude_bpd: float, base_brent: float, rise_pct: tuple[float, float]) -> list[float]:
    """[low, high] extra crude revenue a month, $ million, at the starting Brent price."""
    month = crude_bpd * DAYS_A_MONTH * base_brent / 1e6
    return [round(month * rise_pct[0] / 100, 1), round(month * rise_pct[1] / 100, 1)]


def held_loss(
    mt_year: float,
    base_brent: float,
    rise_pct: tuple[float, float],
    pass_through: tuple[float, float],
) -> list[float]:
    """[low, high] crude rise a month on `mt_year` tonnes of fuel that the pump price does not
    pass on, $ million. `pass_through` is the crude-to-india-diesel range (cents at the pump per
    cent of crude a litre): held = 1 - pass-through, never below 0."""
    held_lo = max(0.0, 1 - pass_through[1])
    held_hi = max(0.0, 1 - pass_through[0])
    month = mt_year / 12 * BARRELS_PER_TONNE * base_brent / 1e6
    return [
        round(month * max(rise_pct[0], 0) / 100 * held_lo, 1),
        round(month * max(rise_pct[1], 0) / 100 * held_hi, 1),
    ]


def revenue_share(usd: list[float] | None, revenue_year_m: float | None) -> list[float] | None:
    if usd is None or not revenue_year_m:
        return None
    return [round(u / (revenue_year_m / 12), 4) for u in usd]


async def _companies(db: AsyncSession, ids: Iterable[UUID] | None = None) -> list[Any]:
    """Energy companies (they carry refining or production figures) with their latest revenue."""
    return list(
        (
            await db.execute(
                text(
                    """
                    SELECT e.id, e.name, e.metadata->>'role' AS role,
                           e.metadata->'refining' AS refining,
                           e.metadata->'production' AS production,
                           r.value AS revenue, extract(year FROM r.period_start)::int AS year
                      FROM entities e
                      JOIN sources_visible s ON s.id = e.source_id
                      LEFT JOIN LATERAL (
                        SELECT o.value, o.period_start FROM series x
                          JOIN datasets_visible d ON d.id = x.dataset_id
                          JOIN observations_current o ON o.series_id = x.id
                         WHERE x.entity_id = e.id AND x.metric_id = 'company_revenue'
                         ORDER BY o.period_start DESC LIMIT 1
                      ) r ON true
                     WHERE e.type_id = 'company'
                       AND (e.metadata ? 'refining' OR e.metadata ? 'production'
                            OR e.metadata ? 'marketing')
                       AND (CAST(:ids AS uuid[]) IS NULL OR e.id = ANY(CAST(:ids AS uuid[])))
                     ORDER BY e.name
                    """
                ),
                {"ids": None if ids is None else [str(i) for i in ids]},
            )
        ).all()
    )


async def outage_losses(db: AsyncSession, stopped: list[StoppedRefinery]) -> list[EnergyHit]:
    """Owners of the stopped refineries (EIA parent links), with the margin they forgo."""
    if not stopped:
        return []
    by_id = {s.id: s for s in stopped}
    links = (
        await db.execute(
            text(
                """
                SELECT l.subject_id, l.object_id, l.share FROM entity_links l
                  JOIN sources_visible s ON s.id = l.source_id
                 WHERE l.relation = 'owns' AND l.object_id = ANY(CAST(:r AS uuid[]))
                """
            ),
            {"r": [str(i) for i in by_id]},
        )
    ).all()
    runs: dict[UUID, float] = {}
    names: dict[UUID, list[str]] = {}
    for link in links:
        s = by_id[link.object_id]
        share = (link.share if link.share is not None else 100.0) / 100
        runs[link.subject_id] = runs.get(link.subject_id, 0.0) + s.bpd * share * s.utilisation
        names.setdefault(link.subject_id, []).append(s.name)
    hits: list[EnergyHit] = []
    for c in await _companies(db, runs):
        bpd = runs[c.id]
        refining = c.refining
        lo, hi = refining["margin_usd_bbl"] if refining else (0.0, 0.0)
        usd = margin_loss(bpd, (lo, hi)) if refining else None
        sized = (
            f"{bpd / 1000:,.0f} thousand b/d of its runs stop; its {refining['margin_name']} was "
            f"${refining['margin_usd_bbl'][0]:.2f} to ${refining['margin_usd_bbl'][1]:.2f} a "
            f"barrel in {refining['margin_years'][0]}-{refining['margin_years'][-1]} (10-K)."
            if refining
            else f"{bpd / 1000:,.0f} thousand b/d of its runs stop; it files no margin per "
            "barrel, so the loss is not sized."
        )
        hits.append(
            EnergyHit(
                id=c.id,
                name=c.name,
                role=c.role,
                side="loses",
                channel="Refining margin lost on the stopped refineries",
                usd_m_month=usd,
                revenue_usd_m=float(c.revenue) if c.revenue else None,
                revenue_year=c.year,
                share_of_revenue=revenue_share(usd, float(c.revenue) if c.revenue else None),
                sized=sized,
                edge="refinery-outage-to-owner-margin",
                evidence=refining["evidence"] if refining else None,
                refineries=sorted(names[c.id]),
                runs_bpd=round(bpd),
            )
        )
    return sorted(hits, key=lambda h: -(h.usd_m_month[1] if h.usd_m_month else 0))


class StoppedField(BaseModel):
    """An oil field a field outage stops, with its liquids output (GEM)."""

    model_config = ConfigDict(frozen=True)
    id: UUID
    name: str
    bpd: float


async def field_losses(db: AsyncSession, field: StoppedField, base_brent: float) -> list[EnergyHit]:
    """ATLAS's energy companies that own the stopped field (GEM parents, merged through their
    GEM ids): their share of the field's crude sales lost a month, at the starting Brent price.
    Gross: the higher price on their other output is the producer channel, shown apart."""
    rows = (
        await db.execute(
            text(
                """
                SELECT c.id, c.name, c.metadata->>'role' AS role, l.share
                  FROM entity_links l
                  JOIN sources_visible ls ON ls.id = l.source_id
                  JOIN entities c ON c.id = l.subject_id AND c.type_id = 'company'
                 WHERE l.relation = 'owns' AND l.object_id = :f
                   AND (c.metadata ? 'production' OR c.metadata ? 'refining'
                        OR c.metadata ? 'marketing')
                """
            ),
            {"f": field.id},
        )
    ).all()
    revenue = {c.id: c for c in await _companies(db, [r.id for r in rows])}
    hits: list[EnergyHit] = []
    for r in rows:
        share = (float(r.share) if r.share is not None else 100.0) / 100
        lost = round(field.bpd * share * DAYS_A_MONTH * base_brent / 1e6, 1)
        c = revenue.get(r.id)
        rev = float(c.revenue) if c is not None and c.revenue else None
        usd = [lost, lost]
        hits.append(
            EnergyHit(
                id=r.id,
                name=r.name,
                role=r.role,
                side="loses",
                channel="Crude sales lost on the stopped field",
                usd_m_month=usd,
                revenue_usd_m=rev,
                revenue_year=c.year if c is not None else None,
                share_of_revenue=revenue_share(usd, rev),
                sized=(
                    f"Its {share:.0%} of {field.name}, {field.bpd / 1000:,.0f} thousand b/d (GEM), "
                    f"at ${base_brent:.0f} Brent. Gross: what the higher price adds on its other "
                    "output is the producer row."
                ),
                edge="field-outage-to-owners",
                evidence=None,
            )
        )
    return sorted(hits, key=lambda h: -(h.usd_m_month[1] if h.usd_m_month else 0))


async def producer_gains(
    db: AsyncSession, base_brent: float, rise_pct: tuple[float, float]
) -> list[EnergyHit]:
    """Producers' extra crude revenue a month at the scenario's price range."""
    hits: list[EnergyHit] = []
    for c in await _companies(db):
        production = c.production
        if not production:
            continue
        usd = crude_gain(float(production["crude_bpd"]), base_brent, rise_pct)
        revenue = float(c.revenue) if c.revenue else None
        hits.append(
            EnergyHit(
                id=c.id,
                name=c.name,
                role=c.role,
                side="gains",  # a gain channel; negative when the price falls
                channel=f"Higher price on its crude ({production['year']} production, 10-K)",
                usd_m_month=usd,
                revenue_usd_m=revenue,
                revenue_year=c.year,
                share_of_revenue=revenue_share(usd, revenue),
                sized=(
                    f"{production['crude_bpd'] / 1000:,.0f} thousand b/d of {production['basis']} "
                    f"in {production['year']}, at ${base_brent:.0f} Brent moved "
                    f"{rise_pct[0]:+.0f}% to {rise_pct[1]:+.0f}%."
                ),
                edge="crude-to-us-producers",
                evidence=production["evidence"],
            )
        )
    return sorted(hits, key=lambda h: -(h.usd_m_month[1] if h.usd_m_month else 0))


async def _fx(db: AsyncSession, country: UUID | None, year: int) -> float | None:
    """Local currency per US$ for `country` in `year` (World Bank PA.NUS.FCRF), or its latest
    earlier year."""
    if country is None:
        return None
    found = await db.scalar(
        text(
            """
            SELECT o.value FROM series x
              JOIN datasets_visible d ON d.id = x.dataset_id
              JOIN observations_current o ON o.series_id = x.id
             WHERE x.metric_id = 'exchange_rate_lcu_per_usd' AND x.entity_id = :c
               AND extract(year FROM o.period_start) <= :y AND o.value > 0
             ORDER BY o.period_start DESC LIMIT 1
            """
        ),
        {"c": country, "y": year},
    )
    return float(found) if found is not None else None


async def held_price_losses(
    db: AsyncSession,
    base_brent: float,
    rise_pct: tuple[float, float],
    pass_through: tuple[float, float],
) -> list[EnergyHit]:
    """India's oil marketing companies: the crude rise on their petrol and diesel that a held
    pump price leaves with them, a month. Nothing when crude does not rise: a fall held at the
    pump is a gain to them that ATLAS does not size."""
    if rise_pct[1] <= 0:
        return []
    rows = (
        await db.execute(
            text(
                """
                SELECT e.id, e.name, e.country_id, e.metadata->>'role' AS role,
                       e.metadata->'marketing' AS marketing, e.metadata->'revenue' AS revenue
                  FROM entities e JOIN sources_visible s ON s.id = e.source_id
                 WHERE e.type_id = 'company' AND e.metadata ? 'marketing'
                 ORDER BY e.name
                """
            )
        )
    ).all()
    hits: list[EnergyHit] = []
    for r in rows:
        m = r.marketing
        usd = held_loss(float(m["petrol_diesel_mt"]), base_brent, rise_pct, pass_through)
        revenue_m = None
        if r.revenue:
            fx = await _fx(db, r.country_id, int(str(r.revenue["fy"])[:4]))
            if fx:
                revenue_m = round(float(r.revenue["inr_crore"]) * CRORE / fx / 1e6, 1)
        held = (max(0.0, 1 - pass_through[1]), max(0.0, 1 - pass_through[0]))
        hits.append(
            EnergyHit(
                id=r.id,
                name=r.name,
                role=r.role,
                side="loses",
                channel="Crude rise held off the pump price on its petrol and diesel",
                usd_m_month=usd,
                revenue_usd_m=revenue_m,
                revenue_year=int(str(r.revenue["fy"])[:4]) + 1 if r.revenue else None,
                share_of_revenue=revenue_share(usd, revenue_m),
                sized=(
                    f"{m['petrol_diesel_mt'] / 1e6:.2f} million tonnes of petrol and diesel sold "
                    f"in FY {m['fy']} (its report), at ${base_brent:.0f} Brent moved "
                    f"{rise_pct[0]:+.0f}% to {rise_pct[1]:+.0f}%, {held[0]:.0%} to {held[1]:.0%} "
                    "of it held off the pump (crude-to-india-diesel pass-through). Before any tax "
                    "cut and before its own refining gain."
                ),
                edge="india-gate-to-omcs",
                evidence=str(m["evidence"]),
            )
        )
    return sorted(hits, key=lambda h: -(h.usd_m_month[1] if h.usd_m_month else 0))


async def energy_view(
    db: AsyncSession,
    stopped: list[StoppedRefinery],
    base_brent: float,
    rise_pct: tuple[float, float] | None,
    pass_through: tuple[float, float] | None = None,
    field: StoppedField | None = None,
) -> EnergyView | None:
    hits = await outage_losses(db, stopped)
    if field is not None:
        hits += await field_losses(db, field, base_brent)
    owned_share = None
    if stopped:
        runs = sum(s.bpd * s.utilisation for s in stopped)
        owned = sum(_runs(h) for h in hits)
        owned_share = round(min(owned / runs, 1.0), 3) if runs else None
    if rise_pct is not None:
        # No price move, no producer row: "gains $0m to $0m" says nothing true.
        hits += [
            h for h in await producer_gains(db, base_brent, rise_pct) if any(h.usd_m_month or [])
        ]
        if pass_through is not None:
            hits += await held_price_losses(db, base_brent, rise_pct, pass_through)
    return EnergyView(hits=hits, outage_owned_share=owned_share, note=NOTE) if hits else None


def _runs(hit: EnergyHit) -> float:
    return hit.runs_bpd or 0.0
