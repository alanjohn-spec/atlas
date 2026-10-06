# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Every route and the access it requires. Shared by the gate test (every route is listed)
and the integration permission matrix (every role is tried against every row)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from atlas_core.accounts.policy import Permission

NIL = "00000000-0000-4000-8000-000000000000"  # a well-formed id that never exists


@dataclass(frozen=True)
class Case:
    method: str
    path: str  # FastAPI route template
    access: Permission | str  # a Permission, or "public" / "signed_in"
    body: dict[str, Any] | None = None

    def url(self) -> str:
        return (
            self.path.replace("{user_id}", NIL)
            .replace("{invitation_id}", NIL)
            .replace("{key_id}", NIL)
            .replace("{entity_id}", NIL)
            .replace("{series_id}", NIL)
            .replace("{run_id}", NIL)
            .replace("{signal_id}", NIL)
            .replace("{candidate_id}", NIL)
            .replace("{investigation_id}", NIL)
            .replace("{watchlist_id}", NIL)
            .replace("{item_id}", NIL)
            .replace("{rule_id}", NIL)
            .replace("{notification_id}", NIL)
            .replace("{node_id}", "no_such_node")
            .replace("{dataset_id}", "no_such_dataset")
            .replace("{period}", "2026-01-01")
            .replace("{layer}/{z}/{x}/{y}", "countries/0/0/0")
        )

    @property
    def route(self) -> str:
        """The FastAPI route template (without any query string)."""
        return self.path.split("?", 1)[0]


P = "/api/v1"
ORG = f"{P}/organizations/current"

CASES: tuple[Case, ...] = (
    Case("GET", f"{P}/health", "public"),
    Case("GET", f"{P}/ready", "public"),
    Case("GET", f"{P}/auth/providers", "public"),
    Case("GET", f"{P}/auth/google/start", "public"),
    Case("GET", f"{P}/auth/google/callback", "public"),
    Case("POST", f"{P}/auth/dev-login", "public"),
    Case("POST", f"{P}/auth/logout", "signed_in"),
    Case("GET", f"{P}/me", "signed_in"),
    Case("POST", f"{P}/me/active-organization", "signed_in"),
    Case("GET", ORG, Permission.ORG_READ),
    Case("PATCH", ORG, Permission.ORG_MANAGE, {"name": "Renamed"}),
    Case("GET", f"{ORG}/members", Permission.MEMBERS_READ),
    Case("PATCH", f"{ORG}/members/{{user_id}}", Permission.MEMBERS_MANAGE, {"role": "viewer"}),
    Case("DELETE", f"{ORG}/members/{{user_id}}", Permission.MEMBERS_MANAGE),
    Case("GET", f"{ORG}/invitations", Permission.INVITATIONS_MANAGE),
    Case(
        "POST",
        f"{ORG}/invitations",
        Permission.INVITATIONS_MANAGE,
        {"email": "matrix-invitee@example-atlas.com", "role": "viewer"},
    ),
    Case("DELETE", f"{ORG}/invitations/{{invitation_id}}", Permission.INVITATIONS_MANAGE),
    Case("GET", f"{P}/api-keys", Permission.API_KEYS_MANAGE),
    Case("POST", f"{P}/api-keys", Permission.API_KEYS_MANAGE, {"name": "matrix"}),
    Case("DELETE", f"{P}/api-keys/{{key_id}}", Permission.API_KEYS_MANAGE),
    Case("GET", f"{P}/entitlements", Permission.ORG_READ),
    Case("GET", f"{P}/usage", Permission.USAGE_READ),
    Case("GET", f"{P}/audit-log", Permission.AUDIT_READ),
    Case("GET", f"{P}/search?q=jam", Permission.DATA_READ),
    Case("GET", f"{P}/entities/{{entity_id}}", Permission.DATA_READ),
    Case("GET", f"{P}/entities/{{entity_id}}/nearby", Permission.DATA_READ),
    Case("GET", f"{P}/entities/{{entity_id}}/ownership", Permission.DATA_READ),
    Case("GET", f"{P}/entities/{{entity_id}}/within", Permission.DATA_READ),
    Case("GET", f"{P}/map/layers", Permission.DATA_READ),
    Case("GET", f"{P}/map/countries", Permission.DATA_READ),
    Case("GET", f"{P}/routes/sea?from={NIL}&to={NIL}", Permission.DATA_READ),
    Case("GET", f"{P}/routes/chokepoints", Permission.DATA_READ),
    Case("GET", f"{P}/impact/scenario?closed=hormuz", Permission.DATA_READ),
    Case("GET", f"{P}/impact/entities/{{entity_id}}", Permission.DATA_READ),
    Case("GET", f"{P}/impact/replays", Permission.DATA_READ),
    Case("GET", f"{P}/map/tiles/{{layer}}/{{z}}/{{x}}/{{y}}.mvt", Permission.DATA_READ),
    Case("GET", f"{P}/commodities", Permission.DATA_READ),
    Case("GET", f"{P}/metrics", Permission.DATA_READ),
    Case("GET", f"{P}/units/convert?value=1&from=bbl&to=m3", Permission.DATA_READ),
    Case("GET", f"{P}/datasets", Permission.DATA_READ),
    Case("GET", f"{P}/series", Permission.DATA_READ),
    Case("GET", f"{P}/series/{{series_id}}", Permission.DATA_READ),
    Case("GET", f"{P}/series/{{series_id}}/related", Permission.DATA_READ),
    Case("GET", f"{P}/series/{{series_id}}/markets", "operator"),
    Case("GET", f"{P}/compare?ids={{series_id}}", Permission.DATA_READ),
    Case("GET", f"{P}/series/{{series_id}}/export", Permission.DATA_READ),
    Case("GET", f"{P}/series/{{series_id}}/observations", Permission.DATA_READ),
    Case("GET", f"{P}/series/{{series_id}}/observations/{{period}}/lineage", Permission.DATA_READ),
    Case("GET", f"{P}/signals", Permission.DATA_READ),
    Case("GET", f"{P}/signals/export", Permission.DATA_READ),
    Case("GET", f"{P}/impact/graph", Permission.DATA_READ),
    Case("POST", f"{P}/ask", Permission.DATA_READ, {"question": "What changed in crude?"}),
    Case("POST", f"{P}/ask/stream", Permission.DATA_READ, {"question": "What changed in crude?"}),
    Case("GET", f"{P}/investigations", Permission.DATA_READ),
    Case("GET", f"{P}/watchlists", Permission.DATA_READ),
    Case("POST", f"{P}/watchlists", Permission.WATCHLISTS_MANAGE, {"name": "Crude"}),
    Case("GET", f"{P}/watchlists/{{watchlist_id}}", Permission.DATA_READ),
    Case("PATCH", f"{P}/watchlists/{{watchlist_id}}", Permission.WATCHLISTS_MANAGE, {"name": "x"}),
    Case("DELETE", f"{P}/watchlists/{{watchlist_id}}", Permission.WATCHLISTS_MANAGE),
    Case(
        "POST",
        f"{P}/watchlists/{{watchlist_id}}/items",
        Permission.WATCHLISTS_MANAGE,
        {"entity_id": NIL},
    ),
    Case(
        "DELETE", f"{P}/watchlists/{{watchlist_id}}/items/{{item_id}}", Permission.WATCHLISTS_MANAGE
    ),
    Case(
        "POST",
        f"{P}/watchlists/{{watchlist_id}}/rules",
        Permission.WATCHLISTS_MANAGE,
        {"name": "x", "kind": "signal"},
    ),
    Case("PATCH", f"{P}/alert-rules/{{rule_id}}", Permission.WATCHLISTS_MANAGE, {"active": False}),
    Case("DELETE", f"{P}/alert-rules/{{rule_id}}", Permission.WATCHLISTS_MANAGE),
    Case("GET", f"{P}/notifications", Permission.DATA_READ),
    Case("POST", f"{P}/notifications/{{notification_id}}/read", Permission.DATA_READ),
    Case("POST", f"{P}/mcp", Permission.DATA_READ, {"jsonrpc": "2.0", "id": 1, "method": "ping"}),
    Case("GET", f"{P}/investigations/{{investigation_id}}", Permission.DATA_READ),
    Case(
        "PATCH", f"{P}/investigations/{{investigation_id}}", Permission.DATA_READ, {"saved": True}
    ),
    Case("GET", f"{P}/impact/nodes/{{node_id}}/chains", Permission.DATA_READ),
    Case("GET", f"{P}/series/{{series_id}}/impact", Permission.DATA_READ),
    Case("GET", f"{P}/signals/{{signal_id}}", Permission.DATA_READ),
    Case("GET", f"{P}/events", Permission.DATA_READ),
    Case("GET", f"{P}/admin/pipelines", "operator"),
    Case("POST", f"{P}/admin/pipelines/{{dataset_id}}/runs", "operator", {"dry_run": True}),
    Case("GET", f"{P}/admin/pipelines/{{dataset_id}}/runs", "operator"),
    Case("GET", f"{P}/admin/runs/{{run_id}}", "operator"),
    Case("GET", f"{P}/admin/relationship-candidates", "operator"),
    Case(
        "POST",
        f"{P}/admin/relationship-candidates/{{candidate_id}}/decision",
        "operator",
        {"decision": "rejected"},
    ),
    Case("GET", f"{P}/admin/news-watches", "operator"),
    Case(
        "POST",
        f"{P}/admin/news-alerts/{{alert_id}}/decision",
        "operator",
        {"decision": "dismissed"},
    ),
    Case("GET", f"{P}/admin/quarantine", "operator"),
    Case("GET", f"{P}/admin/licences", "operator"),
)
