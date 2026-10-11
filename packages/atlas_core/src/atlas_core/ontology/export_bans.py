# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Fuel export bans as events (completion plan E14), from data/events/export_bans.yaml.

Each ban is an `export_ban` event attached to its country, under ATLAS's own reference source
(the list is curated), with its first evidence item's URL. A ban whose start year is in none of
its evidence quotes is a load error, so a mistyped date cannot reach the map; an end is recorded
only when a source states it. The export-ban shock names a country's past bans from here."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.causal.rules import RuleSet
from atlas_core.ontology.entities_write import entity_id_by_external

SOURCE = "atlas_reference"
KEY = "export-ban:"


class Ban(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    key: str = Field(pattern=r"^[a-z]{2}-\d{4}-\d{2}$")
    country: str = Field(pattern=r"^[A-Z]{2}$")
    products: str
    starts_on: date
    ends_on: date | None = None
    ends_note: str = ""
    title: str
    summary: str
    evidence: list[str] = Field(min_length=1)
    confidence: Literal["high", "medium", "low"] = "medium"

    @model_validator(mode="after")
    def _dates(self) -> Ban:
        if self.ends_on is not None and self.ends_on < self.starts_on:
            raise ValueError(f"{self.key}: ends before it starts")
        if self.ends_on is not None and not self.ends_note:
            raise ValueError(f"{self.key}: say where the end date comes from (ends_note)")
        return self


class CitedExports(BaseModel):
    """A country's refined product exports a year, for countries JODI has none for."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    year: int = Field(ge=2000, le=2100)
    products_mt: float = Field(gt=0)
    evidence: str


class BansFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    exports: list[CitedExports] = []
    bans: list[Ban]


def read_bans(path: Path, rules: RuleSet) -> BansFile:
    parsed = BansFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    keys = [b.key for b in parsed.bans]
    if len(keys) != len(set(keys)):
        raise ValueError("export ban keys must be unique")
    evidence = {e.id: e for e in rules.evidence}
    for b in parsed.bans:
        missing = [e for e in b.evidence if e not in evidence]
        if missing:
            raise ValueError(f"{b.key}: unknown evidence {missing}")
        quotes = " ".join(q for e in b.evidence for q in evidence[e].quotes)
        if str(b.starts_on.year) not in quotes:
            raise ValueError(f"{b.key}: its start year is in none of its quotes")
    for x in parsed.exports:
        if x.evidence not in evidence:
            raise ValueError(f"{x.country}: unknown evidence {x.evidence}")
        said = " ".join(evidence[x.evidence].quotes)
        if f"exported {x.products_mt:g} Mt" not in said or str(x.year) not in said:
            raise ValueError(f"{x.country}: {x.products_mt:g} Mt in {x.year} is not in its quote")
    return parsed


async def load_bans(db: AsyncSession, data: BansFile, rules: RuleSet) -> dict[str, int]:
    urls = {e.id: e.url for e in rules.evidence}
    loaded = []
    for b in data.bans:
        country = await entity_id_by_external(db, "iso3166_1_alpha2", b.country)
        if country is None:
            raise RuntimeError(f"Country {b.country} is not loaded; run 'atlas seed geography'.")
        end = f" Ended: {b.ends_note}." if b.ends_on else " End not recorded."
        await db.execute(
            text(
                """
                INSERT INTO events (event_type, title, summary, starts_on, ends_on, entity_ids,
                  source_id, url, confidence, natural_key)
                VALUES ('export_ban', :t, :s, :a, :b, ARRAY[CAST(:c AS uuid)], :src, :u, :conf, :k)
                ON CONFLICT (source_id, natural_key) DO UPDATE SET title = EXCLUDED.title,
                  summary = EXCLUDED.summary, starts_on = EXCLUDED.starts_on,
                  ends_on = EXCLUDED.ends_on, entity_ids = EXCLUDED.entity_ids,
                  url = EXCLUDED.url, confidence = EXCLUDED.confidence
                """
            ),
            {
                "t": f"{b.title} ({b.products})",
                "s": b.summary + end,
                "a": b.starts_on,
                "b": b.ends_on,
                "c": str(country),
                "src": SOURCE,
                "u": urls[b.evidence[0]],
                "conf": b.confidence,
                "k": f"{KEY}{b.key}",
            },
        )
        loaded.append(f"{KEY}{b.key}")
    for x in data.exports:
        country = await entity_id_by_external(db, "iso3166_1_alpha2", x.country)
        if country is None:
            continue
        await db.execute(
            text(
                "UPDATE entities SET metadata = metadata || CAST(:m AS jsonb) WHERE id = :id"
            ),
            {
                "id": country,
                "m": json.dumps(
                    {"cited_product_exports": {"year": x.year, "mt": x.products_mt,
                                               "evidence": x.evidence}}
                ),
            },
        )  # fmt: skip
    await db.execute(
        text(
            "DELETE FROM events WHERE source_id = :s AND event_type = 'export_ban' "
            "AND NOT (natural_key = ANY(:k))"
        ),
        {"s": SOURCE, "k": loaded},
    )
    return {"export_bans": len(loaded)}


async def past_bans(db: AsyncSession, country: object) -> list[str]:
    """'Sep 2023-Nov 2023 (gasoline and diesel)' for each recorded ban of a country."""
    rows = (
        await db.execute(
            text(
                """
                SELECT e.title, e.starts_on, e.ends_on FROM events e
                  JOIN sources_visible s ON s.id = e.source_id
                 WHERE e.event_type = 'export_ban' AND CAST(:c AS uuid) = ANY(e.entity_ids)
                 ORDER BY e.starts_on
                """
            ),
            {"c": str(country)},
        )
    ).all()
    out = []
    for r in rows:
        span = (
            f"{r.starts_on:%b %Y}-{r.ends_on:%b %Y}" if r.ends_on else f"from {r.starts_on:%b %Y}"
        )
        products = r.title.split(" (", 1)[1][:-1] if " (" in r.title else ""
        out.append(f"{span} ({products})" if products else span)
    return out
