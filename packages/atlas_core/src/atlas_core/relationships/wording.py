# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""The wording policy (Part 6): one function decides how every relationship may be described,
so neither the UI nor the AI layer can overstate a claim.

| Class | Meaning | Allowed wording |
|---|---|---|
| WORLD | how the world is arranged | stated as fact, with its source |
| STATISTICAL | measured co-movement | "has historically moved with" |
| CAUSAL_HYPOTHESIS | curated, plausible, not documented | "may affect" |
| DOCUMENTED_CAUSAL | supported by cited sources | "evidence suggests ... affects" |

A statistical link is never upgraded to a causal one here or anywhere else.
"""

from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class RelationshipClass(StrEnum):
    WORLD = "WORLD"
    STATISTICAL = "STATISTICAL"
    CAUSAL_HYPOTHESIS = "CAUSAL_HYPOTHESIS"
    DOCUMENTED_CAUSAL = "DOCUMENTED_CAUSAL"


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class Phrase(BaseModel):
    """How a link reads: "<subject> <verb> <object>", optionally led by `lead`."""

    model_config = ConfigDict(frozen=True)
    relationship_class: RelationshipClass
    confidence: Confidence
    lead: str  # e.g. "Evidence suggests"; empty for none
    verb: str  # e.g. "has historically moved with"
    inverse_verb: str  # the same for a negative association / opposite direction
    caveat: str  # the sentence that must accompany the link

    def sentence(self, subject: str, obj: str, *, inverse: bool = False) -> str:
        verb = self.inverse_verb if inverse else self.verb
        core = f"{subject} {verb} {obj}"
        if self.lead:
            return f"{self.lead} {core[0].lower()}{core[1:]}."
        return f"{core[0].upper()}{core[1:]}."


_QUALIFIER = {Confidence.HIGH: "", Confidence.MEDIUM: "loosely ", Confidence.LOW: "weakly "}


def phrase_for(cls: RelationshipClass, confidence: Confidence) -> Phrase:
    q = _QUALIFIER[confidence]
    if cls is RelationshipClass.WORLD:
        return Phrase(
            relationship_class=cls,
            confidence=confidence,
            lead="",
            verb="is linked to",
            inverse_verb="is linked to",
            caveat="A recorded fact about how the world is arranged, from the source shown.",
        )
    if cls is RelationshipClass.STATISTICAL:
        return Phrase(
            relationship_class=cls,
            confidence=confidence,
            lead="",
            verb=f"has historically {q}moved with",
            inverse_verb=f"has historically {q}moved opposite to",
            caveat=(
                "A statistical association found in past data. It does not show that one "
                "causes the other, and it may not hold in future."
            ),
        )
    if cls is RelationshipClass.CAUSAL_HYPOTHESIS:
        verb = "may affect" if confidence is not Confidence.LOW else "could possibly affect"
        return Phrase(
            relationship_class=cls,
            confidence=confidence,
            lead="",
            verb=verb,
            inverse_verb=verb,
            caveat="A plausible mechanism curated by ATLAS; not yet supported by cited evidence.",
        )
    return Phrase(
        relationship_class=cls,
        confidence=confidence,
        lead="Evidence suggests" if confidence is not Confidence.LOW else "Some evidence suggests",
        verb="affects",
        inverse_verb="affects",
        caveat="Supported by the cited sources; the size and timing of the effect vary.",
    )


# Words that assert causation. They may only appear in DOCUMENTED_CAUSAL wording, and even
# there only as "affects" behind "Evidence suggests".
CAUSAL_WORDS = re.compile(
    r"\b(causes?|caused|causing|drives?|driven|driving|leads? to|results? in|due to|because|"
    r"determines?|triggers?|makes?|forces?|pushes|pushed|affects?)\b",
    re.IGNORECASE,
)


def overstates(text: str, cls: RelationshipClass) -> bool:
    """True when `text` claims more than its class allows."""
    if cls is RelationshipClass.DOCUMENTED_CAUSAL:
        return False
    if cls is RelationshipClass.CAUSAL_HYPOTHESIS:
        allowed = re.sub(r"\b(may|could possibly) affect\b", "", text, flags=re.IGNORECASE)
        return bool(CAUSAL_WORDS.search(allowed))
    return bool(CAUSAL_WORDS.search(text))
