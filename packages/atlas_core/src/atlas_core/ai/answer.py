# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""An answer is a list of segments. A fact cites evidence ids; caveats and meta lines (sources,
cadence, DEMO notice) carry no claims of their own. Citations are numbered in order of first
use so the UI can render [1], [2] next to each sentence."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas_core.ai.tools import EvidenceItem


class Segment(BaseModel):
    model_config = ConfigDict(frozen=True)
    kind: Literal["fact", "caveat", "meta"]
    text: str
    cites: list[str] = Field(default_factory=list)  # evidence ids


class Draft(BaseModel):
    model_config = ConfigDict(frozen=True)
    segments: list[Segment]
    clarify: str | None = None  # one short clarifying question instead of an answer


class Citation(BaseModel):
    model_config = ConfigDict(frozen=True)
    n: int
    evidence_id: str
    label: str
    link: str | None
    is_demo: bool


class Answer(BaseModel):
    model_config = ConfigDict(frozen=True)
    segments: list[Segment]
    citations: list[Citation]
    markdown: str
    clarify: str | None = None


def render(draft: Draft, bundle: dict[str, EvidenceItem]) -> Answer:
    order: dict[str, int] = {}
    for seg in draft.segments:
        for cid in seg.cites:
            if cid in bundle and cid not in order:
                order[cid] = len(order) + 1
    parts: list[str] = []
    for seg in draft.segments:
        marks = "".join(f"[{order[c]}]" for c in seg.cites if c in order)
        text = f"{seg.text} {marks}".strip() if marks else seg.text
        parts.append(f"_{text}_" if seg.kind == "caveat" else text)
    citations = [
        Citation(
            n=n,
            evidence_id=cid,
            label=bundle[cid].label,
            link=bundle[cid].link,
            is_demo=bundle[cid].is_demo,
        )
        for cid, n in order.items()
    ]
    markdown = draft.clarify or "\n\n".join(parts)
    return Answer(
        segments=draft.segments, citations=citations, markdown=markdown, clarify=draft.clarify
    )
