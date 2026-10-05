# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The chokepoint-closure engine on the curated rule set (offline), and its replay of the 2026
Hormuz closure against what happened: EIA's estimated shut-ins and the Brent spot price."""

from __future__ import annotations

import pytest

from atlas_core.causal.rules import load_rules
from atlas_core.causal.scenario import Edges, Param, run

BRENT_FEB_2026 = 70.9  # EIA Brent spot, February 2026 average (the month before the closure)


def edges() -> Edges:
    rules = load_rules()
    return Edges(
        params={
            e.id: {k: Param(**v.model_dump()) for k, v in e.params.items()} for e in rules.edges
        },
        evidence={e.id: list(e.evidence) for e in rules.edges},
    )


def test_every_stage_cites_its_edges_and_evidence() -> None:
    result = run(edges(), closed=["hormuz"], base_brent_usd=BRENT_FEB_2026)
    stages = [s.stage for s in result.steps]
    assert stages[:3] == ["physical", "market", "exposure"]
    assert all(s.edges and s.evidence for s in result.steps)
    lost = result.steps[0].value
    assert lost is not None
    # 20 million b/d less up to 2.6 of bypass: between 17.4 and 20.
    assert 17.4 <= lost.p10 <= lost.p50 <= lost.p90 <= 20


def test_a_full_closure_is_a_range_not_a_number() -> None:
    price = run(edges(), closed=["hormuz"], base_brent_usd=BRENT_FEB_2026).steps[1].value
    assert price is not None
    assert price.p10 < price.p50 < price.p90
    assert price.unit == "%"


def test_closing_the_bypass_exit_too_loses_more_oil() -> None:
    hormuz = run(edges(), closed=["hormuz"], base_brent_usd=80).steps[0].value
    both = run(edges(), closed=["hormuz", "bab_el_mandeb"], base_brent_usd=80).steps[0].value
    assert hormuz is not None
    assert both is not None
    assert both.p50 > hormuz.p50


def test_remittances_fall_only_when_gulf_exports_are_blocked() -> None:
    nodes = {s.node: s for s in run(edges(), closed=["hormuz"], base_brent_usd=80).steps}
    assert nodes["kerala_remittances"].direction == "down"
    assert nodes["kerala_remittances"].value is None  # direction only: no magnitude is cited
    red_sea = {s.node for s in run(edges(), closed=["bab_el_mandeb"], base_brent_usd=80).steps}
    assert "kerala_remittances" not in red_sea


@pytest.mark.parametrize(
    ("period", "shut_in_mbd", "brent_usd"),
    [
        ("Mar-Jun 2026", 9.435, (103.1 + 117.3 + 107.1 + 85.4) / 4),
        ("Jul 2026", 4.98, 83.8),
        ("Aug 2026", 6.72, 91.1),
    ],
)
def test_replay_of_the_2026_closure_contains_the_observed_price(
    period: str, shut_in_mbd: float, brent_usd: float
) -> None:
    """EIA STEO September 2026 shut-ins as the observed loss; Brent from the EIA spot series."""
    price = (
        run(
            edges(), closed=["hormuz"], base_brent_usd=BRENT_FEB_2026, observed_loss_mbd=shut_in_mbd
        )
        .steps[1]
        .value
    )
    assert price is not None
    actual = (brent_usd / BRENT_FEB_2026 - 1) * 100
    assert price.p10 <= actual <= price.p90, period


def test_replay_misses_september_when_inventories_ran_down() -> None:
    """A known limit, kept visible: after six months of losses EIA reports a large inventory
    drawdown, and Brent rose far more (+61%) than the loss alone explains. The engine has no
    cumulative-inventory term yet, so it under-predicts late in a long closure."""
    price = (
        run(edges(), closed=["hormuz"], base_brent_usd=BRENT_FEB_2026, observed_loss_mbd=6.23)
        .steps[1]
        .value
    )
    assert price is not None
    assert price.p90 < (114.1 / BRENT_FEB_2026 - 1) * 100
