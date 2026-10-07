# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The chokepoint-closure engine on the curated rule set (offline), and its replay of the 2026
Hormuz closure against what happened: EIA's estimated shut-ins and the Brent spot price."""

from __future__ import annotations

import pytest

from atlas_core.causal.rules import load_rules
from atlas_core.causal.scenario import Edges, Param, ProductShock, Reserves, Shock, Stocks, run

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
    order = ["physical", "market", "exposure", "consumer"]
    for place in {s.place for s in result.steps}:
        ranks = [order.index(s.stage) for s in result.steps if s.place == place]
        assert ranks == sorted(ranks), place  # each place reads cause before effect
    assert all(s.edges and s.evidence for s in result.steps)
    lost = result.step("world_oil_supply").value
    assert lost is not None
    # 20 million b/d less up to 2.6 of bypass: between 17.4 and 20.
    assert 17.4 <= lost.p10 <= lost.p50 <= lost.p90 <= 20


def test_a_full_closure_is_a_range_not_a_number() -> None:
    price = (
        run(edges(), closed=["hormuz"], base_brent_usd=BRENT_FEB_2026)
        .step("crude_benchmarks")
        .value
    )
    assert price is not None
    assert price.p10 < price.p50 < price.p90
    assert price.unit == "%"


def test_closing_the_bypass_exit_too_loses_more_oil() -> None:
    hormuz = run(edges(), closed=["hormuz"], base_brent_usd=80).step("world_oil_supply").value
    both = (
        run(edges(), closed=["hormuz", "bab_el_mandeb"], base_brent_usd=80)
        .step("world_oil_supply")
        .value
    )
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
        .step("crude_benchmarks")
        .value
    )
    assert price is not None
    actual = (brent_usd / BRENT_FEB_2026 - 1) * 100
    assert price.p10 <= actual <= price.p90, period


def test_drawn_stocks_add_to_the_price_and_grow_with_the_closure() -> None:
    stocks = Stocks(beta=(0.14, 0.19), oecd_share=(0.29, 0.36), fit_note="test fit")

    def price(months: float, with_stocks: bool) -> float:
        res = run(
            edges(),
            closed=["hormuz"],
            base_brent_usd=BRENT_FEB_2026,
            observed_loss_mbd=6.5,
            months=months,
            stocks=stocks if with_stocks else None,
        )
        value = res.step("crude_benchmarks").value
        assert value is not None
        return value.p50

    assert price(1, with_stocks=True) > price(1, with_stocks=False)
    extra = [price(m, True) - price(m, False) for m in (1, 4, 7)]
    assert extra == sorted(extra)  # a longer closure draws more and adds more


def test_without_stock_data_the_range_says_it_is_low() -> None:
    res = run(edges(), closed=["hormuz"], base_brent_usd=BRENT_FEB_2026, observed_loss_mbd=6.5)
    assert any("expect more than this range" in a for a in res.assumptions)


def test_an_observed_draw_replaces_the_estimate() -> None:
    observed = Stocks(
        beta=(0.15, 0.15), oecd_share=(0.3, 0.3), fit_note="t", observed_oecd_draw_mb=100.0
    )
    res = run(
        edges(),
        closed=["hormuz"],
        base_brent_usd=BRENT_FEB_2026,
        observed_loss_mbd=6.5,
        stocks=observed,
    )
    added = next(s for s in res.steps if s.label.startswith("What lower stocks add"))
    assert added.value is not None
    assert added.value.p50 == pytest.approx(16.2, abs=0.1)  # exp(0.15) - 1
    assert "observed" in added.explanation


def test_replay_misses_september_when_inventories_ran_down() -> None:
    """A known limit, kept visible: after six months of losses EIA reports a large inventory
    drawdown, and Brent rose far more (+61%) than the loss alone explains. The engine has no
    cumulative-inventory term yet, so it under-predicts late in a long closure."""
    price = (
        run(edges(), closed=["hormuz"], base_brent_usd=BRENT_FEB_2026, observed_loss_mbd=6.23)
        .step("crude_benchmarks")
        .value
    )
    assert price is not None
    assert price.p90 < (114.1 / BRENT_FEB_2026 - 1) * 100


def test_the_us_side_reaches_tennessee_trucking_and_memphis() -> None:
    steps = {s.node: s for s in run(edges(), closed=["hormuz"], base_brent_usd=80).steps}
    assert steps["us_diesel_price"].place == "US and Tennessee"
    diesel = steps["us_diesel_price"].value
    assert diesel is not None
    assert diesel.unit == "US cents per gallon"
    trucking = steps["tennessee_trucking"].value
    assert trucking is not None
    assert 1.9 <= trucking.p10 <= trucking.p90 <= 2.3  # fuel ~21% of cost: ~2% per 10% diesel
    assert steps["memphis_air_cargo"].value is None  # direction only
    assert "fedex-10k-2026" in steps["memphis_air_cargo"].evidence


@pytest.mark.parametrize(
    ("hub", "feb", "apr"),
    [("US Gulf Coast ULSD", 2.302, 3.915), ("NY Harbor ULSD", 2.501, 3.988)],
)
def test_us_pass_through_contains_the_2026_diesel_move(hub: str, feb: float, apr: float) -> None:
    """EIA spot averages, Feb -> Apr 2026: Brent $70.89 -> $117.29 a barrel (+110.5 cents a gallon).
    Diesel rose more than crude as refining margins widened; the cited range must contain it."""
    p = edges().get("crude-to-us-diesel", "pass_through")
    crude_cents_gal = (117.288 - 70.887) * 100 / 42
    ratio = (apr - feb) * 100 / crude_cents_gal
    assert p.low <= ratio <= p.high, hub


def test_a_transit_closure_holds_oil_at_sea_instead_of_trapping_it() -> None:
    from atlas_core.causal.scenario import Transit

    malacca = Transit(flow_mbd=12, rerouted_mbd=12, blocked_mbd=0, added_days=2, importers=28)
    one = run(
        edges(), closed=["malacca"], base_brent_usd=80, transit={"malacca": malacca}, months=1
    )
    held = one.step("oil_in_transit").value
    assert held is not None
    assert held.p50 == pytest.approx(24)  # 12 million b/d for 2 more days, once
    lost = one.step("world_oil_supply").value
    assert lost is not None
    assert lost.p50 == pytest.approx(24 / 30.4, abs=0.05)  # spread over the month
    assert "kerala_remittances" not in {s.node for s in one.steps}  # Gulf exports still sail
    six = run(
        edges(), closed=["malacca"], base_brent_usd=80, transit={"malacca": malacca}, months=6
    )
    longer = six.step("world_oil_supply").value
    assert longer is not None
    assert longer.p50 < lost.p50  # the one-off is diluted over a longer closure


def test_a_transit_closure_without_route_data_is_refused() -> None:
    with pytest.raises(ValueError, match="no routed flow data"):
        run(edges(), closed=["suez"], base_brent_usd=80)


def test_a_companys_extra_fuel_bill_pairs_low_with_low() -> None:
    from atlas_core.causal.companies_view import extra_bill

    # $12bn a year of jet fuel, Brent +50% to +100%, crude 75-85% of the jet price.
    assert extra_bill(12_000, (50.0, 100.0), (0.75, 0.85)) == [375.0, 850.0]


def test_released_reserves_cut_the_loss_and_the_price() -> None:
    plain = run(edges(), closed=["hormuz"], base_brent_usd=BRENT_FEB_2026, months=3)
    both = run(
        edges(),
        closed=["hormuz"],
        base_brent_usd=BRENT_FEB_2026,
        months=3,
        reserves=Reserves(us_spr_mb=284, india=True),
    )
    us, india = both.step("us_spr").value, both.step("india_spr").value
    assert us is not None
    assert india is not None
    # SPR 0.8-1.3 for the 78 of 91 days after its 13-day lead: about 0.69-1.11 million b/d.
    assert 0.68 < us.p10 < us.p90 < 1.12
    # ISPRL's 5.03-5.33 Mt (37-39 million barrels) over 91 days: about 0.41-0.43.
    assert 0.40 < india.p10 < india.p90 < 0.44
    assert both.step("us_spr").edges == ["us-spr-to-world-supply"]
    assert both.step("india_spr").edges == ["india-spr-to-world-supply"]
    up, down = plain.step("crude_benchmarks").value, both.step("crude_benchmarks").value
    assert up is not None
    assert down is not None
    assert down.p50 < up.p50
    assert not {"us_spr", "india_spr"} & {s.node for s in plain.steps}  # off unless chosen


def test_the_spr_cannot_release_more_than_it_holds_or_before_its_lead_time() -> None:
    one_week = (
        run(
            edges(),
            closed=["hormuz"],
            base_brent_usd=BRENT_FEB_2026,
            months=0.25,  # about 7.6 days: shorter than the 13-day lead
            reserves=Reserves(us_spr_mb=284),
        )
        .step("us_spr")
        .value
    )
    assert one_week is not None
    assert one_week.p90 == 0
    nearly_empty = (
        run(
            edges(),
            closed=["hormuz"],
            base_brent_usd=BRENT_FEB_2026,
            months=12,
            reserves=Reserves(us_spr_mb=30),
        )
        .step("us_spr")
        .value
    )
    assert nearly_empty is not None
    assert nearly_empty.p90 == pytest.approx(30 / (12 * 30.4), abs=0.01)  # the stock, spread


def test_spare_capacity_replaces_an_outage_but_never_a_deliberate_cut() -> None:
    outage = Shock(kind="outage", label="Libya", low_mbd=1.4, high_mbd=1.4, sized="test")
    cut = Shock(kind="opec_cut", label="OPEC+", low_mbd=1.4, high_mbd=1.4, sized="test")
    by_outage = run(edges(), closed=[], base_brent_usd=70, shocks=[outage], spare_mbd=2.2)
    by_cut = run(edges(), closed=[], base_brent_usd=70, shocks=[cut], spare_mbd=2.2)
    outage_price = by_outage.step("crude_benchmarks").value
    cut_price = by_cut.step("crude_benchmarks").value
    assert outage_price is not None
    assert cut_price is not None
    assert outage_price.p90 == 0  # 2.2 of spare covers 1.4 lost
    assert cut_price.p10 > 0  # held back on purpose: spare does not refill it
    assert by_cut.step("opec_plus_cut").edges == ["opec-cut-to-world-supply"]
    # Without Hormuz the Gulf edges are not cited for the loss.
    assert by_cut.step("world_oil_supply").edges == ["opec-cut-to-world-supply"]


def test_a_scenario_needs_a_closure_a_shock_or_an_observed_loss() -> None:
    with pytest.raises(ValueError, match="needs a closure"):
        run(edges(), closed=[], base_brent_usd=70)


def test_stopped_refineries_ease_crude_and_tighten_products_unsized() -> None:
    storm = ProductShock(
        kind="refinery",
        label="Hurricane",
        products_mbd=(2.1, 2.1),
        crude_runs_mbd=(2.1, 2.1),
        sized="test",
        stock_days=246,
    )
    result = run(edges(), closed=[], base_brent_usd=70, products=[storm], spare_mbd=2.2)
    price = result.step("crude_benchmarks").value
    assert price is not None
    assert price.p90 < 0  # crude not run stays on the market
    assert result.step("world_oil_supply").label.startswith("Crude left over")
    assert result.step("refining_margins").value is None  # direction only: no cited size
    assert result.step("refining_margins").direction == "up"
    spare = result.step("opec_spare_capacity").value
    assert spare is not None
    assert spare.p90 == 0  # a surplus needs no spare


def test_an_export_ban_moves_products_not_crude() -> None:
    ban = ProductShock(
        kind="export_ban", label="Ban", products_mbd=(1.1, 1.1), crude_runs_mbd=(0, 0), sized="t"
    )
    result = run(edges(), closed=[], base_brent_usd=70, products=[ban])
    price = result.step("crude_benchmarks").value
    assert price is not None
    assert price.p10 == price.p90 == 0
    assert result.step("product_export_ban").edges == ["export-ban-to-margins"]
