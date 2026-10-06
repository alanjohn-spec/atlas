# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Load the listed companies in data/companies/companies.yaml.

Identity only (name, headquarters country, listing, role on the causation paths), so the
entities sit under ATLAS's own reference source. A company's `ticker` external id binds its
share-price series; the price data itself carries the market-data licence.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.ontology.entities_write import EntityWrite, entity_id_by_external, upsert_entity

COMPANY_SOURCE = "atlas_reference"
TICKER_SCHEME = "ticker"
SEC_CIK_SCHEME = "sec_cik"


class Company(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str = Field(pattern=r"^[a-z0-9_]+$")
    name: str
    country: str = Field(pattern=r"^[A-Z]{2}$")  # headquarters
    ticker: str | None = None  # None for a filer with no listed shares (BNSF, owned by Berkshire)
    exchange: str | None = None
    role: str
    note: str = ""
    sec_cik: str | None = Field(default=None, pattern=r"^\d{10}$")  # SEC filer id


class CompaniesFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    companies: list[Company]


def read_companies(path: Path) -> CompaniesFile:
    parsed = CompaniesFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    for field in ("key", "ticker", "sec_cik"):
        values = [v for c in parsed.companies if (v := getattr(c, field)) is not None]
        if len(values) != len(set(values)):
            raise ValueError(f"company {field}s must be unique")
    return parsed


async def load_companies(db: AsyncSession, data: CompaniesFile) -> dict[str, int]:
    countries: dict[str, UUID] = {}
    for code in {c.country for c in data.companies}:
        country = await entity_id_by_external(db, "iso3166_1_alpha2", code)
        if country is None:
            raise RuntimeError(f"Country {code} is not loaded; run 'atlas seed geography' first.")
        countries[code] = country
    for c in data.companies:
        await upsert_entity(
            db,
            EntityWrite(
                source_id=COMPANY_SOURCE,
                natural_key=f"company:{c.key}",
                type_id="company",
                name=c.name,
                country_id=countries[c.country],
                metadata={
                    "sec_cik": c.sec_cik,
                    "ticker": c.ticker,
                    "exchange": c.exchange,
                    "role": c.role,
                    "note": c.note,
                },
                aliases=[(c.ticker, "code")] if c.ticker else [],
                external_ids=[
                    *([(TICKER_SCHEME, c.ticker)] if c.ticker else []),
                    *([(SEC_CIK_SCHEME, c.sec_cik)] if c.sec_cik else []),
                ],
            ),
        )
    return {"companies": len(data.companies)}
