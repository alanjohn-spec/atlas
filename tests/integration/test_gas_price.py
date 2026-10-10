# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The gas price step's queries on a real database (completion plan E12): with no Energy
Institute market or TTF data loaded there is no step and no check, rather than a guess."""

from __future__ import annotations

from atlas_core.causal.gas_price import _ttf_mean, _urea_mean, lng_market, ttf_checks, urea_checks
from atlas_core.causal.scenario import Range, Step
from atlas_core.db.engine import Database
from tests.integration.conftest import ScratchDatabase


async def test_without_market_or_ttf_data_there_is_nothing_to_show(
    test_database: ScratchDatabase,
) -> None:
    step = Step(
        stage="market",
        place="World",
        node="lng_gas_price",
        label="test",
        value=Range(p10=20.0, p50=30.0, p90=80.0, unit="%"),
        direction="up",
        edges=[],
        evidence=[],
        explanation="",
    )
    database = Database(test_database.worker_url)
    async with database.sessions() as db:
        assert await lng_market(db) is None
        assert await _ttf_mean(db, "2026-02-01", "2026-02-28") is None
        assert await ttf_checks(db, step) == []
        assert await _urea_mean(db, "2026-02-01", "2026-02-28") is None
        assert await urea_checks(db, step) == []
    await database.dispose()


async def test_a_country_without_world_bank_prices_has_no_pump_gate(
    test_database: ScratchDatabase,
) -> None:
    from uuid import uuid4

    from atlas_core.causal.pump import pump_gate

    database = Database(test_database.worker_url)
    async with database.sessions() as db:
        assert await pump_gate(db, uuid4(), 70.0, (10.0, 20.0)) is None
    await database.dispose()
