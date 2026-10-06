# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Load the oil and gas ports in data/routes/ports.yaml (generated from IMF PortWatch).

Each port is a `port` entity under the IMF PortWatch source (operator-only for now), in its
country, with the `portwatch` external id and, where PortWatch has one, its UN/LOCODE. The
port's shares of its country's seaborne imports and exports are kept so country-level flows
can be assigned to ports (routing, increment C12).
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field
from shapely.geometry import Point
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.chokepoints import CHOKEPOINT_SOURCE, PORTWATCH_SCHEME
from atlas_core.ontology.entities_write import EntityWrite, entity_id_by_external, upsert_entity


class Port(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str = Field(pattern=r"^(port|fso)\d+$")
    name: str
    country: str = Field(pattern=r"^[A-Z]{3}$")
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)
    tankers: int = Field(ge=0)
    exp_t: float = Field(ge=0)  # tanker export tonnes in the generator's year
    imp_t: float = Field(ge=0)  # tanker import tonnes
    imp: float = Field(ge=0, le=100)  # % of the country's seaborne imports
    exp: float = Field(ge=0, le=100)  # % of the country's seaborne exports
    locode: str | None = None


class PortsFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    ports: list[Port]


def read_ports(path: Path) -> PortsFile:
    parsed = PortsFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    keys = [p.key for p in parsed.ports]
    if len(keys) != len(set(keys)):
        raise ValueError("port keys must be unique")
    return parsed


async def load_ports(db: AsyncSession, data: PortsFile) -> dict[str, int]:
    countries: dict[str, UUID | None] = {}
    for code in {p.country for p in data.ports}:
        countries[code] = await entity_id_by_external(db, "iso3166_1_alpha3", code)
    unplaced = sorted({p.country for p in data.ports if countries[p.country] is None})
    loaded = 0
    for p in data.ports:
        country = countries[p.country]
        external = [(PORTWATCH_SCHEME, p.key)]
        if p.locode:
            external.append(("un_locode", p.locode))
        await upsert_entity(
            db,
            EntityWrite(
                source_id=CHOKEPOINT_SOURCE,
                natural_key=p.key,
                type_id="port",
                name=p.name,
                geometry=Point(p.lon, p.lat),
                country_id=country,
                parent_id=country,
                metadata={
                    "tanker_calls": p.tankers,
                    "tanker_export_t": p.exp_t,
                    "tanker_import_t": p.imp_t,
                    "share_of_country_imports_pct": p.imp,
                    "share_of_country_exports_pct": p.exp,
                    "location_precision": "site",
                    "location_source": "https://portwatch.imf.org/",
                },
                external_ids=external,
            ),
        )
        loaded += 1
    # Ports that fell off the generated list (too little tanker traffic) are removed.
    removed = len(
        (
            await db.execute(
                text(
                    "DELETE FROM entities WHERE source_id = :s AND type_id = 'port' "
                    "AND NOT (natural_key = ANY(:keep)) RETURNING id"
                ),
                {"s": CHOKEPOINT_SOURCE, "keep": [p.key for p in data.ports]},
            )
        ).all()
    )
    # Territories PortWatch lists under their own code (e.g. Gibraltar) load without a country.
    return {"ports": loaded, "ports_without_country": len(unplaced), "removed": removed}
