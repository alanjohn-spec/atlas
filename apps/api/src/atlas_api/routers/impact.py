# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Impact (Part 6): the curated causal graph, the chains from a node, and a series' place in
them. Every edge shown carries its class, wording, evidence and the date its quotes were last
verified."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from atlas_api.deps import DB, requires
from atlas_core.accounts.policy import Permission, Principal
from atlas_core.causal import service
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


@router.get("/series/{series_id}/impact")
async def series_impact(db: DB, _: DataRead, series_id: UUID) -> SeriesImpact:
    """What this series may affect, and what may be driving it, through curated edges only."""
    return await service.for_series(db, series_id)
