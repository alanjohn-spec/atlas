# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Refiners and producers on a real database (phase D): a refinery outage reaches its owner
through the EIA ownership link, sized by its own margin; an owner with no filed margin is listed
but not sized; producers gain from the crude move; the outage's owned share is measured."""

from __future__ import annotations

from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from shapely.geometry import Point

from atlas_core.causal.energy_view import (
    StoppedRefinery,
    crude_gain,
    energy_view,
    held_loss,
    margin_loss,
)
from atlas_core.db.engine import Database
from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from tests.integration.conftest import ScratchDatabase, owner_sql

REFINING = {
    "evidence": "sec-10k-2025-mpc",
    "margin_name": "Test margin per barrel",
    "year": 2025,
    "throughput_bpd": 150_000,
    "margin_usd_bbl": [10.0, 20.0],
    "margin_years": [2024, 2025],
}
MARKETING = {
    "evidence": "bpcl-ar-2025-26",
    "fy": "2025-26",
    "petrol_diesel_mt": 12_000_000,
    "split": True,
}
PRODUCTION = {
    "evidence": "sec-10k-2025-eog",
    "basis": "crude oil",
    "year": 2025,
    "crude_bpd": 100_000,
}


@pytest.fixture(scope="module")
async def energy(test_database: ScratchDatabase) -> AsyncIterator[dict[str, UUID]]:
    database = Database(test_database.worker_url)
    ids: dict[str, UUID] = {}
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
        for key, cap in [("r1", 200_000), ("r2", 100_000)]:
            ids[key] = await upsert_entity(
                db,
                EntityWrite(
                    source_id="eia",
                    natural_key=f"eia-test-{key}",
                    type_id="refinery",
                    name=f"Test refinery {key}",
                    geometry=Point(-95.0, 29.7),
                    metadata={"capacity_bpd": cap, "capacity_source": "test"},
                ),
            )
        for key, name, meta in [
            ("refiner", "Test Refiner Co", {"role": "refiner", "refining": REFINING}),
            ("integrated", "Test Integrated Co", {"role": "integrated"}),
            ("producer", "Test Producer Co", {"role": "producer", "production": PRODUCTION}),
            ("omc", "Test Marketing Co", {"role": "oil_marketing", "marketing": MARKETING}),
        ]:
            ids[key] = await upsert_entity(
                db,
                EntityWrite(
                    source_id="atlas_reference",
                    natural_key=f"company:test_{key}",
                    type_id="company",
                    name=name,
                    metadata=meta,
                ),
            )
    await database.dispose()
    # The refiner owns half of r1; the integrated company owns r2 but files no margin (so it
    # carries no refining figures and is not an energy company: it must not be listed).
    for owner, refinery, share in [("refiner", "r1", 50.0), ("integrated", "r2", 100.0)]:
        owner_sql(
            test_database,
            "INSERT INTO entity_links (subject_id, object_id, relation, share, path, source_id) "
            "VALUES (%(a)s, %(b)s, 'owns', %(s)s, 'test', 'eia') ON CONFLICT DO NOTHING",
            {"a": ids[owner], "b": ids[refinery], "s": share},
        )
    yield ids
    # The scratch database is shared: other modules count refineries and companies.
    owner_sql(
        test_database,
        "DELETE FROM entities WHERE id = ANY(%(ids)s)",
        {"ids": list(ids.values())},
    )


async def test_an_outage_reaches_its_owner_and_producers_gain(
    test_database: ScratchDatabase, energy: dict[str, UUID]
) -> None:
    database = Database(test_database.worker_url)
    stopped = [
        StoppedRefinery(id=energy["r1"], name="Test refinery r1", bpd=200_000, utilisation=0.9),
        StoppedRefinery(id=energy["r2"], name="Test refinery r2", bpd=100_000, utilisation=0.9),
    ]
    async with database.sessions() as db:
        view = await energy_view(db, stopped, 80.0, (-5.0, 10.0), (0.3, 1.2))
    await database.dispose()
    assert view is not None
    by = {h.name: h for h in view.hits}
    refiner = by["Test Refiner Co"]
    assert refiner.side == "loses"
    assert refiner.usd_m_month == margin_loss(90_000, (10.0, 20.0))  # half of 200k at 90%
    assert refiner.refineries == ["Test refinery r1"]
    assert "Test Integrated Co" not in by  # no filed figures: not an energy company
    producer = by["Test Producer Co"]
    assert producer.side == "gains"
    assert producer.usd_m_month == crude_gain(100_000, 80.0, (-5.0, 10.0))
    assert producer.usd_m_month[0] < 0 < producer.usd_m_month[1]  # a fall is a negative gain
    omc = by["Test Marketing Co"]
    assert omc.usd_m_month == held_loss(12e6, 80.0, (-5.0, 10.0), (0.3, 1.2))
    assert omc.revenue_usd_m is None  # no revenue figure: no burden, not a guess
    # Owners listed run 90k of the 270k b/d stopped.
    assert view.outage_owned_share == pytest.approx(1 / 3, abs=0.001)


async def test_no_shock_and_no_price_move_is_no_view(
    test_database: ScratchDatabase, energy: dict[str, UUID]
) -> None:
    database = Database(test_database.worker_url)
    async with database.sessions() as db:
        assert await energy_view(db, [], 80.0, None) is None
    await database.dispose()


async def test_a_company_takes_its_gem_owners_pipeline_holdings(
    test_database: ScratchDatabase,
) -> None:
    from shapely.geometry import LineString

    from atlas_core.ontology.energy_companies import (
        EnergyCompaniesFile,
        EnergyCompany,
        Production,
        ProductionYear,
        _copy_gem_holdings,
    )

    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        await seed_reference(db, load())
        pipe = await upsert_entity(
            db,
            EntityWrite(
                source_id="global_energy_monitor",
                natural_key="gem:TEST-ENERGY-PIPE",
                type_id="pipeline",
                name="Test energy pipeline",
                geometry=LineString([(10, 10), (11, 10)]),
            ),
        )
        gem = await upsert_entity(
            db,
            EntityWrite(
                source_id="global_energy_monitor",
                natural_key="gem:TEST-ENERGY-OWNER",
                type_id="company",
                name="Test GEM Owner",
                external_ids=[("gem_entity", "E199999999999")],
            ),
        )
        ours = await upsert_entity(
            db,
            EntityWrite(
                source_id="atlas_reference",
                natural_key="company:test_energy_gem",
                type_id="company",
                name="Test Energy Co",
            ),
        )
    await database.dispose()
    owner_sql(
        test_database,
        "INSERT INTO entity_links (subject_id, object_id, relation, share, path, source_id) "
        "VALUES (%(a)s, %(b)s, 'owns', 40, 'Test GEM Owner -> pipe [40%%]', "
        "'global_energy_monitor')",
        {"a": gem, "b": pipe},
    )
    data = EnergyCompaniesFile(
        companies=[
            EnergyCompany(
                key="test_energy_gem",
                name="Test Energy Co",
                country="US",
                role="producer",
                gem_entities=["E199999999999"],
                production=Production(
                    evidence="x", basis="x", years=[ProductionYear(year=2025, crude_kbd=[1])]
                ),
            )
        ]
    )
    database = Database(test_database.worker_url)
    async with database.sessions() as db, db.begin():
        assert await _copy_gem_holdings(db, data, {"test_energy_gem": ours}) == 1
        # Run twice: the copy replaces, it does not add up.
        assert await _copy_gem_holdings(db, data, {"test_energy_gem": ours}) == 1
    await database.dispose()
    rows = owner_sql(
        test_database,
        "SELECT share, path FROM entity_links WHERE subject_id = %(a)s",
        {"a": ours},
    )
    assert len(rows) == 1
    assert rows[0][0] == 40
    assert rows[0][1] == "GEM ownership (as Test GEM Owner): Test GEM Owner -> pipe [40%]"
    owner_sql(
        test_database,
        "DELETE FROM entities WHERE id = ANY(%(ids)s)",
        {"ids": [pipe, gem, ours]},
    )


async def test_a_company_place_lists_its_refineries_and_fields(
    test_database: ScratchDatabase, energy: dict[str, UUID]
) -> None:
    from atlas_core.causal.company_place import company_place
    from atlas_core.causal.energy_view import energy_view

    owner_sql(
        test_database,
        "INSERT INTO entities (type_id, name, geom, label_point, metadata, source_id, natural_key) "
        "VALUES ('oil_gas_field', 'Test field F', ST_SetSRID(ST_MakePoint(10, 10), 4326), "
        "ST_SetSRID(ST_MakePoint(10, 10), 4326), "
        '\'{"status": "operating", "liquids_bpd": 200000, "production_year": 2024}\', '
        "'global_energy_monitor', 'gem-field:TEST-F') ON CONFLICT DO NOTHING",
    )
    field = owner_sql(
        test_database, "SELECT id FROM entities WHERE natural_key = 'gem-field:TEST-F'"
    )
    owner_sql(
        test_database,
        "INSERT INTO entity_links (subject_id, object_id, relation, share, path, source_id) "
        "VALUES (%(a)s, %(b)s, 'owns', 25, 'test', 'global_energy_monitor')",
        {"a": energy["refiner"], "b": field[0][0]},
    )
    stopped = [
        StoppedRefinery(id=energy["r1"], name="Test refinery r1", bpd=200_000, utilisation=0.9)
    ]
    database = Database(test_database.worker_url)
    try:
        async with database.sessions() as db:
            view = await energy_view(db, stopped, 80.0, None)
            place = await company_place(db, energy["refiner"], None, {}, [], view)
    finally:
        await database.dispose()
        owner_sql(test_database, "DELETE FROM entities WHERE natural_key = 'gem-field:TEST-F'")
    assert [r.name for r in place.refineries] == ["Test refinery r1"]
    assert place.refineries[0].stopped  # the scenario stops it
    assert place.refineries[0].owner_share == 0.5
    assert [(f.name, f.liquids_mbd, f.owner_share) for f in place.fields] == [
        ("Test field F", 0.2, 0.25)
    ]
    assert place.energy is not None
    assert place.energy.usd_m_month == margin_loss(90_000, (10.0, 20.0))
