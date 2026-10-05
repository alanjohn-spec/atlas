# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Load the maritime chokepoints in data/routes/chokepoints.yaml.

A chokepoint belongs to no country (most are shared waters), so it has no country or parent.
Its entity carries the `portwatch` external id that binds IMF PortWatch's transit series, and
its source is IMF PortWatch, so the points share that licence (operator-only for now).
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field
from shapely.geometry import Point
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.entities_write import EntityWrite, upsert_entity

CHOKEPOINT_SOURCE = "imf_portwatch"
PORTWATCH_SCHEME = "portwatch"


class Chokepoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str
    name: str
    kind: Literal["strait", "canal", "cape"]
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)
    portwatch: str = Field(pattern=r"^chokepoint\d+$")
    searoute: str | None = None  # the passage name the routing library can close
    bypasses: list[str] = Field(default_factory=list)


class ChokepointsFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    chokepoints: list[Chokepoint]


def read_chokepoints(path: Path) -> ChokepointsFile:
    parsed = ChokepointsFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    keys = {c.key for c in parsed.chokepoints}
    if len(keys) != len(parsed.chokepoints):
        raise ValueError("chokepoint keys must be unique")
    for c in parsed.chokepoints:
        unknown = [b for b in c.bypasses if b not in keys or b == c.key]
        if unknown:
            raise ValueError(f"{c.key}: unknown bypasses {unknown}")
    return parsed


async def load_chokepoints(db: AsyncSession, data: ChokepointsFile) -> dict[str, int]:
    names = {c.key: c.name for c in data.chokepoints}
    for c in data.chokepoints:
        metadata: dict[str, object] = {
            "kind": c.kind,
            "location_precision": "site",
            "location_source": "https://portwatch.imf.org/",
        }
        if c.bypasses:
            metadata["bypasses"] = [names[b] for b in c.bypasses]
        await upsert_entity(
            db,
            EntityWrite(
                source_id=CHOKEPOINT_SOURCE,
                natural_key=c.key,
                type_id="chokepoint",
                name=c.name,
                geometry=Point(c.lon, c.lat),
                metadata=metadata,
                external_ids=[(PORTWATCH_SCHEME, c.portwatch)],
            ),
        )
    return {"chokepoints": len(data.chokepoints)}
