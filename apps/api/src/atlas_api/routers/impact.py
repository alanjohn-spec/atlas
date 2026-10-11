# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Impact (Part 6): the curated causal graph, the chains from a node, and a series' place in
them. Every edge shown carries its class, wording, evidence and the date its quotes were last
verified."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from atlas_api.deps import DB, requires
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.causal import replays, scenario_service, service
from atlas_core.causal.service import Chain, ImpactGraph, SeriesImpact

router = APIRouter(tags=["impact"])
DataRead = Annotated[Principal, Depends(requires(Permission.DATA_READ))]


@router.get("/impact/graph")
async def impact_graph(db: DB, _: DataRead) -> ImpactGraph:
    return await service.graph(db)


@router.get("/impact/nodes/{node_id}/chains")
async def node_chains(
    db: DB,
    _: DataRead,
    node_id: str,
    direction: Literal["downstream", "upstream"] = "downstream",
    depth: Annotated[int, Query(ge=1, le=service.MAX_DEPTH)] = service.MAX_DEPTH,
) -> list[Chain]:
    return await service.for_node(db, node_id, direction, depth)


@router.get("/impact/entities/{entity_id}")
async def entity_impact(db: DB, _: DataRead, entity_id: UUID) -> SeriesImpact:
    """The curated causal factors tied to a place on the map, what may drive them and what they
    may affect. Empty when the place has none (or is not visible to you)."""
    return await service.for_entity(db, entity_id)


@router.get("/series/{series_id}/impact")
async def series_impact(db: DB, _: DataRead, series_id: UUID) -> SeriesImpact:
    """What this series may affect, and what may be driving it, through curated edges only."""
    return await service.for_series(db, series_id)


@router.get("/impact/scenario")
async def impact_scenario(
    db: DB,
    _: DataRead,
    closed: Annotated[
        list[Literal["hormuz", "bab_el_mandeb", "malacca", "suez"]],
        Query(description="Chokepoints shut (a closure, a shock, or both)"),
    ] = [],  # noqa: B006 - FastAPI copies query defaults
    closure: Annotated[float, Query(gt=0, le=1, description="Share of normal flow stopped")] = 1.0,
    brent: Annotated[
        float | None, Query(gt=0, le=1000, description="Starting Brent, $/b; latest if unset")
    ] = None,
    observed_loss: Annotated[
        float | None, Query(ge=0, le=50, description="Replay: the loss that happened, million b/d")
    ] = None,
    months: Annotated[float, Query(gt=0, le=24, description="How long the closure lasts")] = 1.0,
    start: Annotated[
        date | None,
        Query(description="Start from this month's Brent and OPEC spare capacity (YYYY-MM-01)"),
    ] = None,
    place: Annotated[
        UUID | None,
        Query(description="Event -> one place: a country or state from `places` in the reply"),
    ] = None,
    release: Annotated[
        list[Literal["us_spr", "india_spr"]],
        Query(description="Strategic reserves released: the US SPR, India's ISPRL caverns"),
    ] = [],  # noqa: B006 - FastAPI copies query defaults
    outage: Annotated[
        UUID | None, Query(description="Production outage: a country from `producers`")
    ] = None,
    outage_share: Annotated[
        float, Query(gt=0, le=1, description="Share of that country's production lost")
    ] = 1.0,
    field: Annotated[
        UUID | None, Query(description="Field outage: an oil field from `fields` (GEM)")
    ] = None,
    lng_terminal: Annotated[
        UUID | None,
        Query(description="LNG terminal outage: an export terminal from `lng_terminals` (GEM)"),
    ] = None,
    pipeline: Annotated[
        UUID | None, Query(description="Pipeline outage: an oil pipeline from `pipelines`")
    ] = None,
    opec_cut: Annotated[
        float | None, Query(gt=0, le=10, description="OPEC+ cut announced, million b/d")
    ] = None,
    refinery: Annotated[
        UUID | None, Query(description="Refinery outage: a refinery from `refineries`")
    ] = None,
    hurricane: Annotated[
        str | None, Query(max_length=120, description="Hurricane: a region from `hurricanes`")
    ] = None,
    export_ban: Annotated[
        UUID | None, Query(description="Fuel export ban: a country from `exporters`")
    ] = None,
    group: Annotated[
        str | None,
        Query(max_length=120, description="With a country `place`: one of its consumer groups"),
    ] = None,
) -> scenario_service.ScenarioOut:
    """A chokepoint closure propagated through the curated, cited edges: oil lost, the world
    price, India's retail diesel (gated) and Kerala's exposures, each as a 10th-90th percentile
    range with the edges and evidence it used. Statistical links are never used. With `place`,
    also every way the closure reaches that place (physical, price, curated paths)."""
    return await scenario_service.scenario(
        db,
        closed=list(closed),
        closure_share=closure,
        base_brent_usd=brent,
        observed_loss_mbd=observed_loss,
        months=months,
        start_month=start,
        place=place,
        release=list(release),
        outage=outage,
        outage_share=outage_share,
        pipeline=pipeline,
        field=field,
        lng_terminal=lng_terminal,
        opec_cut_mbd=opec_cut,
        refinery=refinery,
        hurricane=hurricane,
        export_ban=export_ban,
        group=group,
    )


@router.get("/impact/replays")
async def impact_replays(db: DB, _: DataRead) -> list[replays.ReplayResult]:
    """The closure engine on past events (Abqaiq 2019, the 2026 Hormuz closure, the 2023-24 Red
    Sea diversion), each scored against EIA's Brent spot price, misses explained."""
    return await replays.replays(db)
