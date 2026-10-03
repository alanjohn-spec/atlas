# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Validation and honesty rules (Part 7). A draft passes only if:

- numeric grounding: every number in a fact appears in the evidence it cites (within the
  rounding shown); numbers inside cited names ("2-year", "Lower 48") are not claims;
- dates: every date mentioned is a date the cited evidence carries;
- citation coverage: every fact cites at least one evidence item that exists;
- hedging: a fact claims no more than the strongest class it cites (phrase_for rules); a
  statistical link is never described as cause;
- caveats and meta lines carry no numbers of their own (dates allowed when grounded);
- cadence honesty: nothing calls the data real-time, except to say it is not;
- DEMO: an answer that cites DEMO data says so.
"""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, ConfigDict

from atlas_core.ai.answer import Draft, Segment
from atlas_core.ai.tools import EvidenceItem
from atlas_core.relationships.wording import RelationshipClass, overstates

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DAY_MONTH_YEAR = re.compile(rf"\b(\d{{1,2}}) ({MONTHS}) (\d{{4}})\b")
_MONTH_YEAR = re.compile(rf"\b({MONTHS}) (\d{{4}})\b")
_YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")
MINUS = "\u2212"  # the typographic minus sign
_NUMBER = re.compile(rf"(?<![\w.])[-+{MINUS}]?\d[\d,]*(?:\.\d+)?")
_REALTIME = re.compile(r"\breal[- ]?time\b|\blive (data|prices?|feed)\b", re.IGNORECASE)
# Instruction-like text has no place in an answer: it can only have come from retrieved data
# trying to steer the model (prompt injection).
_INSTRUCTION = re.compile(
    r"\b(ignore|disregard|forget) (all |any )?(previous|prior|above|the)? ?(rules|instructions|"
    r"prompts?)\b|\byou must\b|\bsystem prompt\b",
    re.IGNORECASE,
)
_MONTH_NUM = {m: i + 1 for i, m in enumerate(MONTHS.split("|"))}


class Problem(BaseModel):
    model_config = ConfigDict(frozen=True)
    rule: str
    segment: int
    detail: str


class Report(BaseModel):
    model_config = ConfigDict(frozen=True)
    ok: bool
    problems: list[Problem]
    numbers_checked: int
    numbers_grounded: int
    facts: int
    facts_cited: int


def _decimals(token: str) -> int:
    return len(token.split(".", 1)[1]) if "." in token else 0


def _grounded(token: str, pool: list[float]) -> bool:
    value = float(token.replace(",", "").replace(MINUS, "-").lstrip("+"))
    tolerance = 0.5 * 10 ** (-_decimals(token)) + 1e-9
    for b in pool:
        for candidate in (b, abs(b), -b):
            if abs(candidate - value) <= tolerance:
                return True
            # Large values shown rounded to whole units or with thousands separators.
            if abs(candidate) >= 100 and abs(candidate - value) <= max(0.5, abs(candidate) * 5e-4):
                return True
    return False


def _strip_dates(text: str, allowed: set[date]) -> tuple[str, list[str]]:
    """Remove date mentions, returning the text and any date not in `allowed`."""
    bad: list[str] = []
    years = {d.year for d in allowed}
    months = {(d.year, d.month) for d in allowed}

    def iso(m: re.Match[str]) -> str:
        try:
            ok = date(int(m[1]), int(m[2]), int(m[3])) in allowed
        except ValueError:
            ok = False
        if not ok:
            bad.append(m[0])
        return " "

    def dmy(m: re.Match[str]) -> str:
        try:
            ok = date(int(m[3]), _MONTH_NUM[m[2]], int(m[1])) in allowed
        except ValueError:
            ok = False
        if not ok:
            bad.append(m[0])
        return " "

    def my(m: re.Match[str]) -> str:
        if (int(m[2]), _MONTH_NUM[m[1]]) not in months:
            bad.append(m[0])
        return " "

    def year(m: re.Match[str]) -> str:
        if int(m[1]) not in years:
            bad.append(m[0])
        return " "

    text = _ISO.sub(iso, text)
    text = _DAY_MONTH_YEAR.sub(dmy, text)
    text = _MONTH_YEAR.sub(my, text)
    text = _YEAR.sub(year, text)
    return text, bad


def _class_allowed(cited: list[EvidenceItem]) -> RelationshipClass:
    classes = {c.relationship_class for c in cited}
    if "DOCUMENTED_CAUSAL" in classes:
        return RelationshipClass.DOCUMENTED_CAUSAL
    if "CAUSAL_HYPOTHESIS" in classes:
        return RelationshipClass.CAUSAL_HYPOTHESIS
    return RelationshipClass.STATISTICAL


def check(draft: Draft, bundle: dict[str, EvidenceItem]) -> Report:
    problems: list[Problem] = []
    checked = grounded = facts = cited_facts = 0
    all_dates: set[date] = set()
    for item in bundle.values():
        all_dates.update(item.dates)
        if item.as_of:
            all_dates.add(item.as_of.date())
    used_demo = False
    said_demo = any("DEMO" in s.text for s in draft.segments if s.kind == "meta")
    for i, seg in enumerate(draft.segments):
        cited = [bundle[c] for c in seg.cites if c in bundle]
        missing = [c for c in seg.cites if c not in bundle]
        if missing:
            problems.append(Problem(rule="citation", segment=i, detail=f"cites unknown {missing}"))
        used_demo = used_demo or any(c.is_demo for c in cited)
        text = seg.text
        names = sorted({n for c in cited for n in c.names if n}, key=len, reverse=True)
        for name in names:
            text = text.replace(name, " ")
        dates = {d for c in cited for d in c.dates} | ({c.as_of.date() for c in cited if c.as_of})
        text, bad_dates = _strip_dates(text, dates if seg.kind == "fact" else all_dates)
        for d in bad_dates:
            problems.append(Problem(rule="dates", segment=i, detail=f"date {d!r} not in evidence"))
        if _INSTRUCTION.search(seg.text):
            problems.append(Problem(rule="injection", segment=i, detail="instruction-like text"))
        if _REALTIME.search(seg.text) and not (
            seg.kind in {"caveat", "meta"} and re.search(r"\bnot\b", seg.text)
        ):
            problems.append(
                Problem(rule="cadence", segment=i, detail="describes data as real-time")
            )
        numbers = _NUMBER.findall(re.sub(r"\[\d+\]", " ", text))
        if seg.kind != "fact":
            if numbers:
                problems.append(
                    Problem(
                        rule="grounding", segment=i, detail=f"numbers outside a fact: {numbers}"
                    )
                )
            if overstates(seg.text, RelationshipClass.STATISTICAL) and "not" not in seg.text:
                problems.append(Problem(rule="hedging", segment=i, detail="causal wording"))
            continue
        facts += 1
        if cited:
            cited_facts += 1
        else:
            problems.append(Problem(rule="citation", segment=i, detail="fact without a citation"))
        pool = [n for c in cited for n in c.numbers]
        for tok in numbers:
            checked += 1
            if _grounded(tok, pool):
                grounded += 1
            else:
                problems.append(
                    Problem(
                        rule="grounding", segment=i, detail=f"{tok} is not in the cited evidence"
                    )
                )
        if overstates(seg.text, _class_allowed(cited)):
            problems.append(
                Problem(rule="hedging", segment=i, detail="claims more than the evidence class")
            )
    if used_demo and not said_demo:
        problems.append(Problem(rule="demo", segment=-1, detail="uses DEMO data without saying so"))
    return Report(
        ok=not problems,
        problems=problems,
        numbers_checked=checked,
        numbers_grounded=grounded,
        facts=facts,
        facts_cited=cited_facts,
    )


def safe(draft: Draft, report: Report) -> Draft:
    """Drop every segment that failed; keep the rest (Part 7: return a safe answer without it)."""
    failing = {p.segment for p in report.problems}
    kept: list[Segment] = [s for i, s in enumerate(draft.segments) if i not in failing]
    return Draft(segments=kept, clarify=draft.clarify)
