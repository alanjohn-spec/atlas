# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Run the chokepoint-closure engine on the published rule set and the latest Brent price.

Parameters come only from published edges (with evidence, in force today), so the engine can
never use a magnitude the product could not show the citation for."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.scenario import Edges, Param, ScenarioResult, Transit, run
from atlas_core.errors import InvalidInputError, NotFoundError


class EvidenceRef(BaseModel):
    model_config = ConfigDict(frozen=True)
    id: str
    title: str
    publisher: str
    url: str
    last_check_ok: bool | None


class ScenarioOut(BaseModel):
    model_config = ConfigDict(frozen=True)
    result: ScenarioResult
    base_brent_date: date | None  # None: the caller gave the starting price
    evidence: list[EvidenceRef]


async def _edges(db: AsyncSession) -> Edges:
    rows = (
        await db.execute(
            text(
                "SELECT e.id, e.params, array_agg(x.evidence_id ORDER BY x.evidence_id) AS ev "
                "FROM causal_edges_published e JOIN causal_edge_evidence x ON x.edge_id = e.id "
                "GROUP BY e.id, e.params"
            )
        )
    ).all()
    params: dict[str, dict[str, Param]] = {}
    for r in rows:
        raw: dict[str, Any] = r.params or {}
        params[r.id] = {k: Param.model_validate(v) for k, v in raw.items()}
    return Edges(params=params, evidence={r.id: list(r.ev) for r in rows})


# Chokepoint key (data/routes/chokepoints.yaml) -> causal node id.
NODES = {"chokepoint5": "malacca", "chokepoint1": "suez", "chokepoint4": "bab_el_mandeb"}
BBL_PER_T = 7.33  # crude oil, approximate (units.yaml)


def _mbd(kt_a_year: float) -> float:
    return kt_a_year * 1000 * BBL_PER_T / 365 / 1e6


async def _transit(db: AsyncSession) -> dict[str, Transit]:
    """Closure effects for the transit chokepoints, from route_closures (visible only)."""
    rows = (
        await db.execute(
            text(
                "SELECT r.* FROM route_closures r JOIN sources_visible s ON s.id = r.source_id "
                "WHERE r.passage = ANY(:p)"
            ),
            {"p": list(NODES)},
        )
    ).all()
    return {
        NODES[r.passage]: Transit(
            flow_mbd=_mbd(r.crude_kt),
            rerouted_mbd=_mbd(r.rerouted_kt),
            blocked_mbd=_mbd(r.blocked_kt),
            added_days=float(r.added_days),
            importers=int(r.importers),
        )
        for r in rows
    }


async def _latest_brent(db: AsyncSession) -> tuple[float, date | None]:
    """The latest real Brent spot price (never DEMO: a scenario must start from real data)."""
    row = (
        await db.execute(
            text(
                """
                SELECT o.value, o.period_start FROM series x
                  JOIN datasets_visible d ON d.id = x.dataset_id
                  JOIN data_sources s ON s.id = d.source_id AND NOT s.is_demo
                  JOIN entities c ON c.id = x.entity_id
                  JOIN entity_external_ids k ON k.entity_id = c.id
                       AND k.scheme = 'atlas_commodity' AND k.value = 'brent'
                  JOIN observations_current o ON o.series_id = x.id
                 WHERE x.metric_id = 'crude_spot_price' AND o.value IS NOT NULL
                 ORDER BY o.period_start DESC LIMIT 1
                """
            )
        )
    ).first()
    if row is None:
        raise NotFoundError("No Brent price is loaded, so there is nothing to start from.")
    return float(row.value), row.period_start


async def scenario(
    db: AsyncSession,
    *,
    closed: list[str],
    closure_share: float,
    base_brent_usd: float | None,
    observed_loss_mbd: float | None,
    months: float = 1.0,
) -> ScenarioOut:
    edges = await _edges(db)
    brent, as_of = (base_brent_usd, None) if base_brent_usd else await _latest_brent(db)
    try:
        result = run(
            edges,
            closed=closed,
            closure_share=closure_share,
            base_brent_usd=brent,
            observed_loss_mbd=observed_loss_mbd,
            months=months,
            transit=await _transit(db),
        )
    except ValueError as exc:
        raise InvalidInputError(str(exc)) from exc
    cited = sorted({e for s in result.steps for e in s.evidence})
    rows = (
        await db.execute(
            text(
                "SELECT id, title, publisher, url, last_check_ok FROM causal_evidence "
                "WHERE id = ANY(:ids) ORDER BY id"
            ),
            {"ids": cited},
        )
    ).all()
    return ScenarioOut(
        result=result,
        base_brent_date=as_of,
        evidence=[
            EvidenceRef(
                id=r.id,
                title=r.title,
                publisher=r.publisher,
                url=r.url,
                last_check_ok=r.last_check_ok,
            )
            for r in rows
        ],
    )
