# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Events (Part 4 rule 12): separate from observations, linked to entities."""

from __future__ import annotations

from datetime import date, timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from atlas_core.provenance import DataMeta, Envelope, SourceRef

RANGE_DAYS = {"7d": 7, "30d": 30, "90d": 90, "1y": 365}


class EventOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: UUID
    event_type: str
    title: str
    summary: str
    starts_on: date
    ends_on: date | None
    confidence: str
    entity_ids: list[UUID]
    entity_names: list[str]
    is_demo: bool


async def list_events(db: AsyncSession, *, region: str, range_: str) -> Envelope[list[EventOut]]:
    since = date.today() - timedelta(days=RANGE_DAYS[range_])
    code = {"us": "US", "in": "IN"}.get(region)
    rows = (
        await db.execute(
            text(
                """
                SELECT ev.*, s.name AS source_name, s.publisher, s.is_demo,
                       coalesce(l.attribution, s.name) AS attribution, l.url AS licence_url,
                       l.tier,
                       coalesce((SELECT array_agg(e.name ORDER BY e.name) FROM entities e
                                  WHERE e.id = ANY(ev.entity_ids)), '{}') AS entity_names,
                       (SELECT array_agg(DISTINCT iso.value) FROM entities e
                          JOIN entity_external_ids iso ON iso.entity_id = e.country_id
                           AND iso.scheme = 'iso3166_1_alpha2'
                         WHERE e.id = ANY(ev.entity_ids)) AS countries
                  FROM events ev JOIN sources_visible s ON s.id = ev.source_id
                  LEFT JOIN licence_records l ON l.id = s.licence_id
                 -- No end date means it is still going on, so it is in every recent window.
                 WHERE ev.ends_on IS NULL OR ev.ends_on >= :since
                 ORDER BY ev.starts_on DESC
                """
            ),
            {"since": since},
        )
    ).all()
    picked = [r for r in rows if code is None or not r.countries or code in r.countries]
    data = [
        EventOut(
            id=r.id,
            event_type=r.event_type,
            title=r.title,
            summary=r.summary,
            starts_on=r.starts_on,
            ends_on=r.ends_on,
            confidence=r.confidence,
            entity_ids=list(r.entity_ids),
            entity_names=list(r.entity_names),
            is_demo=r.is_demo,
        )
        for r in picked
    ]
    sources = [
        SourceRef(
            id=r.source_id,
            name=r.source_name,
            publisher=r.publisher,
            attribution=r.attribution,
            licence_url=r.licence_url,
            tier=r.tier,
            is_demo=r.is_demo,
        )
        for r in picked
    ]
    return Envelope(data=data, meta=DataMeta.of(sources, None))
