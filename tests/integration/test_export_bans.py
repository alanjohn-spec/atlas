# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Export bans on a real database (plan E14): loaded as events on their country, named by the
export-ban shock, and a reload replaces rather than duplicates."""

from __future__ import annotations

from datetime import date

from atlas_core.causal.rules import load_rules
from atlas_core.db.engine import Database
from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.export_bans import Ban, BansFile, load_bans, past_bans
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from tests.integration.conftest import ScratchDatabase, owner_sql


async def test_bans_load_as_country_events_and_are_named(test_database: ScratchDatabase) -> None:
    rules = load_rules()
    bans = BansFile(
        bans=[
            Ban(key="zz-2023-09", country="ZZ", products="diesel", starts_on=date(2023, 9, 21),
                ends_on=date(2023, 11, 21), ends_note="test", title="Testland bans diesel",
                summary="A test.", evidence=["enerdata-ru-ban-2023"]),
            Ban(key="zz-2026-03", country="ZZ", products="gasoline", starts_on=date(2026, 3, 5),
                title="Testland bans gasoline", summary="A test.",
                evidence=["afp-cn-halt-2026"]),
        ]
    )  # fmt: skip
    database = Database(test_database.worker_url)
    try:
        async with database.sessions() as db, db.begin():
            await seed_reference(db, load())
            country = await upsert_entity(
                db,
                EntityWrite(
                    source_id="atlas_reference", natural_key="test:zz", type_id="country",
                    name="Testland", external_ids=[("iso3166_1_alpha2", "ZZ")],
                ),
            )  # fmt: skip
            assert await load_bans(db, bans, rules) == {"export_bans": 2}
            assert await load_bans(db, bans, rules) == {"export_bans": 2}  # replaced, not added
            named = await past_bans(db, country)
    finally:
        await database.dispose()
    assert named == ["Sep 2023-Nov 2023 (diesel)", "from Mar 2026 (gasoline)"]
    rows = owner_sql(test_database, "SELECT count(*) FROM events WHERE event_type = 'export_ban'")
    assert rows[0][0] == 2
    owner_sql(test_database, "DELETE FROM events WHERE event_type = 'export_ban'")
    owner_sql(test_database, "DELETE FROM entities WHERE natural_key = 'test:zz'")
