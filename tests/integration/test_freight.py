# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Freight pressure on a real database (completion plan E13): the step reads route_closures'
normal voyage days (migration 0022), and personal-use routing stays operator-only."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import text

from atlas_core.causal.freight import freight_step
from atlas_core.causal.scenario import Edges
from atlas_core.db.engine import Database
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from tests.integration.conftest import ScratchDatabase, owner_sql

EDGES = Edges(params={}, evidence={"transit-to-tanker-demand": ["eia-red-sea-2024"]})


async def test_a_suez_detour_adds_tanker_days_for_the_operator_only(
    test_database: ScratchDatabase,
) -> None:
    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
    await database.dispose()
    for passage, kt, rerouted, blocked, added, base in [
        ("chokepoint1", 100.0, 100.0, 0.0, 10.0, 25.0),
        ("fleet", 1000.0, 0.0, 0.0, 0.0, 20.0),
    ]:
        owner_sql(
            test_database,
            "INSERT INTO route_closures (commodity, passage, crude_kt, rerouted_kt, blocked_kt, "
            "added_days, base_days, importers, period_from, period_to, source_id) VALUES "
            "('crude', %(p)s, %(kt)s, %(r)s, %(b)s, %(a)s, %(d)s, 1, %(f)s, %(t)s, 'un_comtrade') "
            "ON CONFLICT (commodity, passage) DO UPDATE SET base_days = EXCLUDED.base_days",
            {"p": passage, "kt": kt, "r": rerouted, "b": blocked, "a": added, "d": base,
             "f": date(2025, 1, 1), "t": date(2025, 12, 1)},
        )  # fmt: skip
    database = Database(test_database.worker_url)
    try:
        async with database.sessions() as db, db.begin():
            assert await freight_step(db, EDGES, ["suez"], 1.0) is None  # personal use: hidden
            await db.execute(text("SELECT set_config('atlas.personal_data', 'on', true)"))
            step = await freight_step(db, EDGES, ["suez"], 1.0)
    finally:
        await database.dispose()
        owner_sql(test_database, "DELETE FROM route_closures WHERE source_id = 'un_comtrade'")
    assert step is not None
    assert step.value is not None
    assert step.value.p50 == pytest.approx(5.0)  # 100 kt x 10 days / (1,000 kt x 20 days)
    assert step.direction == "up"
