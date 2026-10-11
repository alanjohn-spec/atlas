# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Load country and first-level boundaries from Natural Earth (public domain).

All countries are loaded (they are the basemap and give context); first-level divisions
only for the countries listed in reference/geography.yaml. The raw archives are cached
and their SHA-256 recorded, so a run can be repeated offline and audited.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
import shapefile
import yaml
from pydantic import BaseModel, ConfigDict
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.validation import make_valid
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.entities_write import EntityWrite, upsert_entity
from atlas_core.ontology.reference import DIR

log = logging.getLogger("atlas.geography")


class _Archive(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    url: str
    point_of_view: str | None = None
    countries: list[str] = []


class GeographyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    source: str
    countries: _Archive
    admin1: _Archive


def config() -> GeographyConfig:
    raw = yaml.safe_load((DIR / "geography.yaml").read_text(encoding="utf-8"))
    return GeographyConfig.model_validate(raw)


def fetch(url: str, cache_dir: Path) -> tuple[Path, str]:
    """Download once into the cache; return (path, sha256)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / url.rsplit("/", 1)[-1]
    if not path.exists():
        log.info("downloading %s", url)
        with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as response:
            response.raise_for_status()
            tmp = path.with_suffix(".part")
            with tmp.open("wb") as fh:
                for chunk in response.iter_bytes():
                    fh.write(chunk)
            tmp.rename(path)
    return path, hashlib.sha256(path.read_bytes()).hexdigest()


def _geometry(geo: Any) -> BaseGeometry:
    geom = shape(geo)
    return geom if geom.is_valid else make_valid(geom)


def iso_owners(records: Iterable[dict[str, Any]]) -> dict[str, str]:
    """ISO alpha-2 code -> the ADM0_A3 of the one record that owns it: the record whose own
    ADM0_A3 equals its ISO3, else the first record carrying the code."""
    owner: dict[str, str] = {}
    for rec in records:
        iso2 = rec["ISO_A2_EH"]
        if not iso2 or iso2 == "-99":
            continue
        if iso2 not in owner or rec["ADM0_A3"] == rec["ISO_A3_EH"]:
            owner[iso2] = rec["ADM0_A3"]
    return owner


async def load_geography(db: AsyncSession, cache_dir: Path) -> dict[str, int]:
    cfg = config()
    countries_path, countries_sha = fetch(cfg.countries.url, cache_dir)
    admin1_path, admin1_sha = fetch(cfg.admin1.url, cache_dir)

    country_ids: dict[str, UUID] = {}
    # Natural Earth gives some territories their sovereign's ISO code (Ashmore and Cartier Is.
    # carry AU, Clipperton I. carries FR). An ISO code belongs to one entity, so it goes to the
    # record whose own ADM0_A3 is that ISO3 (Australia, AUS), else to the first record with it.
    with shapefile.Reader(str(countries_path)) as reader:
        owner = iso_owners(r.as_dict() for r in reader.iterRecords())
    with shapefile.Reader(str(countries_path)) as reader:
        for sr in reader.iterShapeRecords():
            rec = sr.record.as_dict()
            iso2, iso3 = rec["ISO_A2_EH"], rec["ISO_A3_EH"]
            if owner.get(iso2) != rec["ADM0_A3"]:
                iso2 = iso3 = "-99"  # a territory sharing its sovereign's code
            external = [("ne_adm0_a3", rec["ADM0_A3"])]
            external += [("iso3166_1_alpha2", iso2)] if iso2 and iso2 != "-99" else []
            external += [("iso3166_1_alpha3", iso3)] if iso3 and iso3 != "-99" else []
            aliases = {rec["NAME_LONG"], rec["FORMAL_EN"] or "", rec["NAME_ALT"] or ""}
            country_ids[rec["ADM0_A3"]] = await upsert_entity(
                db,
                EntityWrite(
                    source_id=cfg.source,
                    natural_key=f"adm0:{rec['ADM0_A3']}",
                    type_id="country",
                    name=rec["NAME"],
                    geometry=_geometry(sr.shape.__geo_interface__),
                    metadata={
                        "point_of_view": cfg.countries.point_of_view,
                        "source_file_sha256": countries_sha,
                        # World Bank region, as Natural Earth records it: the ranking's region
                        # filter reads it (completion plan C8).
                        "region_wb": rec.get("REGION_WB") or None,
                    },
                    aliases=[(a, "name") for a in sorted(aliases) if a]
                    + ([(iso3, "code")] if iso3 and iso3 != "-99" else []),
                    external_ids=external,
                ),
            )

    wanted = set(cfg.admin1.countries)
    states = 0
    with shapefile.Reader(str(admin1_path)) as reader:
        for sr in reader.iterShapeRecords():
            rec = sr.record.as_dict()
            if rec["adm0_a3"] not in wanted:
                continue
            country = country_ids[rec["adm0_a3"]]
            external = [("ne_adm1_code", rec["adm1_code"])]
            external += [("iso3166_2", rec["iso_3166_2"])] if rec["iso_3166_2"] else []
            external += [("hasc", rec["code_hasc"])] if rec["code_hasc"] else []
            external += [("wikidata", rec["wikidataid"])] if rec["wikidataid"] else []
            state_aliases = [(rec["postal"], "abbreviation")] if rec["postal"] else []
            state_aliases += [(a, "name") for a in (rec["name_alt"] or "").split("|") if a]
            await upsert_entity(
                db,
                EntityWrite(
                    source_id=cfg.source,
                    natural_key=f"adm1:{rec['adm1_code']}",
                    type_id="state",
                    name=rec["name"],
                    geometry=_geometry(sr.shape.__geo_interface__),
                    country_id=country,
                    parent_id=country,
                    metadata={
                        "division_type": rec["type_en"] or None,
                        "source_file_sha256": admin1_sha,
                    },
                    aliases=state_aliases,
                    external_ids=external,
                ),
            )
            states += 1
    return {"countries": len(country_ids), "states": states}
