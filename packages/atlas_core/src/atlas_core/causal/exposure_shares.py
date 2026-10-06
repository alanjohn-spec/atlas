# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Each country's share of routed crude or LNG cut off or delayed by a closure, from
`route_exposure` (computed by `atlas routes exposure`). Shared by Event -> everywhere and
Event -> one place, so the two always agree."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

NODES = {"chokepoint5": "malacca", "chokepoint1": "suez", "chokepoint4": "bab_el_mandeb"}
KEYS = {"hormuz": "chokepoint6", **{node: key for key, node in NODES.items()}}
BLOCKING = {"hormuz"}  # no sea route around it; the others are detours


@dataclass(frozen=True)
class Exposure:
    """Keyed by (country, side): its name, routed total (kt a year), share cut off, delayed."""

    names: dict[tuple[UUID, str], str]
    total: dict[tuple[UUID, str], float]
    cut: dict[tuple[UUID, str], float]
    delayed: dict[tuple[UUID, str], float]

    @property
    def importers(self) -> int:
        return len({k for k in self.names if k[1] == "import"})


async def exposure(
    db: AsyncSession, closed: list[str], share: float, commodity: str = "crude"
) -> Exposure | None:
    """None when no routed flows are visible to the caller (personal-use data)."""
    keys = [KEYS[c] for c in closed if c in KEYS]
    rows = (
        await db.execute(
            text(
                """
                SELECT r.country_id, e.name, r.side, r.passage, r.crude_kt, r.share
                  FROM route_exposure r JOIN sources_visible s ON s.id = r.source_id
                  JOIN entities e ON e.id = r.country_id
                 WHERE r.commodity = :commodity
                """
            ),
            {"commodity": commodity},
        )
    ).all()
    if not rows:
        return None
    blocking = {KEYS[c] for c in closed if c in BLOCKING}
    out = Exposure(names={}, total={}, cut={}, delayed={})
    for r in rows:
        k = (r.country_id, r.side)
        out.names[k] = r.name
        if r.passage == "total" or (r.side == "import" and r.share > 0):
            # import totals: any row gives kt / share; exports carry an explicit total row
            t = r.crude_kt if r.passage == "total" else r.crude_kt / r.share
            out.total[k] = max(out.total.get(k, 0.0), t)
        if r.passage in keys:
            bucket = out.cut if r.passage in blocking else out.delayed
            bucket[k] = min(bucket.get(k, 0.0) + r.share * share, 1.0)
    return out
