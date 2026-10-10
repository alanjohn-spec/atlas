# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Country data layers for the map: one number per country for a measure, a year and (for
changes) a span of years, so the map can colour countries by increase or decrease.

Every value is computed here from stored observations of visible series (datasets_visible),
with the years it compares, so the map colour, its legend, the hover text and the country
panel cannot disagree. Oil layers use calendar-year totals of the monthly series and only
years with all twelve months; a year in progress is never compared with a full one."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core import oil_cover
from atlas_core.errors import InvalidInputError
from atlas_core.provenance import DataMeta, Envelope, SourceRef

Measure = Literal[
    "data_series",
    "population",
    "population_change",
    "population_growth",
    "net_migration_rate",
    "crude_production_change",
    "crude_imports_change",
    "crude_exports_change",
    "refinery_intake_change",
    "refining_capacity",
    "diesel_pass_through",
    "via_hormuz",
    "via_malacca",
    "via_bab_el_mandeb",
    "via_suez",
    "via_cape",
    "gas_storage_vs_last_year",
    "days_of_cover",
]
SPANS = (1, 3, 5, 10, 20, 40)

# measure -> (metric, label, kind). kind: level | change | rate | migration
LAYERS: dict[str, tuple[str, str, str]] = {
    "population": ("population_total", "Population", "level"),
    "population_change": ("population_total", "Population change", "change"),
    "population_growth": ("population_growth_rate", "Population growth", "rate"),
    "net_migration_rate": ("net_migration", "Net migration per 1,000 people", "migration"),
    "crude_production_change": ("crude_production_volume", "Crude oil production change", "change"),
    "crude_imports_change": ("crude_imports_volume", "Crude oil imports change", "change"),
    "crude_exports_change": ("crude_exports_volume", "Crude oil exports change", "change"),
    "refinery_intake_change": ("refinery_intake_volume", "Refinery crude intake change", "change"),
    "refining_capacity": ("refining_capacity", "Refining capacity", "level"),
}
# Where JODI has no quantities for a country, these fill in: measure -> monthly-rate metric whose
# complete calendar years are averaged (EIA international, for Russia, Iraq, Iran, the UAE...).
# A change in the average daily rate is the same % as the change in the year's total.
FALLBACK = {"crude_production_change": "crude_production_monthly_rate"}
MONTHLY_RATES = {"crude_production_monthly_rate"}
MONTHLY = {
    "crude_production_volume",
    "crude_imports_volume",
    "crude_exports_volume",
    "refinery_intake_volume",
}


class CountryValue(BaseModel):
    model_config = ConfigDict(frozen=True)
    entity_id: UUID
    name: str
    value: float
    year: int | None = None  # the (end) year the value describes
    from_year: int | None = None  # changes: the start year
    from_value: float | None = None
    to_value: float | None = None
    unit: str | None = None  # unit of from_value / to_value
    month: date | None = None  # monthly measures: the month the value is for


class CountryMeasure(BaseModel):
    model_config = ConfigDict(frozen=True)
    measure: Measure
    label: str
    unit: str
    years: int | None  # span for changes
    year: int | None  # the end year asked for (None: each country's latest)
    year_min: int | None  # the range of end years this measure can show
    year_max: int | None
    scale: Literal["sequential", "diverging"]
    center: float = 0.0  # the diverging midpoint (1 for a pass-through: crude passed on in full)
    note: str
    values: list[CountryValue]


async def yearly(db: AsyncSession, metric: str) -> dict[UUID, tuple[str, dict[int, float], str]]:
    """Country -> (name, year -> value, unit). Monthly metrics become calendar-year totals of
    complete years; when a country has the metric from several sources, JODI is used (the one
    source that covers every country, so countries are compared like for like)."""
    rows = (
        await db.execute(
            text(
                """
                SELECT x.entity_id, e.name, x.dataset_id, x.unit_id, o.period_start, o.value
                  FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN entities e ON e.id = x.entity_id AND e.type_id = 'country'
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = :metric AND o.value IS NOT NULL
                """
            ),
            {"metric": metric},
        )
    ).all()
    chosen: dict[UUID, str] = {}
    for r in rows:
        prior = chosen.get(r.entity_id)
        if prior is None or (r.dataset_id.startswith("jodi") and not prior.startswith("jodi")):
            chosen[r.entity_id] = r.dataset_id
    names: dict[UUID, str] = {}
    units: dict[UUID, str] = {}
    by: dict[UUID, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if chosen[r.entity_id] != r.dataset_id:
            continue
        names[r.entity_id] = r.name
        units[r.entity_id] = r.unit_id
        by[r.entity_id][r.period_start.year].append(float(r.value))
    out: dict[UUID, tuple[str, dict[int, float], str]] = {}
    for eid, per_year in by.items():
        if metric in MONTHLY:
            ys = {y: sum(v) for y, v in per_year.items() if len(v) == 12}
        elif metric in MONTHLY_RATES:
            ys = {y: sum(v) / 12 for y, v in per_year.items() if len(v) == 12}
        else:
            ys = {y: v[-1] for y, v in per_year.items()}
        if ys:
            out[eid] = (names[eid], ys, units[eid])
    return out


def change(
    years: dict[int, float], span: int, end: int | None
) -> tuple[int, int, float, float, float] | None:
    """(from_year, to_year, from_value, to_value, % change) over `span` years ending at `end`
    (each country's latest year when None); None when either end is missing."""
    if not years:
        return None
    last = end if end is not None else max(years)
    first = last - span
    if last not in years or first not in years or years[first] <= 0:
        return None
    return first, last, years[first], years[last], (years[last] / years[first] - 1) * 100


def average(years: dict[int, float], span: int, end: int) -> float | None:
    """Mean of the yearly values over the `span` years ending at `end` (all must be present)."""
    window = range(end - span + 1, end + 1)
    if any(y not in years for y in window):
        return None
    return sum(years[y] for y in window) / span


def migration(
    moves: dict[int, float], pops: dict[int, float], span: int, end: int
) -> tuple[int, float, float] | None:
    """(first year, net people moving in over the `span` years ending at `end`, that total per
    1,000 people living there the year before the first year). None when a year is missing."""
    first = end - span + 1
    if any(y not in moves for y in range(first, end + 1)):
        return None
    base = pops.get(first - 1) or pops.get(first)
    if not base:
        return None
    total = sum(moves[y] for y in range(first, end + 1))
    return first, total, total / base * 1000


async def _sources(
    db: AsyncSession, metric: str | None, *, countries_only: bool = True
) -> list[SourceRef]:
    rows = (
        await db.execute(
            text(
                "SELECT DISTINCT s.id, s.name, s.publisher, coalesce(l.attribution, s.name) "
                "AS attribution, l.url, l.tier, s.is_demo FROM series x "
                "JOIN datasets_visible d ON d.id = x.dataset_id "
                "JOIN data_sources s ON s.id = d.source_id "
                "LEFT JOIN licence_records l ON l.id = d.licence_id "
                "JOIN entities e ON e.id = x.entity_id "
                "AND (e.type_id = 'country' OR NOT CAST(:countries AS boolean)) "
                "WHERE (CAST(:metric AS text) IS NULL OR x.metric_id = :metric) AND NOT s.is_demo"
            ),
            {"metric": metric, "countries": countries_only},
        )
    ).all()
    return [
        SourceRef(
            id=r.id,
            name=r.name,
            publisher=r.publisher,
            attribution=r.attribution,
            licence_url=r.url,
            tier=r.tier,
            is_demo=r.is_demo,
        )
        for r in rows
    ]


NOTES = {
    "level": "Midyear population.",
    "rate": "Annual population growth (% a year), averaged over the years chosen.",
    "migration": "People moving in minus people moving out over the years chosen, per 1,000 "
    "people living there at the start. UN estimates, revised with each World Population "
    "Prospects.",
}
UNITS = {"level": "people", "rate": "% a year", "migration": "per 1,000", "change": "%"}
# A level other than population says what it is and where it comes from.
MEASURE_NOTES = {
    "refining_capacity": "Crude distillation capacity at the end of the year, thousand barrels "
    "a day (Energy Institute Statistical Review, which includes ICIS and S&P Global data; "
    "operator only). What a country could refine, not what it did.",
}
MEASURE_UNITS = {"refining_capacity": "kb/d"}


async def country_measure(
    db: AsyncSession, measure: Measure, *, years: int = 10, year: int | None = None
) -> Envelope[CountryMeasure]:
    if years not in SPANS:
        raise InvalidInputError(f"years must be one of {', '.join(map(str, SPANS))}.")
    if measure == "diesel_pass_through":
        return await _pass_through(db)
    if measure in VIA:
        return await _via(db, measure)
    if measure == "gas_storage_vs_last_year":
        return await _gas_storage(db)
    if measure == "days_of_cover":
        return await _days_of_cover(db)
    if measure == "data_series":
        rows = (
            await db.execute(
                text(
                    "SELECT e.id, e.name, count(DISTINCT x.id) AS n FROM entities e "
                    "JOIN series x ON x.entity_id = e.id "
                    "JOIN datasets_visible d ON d.id = x.dataset_id "
                    "WHERE e.type_id = 'country' GROUP BY e.id, e.name"
                )
            )
        ).all()
        result = CountryMeasure(
            measure=measure,
            label="Data in ATLAS",
            unit="series",
            years=None,
            year=None,
            year_min=None,
            year_max=None,
            scale="sequential",
            note="How many data series ATLAS holds for each country (oil, gas, prices, people).",
            values=[CountryValue(entity_id=r.id, name=r.name, value=float(r.n)) for r in rows],
        )
        return Envelope(data=result, meta=DataMeta.of(await _sources(db, None), None))

    metric, label, kind = LAYERS[measure]
    data = await yearly(db, metric)
    fallback = FALLBACK.get(measure)
    if fallback:
        for eid, found in (await yearly(db, fallback)).items():
            data.setdefault(eid, found)
    all_years = sorted({y for _, ys, _ in data.values() for y in ys})
    pops = await yearly(db, "population_total") if kind == "migration" else {}
    values: list[CountryValue] = []
    for eid, (name, ys, unit) in data.items():
        if kind == "change":
            got = change(ys, years, year)
            if got:
                first, last, a, b, pct = got
                values.append(
                    CountryValue(
                        entity_id=eid,
                        name=name,
                        value=pct,
                        year=last,
                        from_year=first,
                        from_value=a,
                        to_value=b,
                        unit=unit,
                    )
                )
            continue
        y = year if year is not None else max(ys)
        if y not in ys:
            continue
        if kind == "migration":
            got_m = migration(ys, pops.get(eid, ("", {}, ""))[1], years, y)
            if got_m:
                first, people, per_1000 = got_m
                values.append(
                    CountryValue(
                        entity_id=eid,
                        name=name,
                        value=per_1000,
                        year=y,
                        from_year=first,
                        to_value=people,
                        unit="persons",
                    )
                )
            continue
        if kind == "rate":
            avg = average(ys, years, y)
            if avg is not None:
                values.append(
                    CountryValue(
                        entity_id=eid,
                        name=name,
                        value=avg,
                        year=y,
                        from_year=y - years + 1,
                        unit=unit,
                    )
                )
            continue
        values.append(CountryValue(entity_id=eid, name=name, value=ys[y], year=y, unit=unit))

    is_change = kind == "change"
    spanned = kind in ("change", "rate", "migration")
    suffix = (
        f" over {years} years"
        if is_change
        else ""
        if not spanned
        else (f", {years}-year {'average' if kind == 'rate' else 'total'}" if years > 1 else "")
    )
    note = NOTES.get(kind) or (
        f"Change over {years} years to the chosen year"
        + (
            ", from calendar-year totals of the monthly figures (complete years only)."
            if metric in MONTHLY
            else "."
        )
        + (
            " JODI where the country reports to it; EIA international estimates for the rest "
            "(Russia, Iraq, Iran, the UAE, Brazil and others), compared as yearly average rates."
            if fallback
            else ""
        )
    )
    note = MEASURE_NOTES.get(measure, note)
    result = CountryMeasure(
        measure=measure,
        label=label + suffix,
        unit=MEASURE_UNITS.get(measure, UNITS[kind]),
        years=years if spanned else None,
        year=year,
        year_min=(all_years[0] + (years if is_change else years - 1 if spanned else 0))
        if all_years
        else None,
        year_max=all_years[-1] if all_years else None,
        scale="sequential" if kind == "level" else "diverging",
        note=note,
        values=values,
    )
    refs = await _sources(db, metric) + (await _sources(db, fallback) if fallback else [])
    return Envelope(data=result, meta=DataMeta.of(refs, None))


# The 2020-22 oil rise: Brent from its December 2020 average to its June 2022 peak month.
EPISODE = (date(2020, 12, 1), date(2022, 6, 1))
BARREL_LITRES = 158.987  # US oil barrel = 42 US gallons (definition)


async def pass_through_values(db: AsyncSession) -> tuple[dict[date, float], list[CountryValue]]:
    """Brent's average in each EPISODE month, and each country's diesel pass-through over the
    episode (CountryValue: value, and the diesel price at both ends). Shared by the map layer and
    the scenario's pump gate (causal/pump.py), so both say the same number."""
    brent = (
        await db.execute(
            text(
                """
                SELECT date_trunc('month', o.period_start)::date AS m, avg(o.value) AS v
                  FROM series x JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN data_sources s ON s.id = d.source_id AND NOT s.is_demo
                  JOIN entity_external_ids k ON k.entity_id = x.entity_id
                       AND k.scheme = 'atlas_commodity' AND k.value = 'brent'
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = 'crude_spot_price'
                   AND date_trunc('month', o.period_start)::date = ANY(:months)
                 GROUP BY 1
                """
            ),
            {"months": list(EPISODE)},
        )
    ).all()
    crude = {r.m: float(r.v) for r in brent}
    rows = (
        await db.execute(
            text(
                """
                SELECT x.entity_id, e.name, o.period_start, o.value
                  FROM series x JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN entities e ON e.id = x.entity_id AND e.type_id = 'country'
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = 'retail_diesel_price' AND o.period_start = ANY(:months)
                """
            ),
            {"months": list(EPISODE)},
        )
    ).all()
    values: list[CountryValue] = []
    if len(crude) == 2:
        d_crude = (crude[EPISODE[1]] - crude[EPISODE[0]]) / BARREL_LITRES  # USD a litre
        by: dict[UUID, dict[date, float]] = defaultdict(dict)
        names: dict[UUID, str] = {}
        for r in rows:
            by[r.entity_id][r.period_start] = float(r.value)
            names[r.entity_id] = r.name
        for eid, p in by.items():
            if EPISODE[0] in p and EPISODE[1] in p:
                values.append(
                    CountryValue(
                        entity_id=eid,
                        name=names[eid],
                        value=(p[EPISODE[1]] - p[EPISODE[0]]) / d_crude,
                        year=EPISODE[1].year,
                        from_year=EPISODE[0].year,
                        from_value=p[EPISODE[0]],
                        to_value=p[EPISODE[1]],
                        unit="usd_l",
                    )
                )
    return crude, values


async def _pass_through(db: AsyncSession) -> Envelope[CountryMeasure]:
    """How many US cents a litre of pump diesel rose per cent of crude, over the 2020-22 oil rise.
    Both in US dollars, so a currency that fell against the dollar shows as lower pass-through
    (the local price may still have risen). Computed from stored series; nothing is fitted."""
    crude, values = await pass_through_values(db)
    note = (
        "Cents a litre that pump diesel rose per cent of crude, December 2020 to June 2022 "
        + (
            f"(Brent ${crude[EPISODE[0]]:.0f} to ${crude[EPISODE[1]]:.0f} a barrel). "
            if len(crude) == 2
            else ". "
        )
        + "About 1 passes crude on in full; below 1 means prices were held down (subsidies, "
        "managed prices, tax cuts) or the currency fell; above 1 means margins or taxes rose too. "
        "In US dollars, from the World Bank Global Fuel Prices Database."
    )
    result = CountryMeasure(
        measure="diesel_pass_through",
        label="Diesel pass-through, 2020-22 oil rise",
        unit="cents per cent of crude",
        years=None,
        year=EPISODE[1].year,
        year_min=None,
        year_max=None,
        scale="diverging",
        center=1.0,
        note=note,
        values=values,
    )
    refs = await _sources(db, "retail_diesel_price") + await _sources(
        db, "crude_spot_price", countries_only=False
    )
    return Envelope(data=result, meta=DataMeta.of(refs, None))


# Route exposure layers: share of a country's crude imports that pass one chokepoint.
VIA = {
    "via_hormuz": ("chokepoint6", "Strait of Hormuz"),
    "via_malacca": ("chokepoint5", "Malacca Strait"),
    "via_bab_el_mandeb": ("chokepoint4", "Bab el-Mandeb Strait"),
    "via_suez": ("chokepoint1", "Suez Canal"),
    "via_cape": ("chokepoint7", "Cape of Good Hope"),
}


async def _via(db: AsyncSession, measure: Measure) -> Envelope[CountryMeasure]:
    """Share of each importer's crude that passes one chokepoint, from the stored route exposure
    (atlas routes exposure). Derived from personal-use data, so read through sources_visible."""
    key, name = VIA[measure]
    rows = (
        await db.execute(
            text(
                """
                SELECT e.id, e.name, r.period_from, r.period_to,
                       coalesce(sum(r.share) FILTER (WHERE r.passage = :key), 0) AS share,
                       coalesce(sum(r.crude_kt) FILTER (WHERE r.passage = :key), 0) AS kt
                  FROM route_exposure r JOIN sources_visible s ON s.id = r.source_id
                  JOIN entities e ON e.id = r.country_id AND r.side = 'import'
                       AND r.commodity = 'crude'
                 GROUP BY e.id, e.name, r.period_from, r.period_to
                """
            ),
            {"key": key},
        )
    ).all()
    values = [
        CountryValue(
            entity_id=r.id,
            name=r.name,
            value=float(r.share) * 100,
            year=r.period_to.year,
            from_year=r.period_from.year,
            to_value=float(r.kt),
            unit="kt",
        )
        for r in rows
    ]
    result = CountryMeasure(
        measure=measure,
        label=f"Crude imports via {name}",
        unit="%",
        years=None,
        year=None,
        year_min=None,
        year_max=None,
        scale="sequential",
        note=(
            f"Share of the country's crude imports whose sea route passes {name}, over the 12 "
            "months it last reported before the 2026 Hormuz closure. An estimate: UN Comtrade "
            "flows by origin, split across each side's busiest tanker ports (IMF PortWatch) and "
            "routed for a Suezmax. Pipeline flows (Canada to the US, Russia to China) are not "
            "counted as passing any strait."
        ),
        values=values,
    )
    refs = (
        await db.execute(
            text(
                "SELECT s.id, s.name, s.publisher, coalesce(l.attribution, s.name) AS attribution, "
                "l.url, l.tier, s.is_demo FROM sources_visible s "
                "LEFT JOIN licence_records l ON l.id = s.licence_id "
                "WHERE s.id IN ('un_comtrade', 'imf_portwatch')"
            )
        )
    ).all()
    sources = [
        SourceRef(
            id=r.id,
            name=r.name,
            publisher=r.publisher,
            attribution=r.attribution,
            licence_url=r.url,
            tier=r.tier,
            is_demo=r.is_demo,
        )
        for r in refs
    ]
    return Envelope(data=result, meta=DataMeta.of(sources, None))


async def _gas_storage(db: AsyncSession) -> Envelope[CountryMeasure]:
    """Each country's latest gas storage % full minus the same gas day a year earlier (GIE
    AGSI+), in percentage points. Personal-use data, read through datasets_visible."""
    rows = (
        await db.execute(
            text(
                """
                WITH latest AS (
                  SELECT x.id, x.entity_id, max(o.period_start) AS day
                    FROM series x JOIN datasets_visible d ON d.id = x.dataset_id
                    JOIN observations_current o ON o.series_id = x.id
                   WHERE x.metric_id = 'gas_storage_full'
                   GROUP BY x.id, x.entity_id
                )
                SELECT e.id, e.name, l.day, now_.value AS now_v, ago.value AS ago_v
                  FROM latest l JOIN entities e ON e.id = l.entity_id AND e.type_id = 'country'
                  JOIN observations_current now_ ON now_.series_id = l.id
                       AND now_.period_start = l.day
                  JOIN observations_current ago ON ago.series_id = l.id
                       AND ago.period_start = (l.day - interval '1 year')::date
                """
            )
        )
    ).all()
    values = [
        CountryValue(
            entity_id=r.id,
            name=r.name,
            value=float(r.now_v) - float(r.ago_v),
            year=r.day.year,
            from_year=r.day.year - 1,
            from_value=float(r.ago_v),
            to_value=float(r.now_v),
            unit="percent",
        )
        for r in rows
    ]
    day = max((r.day for r in rows), default=None)
    result = CountryMeasure(
        measure="gas_storage_vs_last_year",
        label="Gas storage vs a year ago",
        unit="points",
        years=None,
        year=day.year if day else None,
        year_min=None,
        year_max=None,
        scale="diverging",
        note=(
            "Gas storage % full on the latest gas day"
            + (f" ({day})" if day else "")
            + " minus the same day a year earlier, in percentage points. Below zero: less gas "
            "going into winter than last year. GIE AGSI+, as reported by storage operators."
        ),
        values=values,
    )
    return Envelope(data=result, meta=DataMeta.of(await _sources(db, "gas_storage_full"), None))


async def _days_of_cover(db: AsyncSession) -> Envelope[CountryMeasure]:
    """Each country's days of oil cover in its latest month with crude stocks, products stocks
    and products demand all reported to JODI (oil_cover.py has the formula and its limits)."""
    covers = await oil_cover.monthly_cover(db)
    values = [
        CountryValue(
            entity_id=c.entity_id,
            name=c.name,
            value=c.days,
            year=c.month.year,
            from_value=c.crude_stocks_kt + c.products_stocks_kt,
            to_value=c.demand_kt_a_day,
            unit="kt",
            month=c.month,
        )
        for c in covers
    ]
    result = CountryMeasure(
        measure="days_of_cover",
        label="Days of oil cover",
        unit="days",
        years=None,
        year=None,
        year_min=None,
        year_max=None,
        scale="sequential",
        note=(
            "Crude and products stocks at the end of each country's latest reported month, "
            "divided by that month's products demand a day (JODI, tonnes). Stocks against total "
            "use, not the IEA's days of net imports; whether government emergency stocks are "
            "included differs by country. Exporters read long: their stocks include oil held "
            "for export."
        ),
        values=values,
    )
    refs = [s for m in oil_cover.METRICS for s in await _sources(db, m)]
    unique = list({r.id: r for r in refs}.values())
    return Envelope(data=result, meta=DataMeta.of(unique, None))
