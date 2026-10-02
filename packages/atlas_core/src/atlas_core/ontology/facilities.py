# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Load the real facilities in data/facilities/facilities.yaml under the `wikidata` source.

Unlike the DEMO set these are shown without a DEMO badge, so each carries where its location
came from (the Wikidata item) and how precise it is: `site` (the facility's own coordinates)
or `town` (the town it sits in, shown as approximate).
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field
from shapely.geometry import Point
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.demo import NEAREST_STATE_KM, _state_for
from atlas_core.ontology.entities_write import EntityWrite, entity_id_by_external, upsert_entity

FACILITY_SOURCE = "wikidata"


class Facility(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str
    type: str
    name: str
    country: str
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)
    precision: Literal["site", "town"]
    wikidata: str = Field(pattern=r"^Q\d+$")
    operator: str | None = None
    role: str | None = None
    ppac: str | None = None  # the facility's row key in PPAC's crude-processing table
    aliases: list[str] = Field(default_factory=list)


class FacilitiesFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    points: list[Facility]


def read_facilities(path: Path) -> FacilitiesFile:
    parsed = FacilitiesFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    keys = [p.key for p in parsed.points]
    if len(keys) != len(set(keys)):
        raise ValueError("facility keys must be unique")
    return parsed


async def load_facilities(db: AsyncSession, facilities: FacilitiesFile) -> dict[str, int]:
    countries: dict[str, UUID] = {}
    for code in {p.country for p in facilities.points}:
        country = await entity_id_by_external(db, "iso3166_1_alpha2", code)
        if country is None:
            raise RuntimeError(f"Country {code} is not loaded; run 'atlas seed geography' first.")
        countries[code] = country
    unplaced: list[str] = []
    for p in facilities.points:
        state = await _state_for(db, countries[p.country], p.lon, p.lat)
        if state is None:
            unplaced.append(p.key)
        metadata: dict[str, object] = {
            "location_precision": "site" if p.precision == "site" else "approximate",
            "location_source": f"https://www.wikidata.org/wiki/{p.wikidata}",
        }
        if p.operator:
            metadata["operator"] = p.operator
        if p.role:
            metadata["role"] = p.role
        await upsert_entity(
            db,
            EntityWrite(
                source_id=FACILITY_SOURCE,
                natural_key=p.key,
                type_id=p.type,
                name=p.name,
                geometry=Point(p.lon, p.lat),
                country_id=countries[p.country],
                parent_id=state or countries[p.country],
                metadata=metadata,
                aliases=[(a, "name") for a in p.aliases],
            ),
        )
    if unplaced:
        raise RuntimeError(f"No state within {NEAREST_STATE_KM} km for: {unplaced}")
    return {"facilities": len(facilities.points)}
