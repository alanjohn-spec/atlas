# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""GEM fields on a real database (completion plan D11): a parent is linked only on an exact
GEM name, with its share; a reload replaces fields and links rather than adding to them."""

from __future__ import annotations

from atlas_core.db.engine import Database
from atlas_core.ontology.gem_fields import Field, load_fields
from atlas_core.ontology.reference import load
from atlas_core.ontology.seed_reference import seed_reference
from tests.integration.conftest import ScratchDatabase, owner_sql


def field(unit: str, parents: tuple[tuple[str, float | None], ...]) -> Field:
    return Field(
        unit_id=unit, name=f"Test field {unit}", country="Nowhere", status="operating",
        fuel="oil", lat=10.0, lon=10.0, operator="", parents=parents, basin="", onshore="",
        liquids_bpd=100000, gas_mcm_y=None, production_year=2024, wiki="",
    )  # fmt: skip


async def test_owners_link_on_an_exact_gem_name_only(test_database: ScratchDatabase) -> None:
    gem = {"test energy plc": ("E199999999990", "Test Energy PLC")}
    fields = [field("TU1", (("Test Energy PLC", 60.0), ("Someone Unlisted", 40.0)))]
    database = Database(test_database.worker_url)
    try:
        async with database.sessions() as db, db.begin():
            await seed_reference(db, load())
            first = await load_fields(db, fields, gem)
            again = await load_fields(db, fields, gem)
    finally:
        await database.dispose()
    assert first == {"fields": 1, "with_liquids": 1, "owner_links": 1, "parents_unmatched": 1}
    assert again == first
    rows = owner_sql(
        test_database,
        "SELECT c.name, l.share FROM entity_links l JOIN entities c ON c.id = l.subject_id "
        "JOIN entities f ON f.id = l.object_id WHERE f.natural_key = 'gem-field:TU1'",
    )
    assert rows == [("Test Energy PLC", 60.0)]
    owner_sql(
        test_database,
        "DELETE FROM entities WHERE natural_key IN ('gem-field:TU1', 'gem:E199999999990')",
    )
