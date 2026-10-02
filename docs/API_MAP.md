# API map

Base path: `/api/v1`. OpenAPI is published at `/api/v1/openapi.json`.

## Conventions

- **Errors** always use one shape:
  `{"error": {"code": "<snake_case>", "message": "<plain sentence>", "request_id": "<id>"}}`.
- **Pagination** is by cursor: `?cursor=<opaque>&limit=<n>` returns
  `{"items": [...], "next_cursor": "..." | null}`.
- **Data envelope.** Every response carrying economic or market data includes
  `as_of`, `sources[]` (dataset ID, name and attribution), `is_demo`, and
  `licence` (a summary of the tiers involved). Account endpoints do not.
- **Authentication:** a session cookie for the web app, or
  `Authorization: Bearer atlas_<key>` for REST and MCP.
- **CSRF.** Cookie-authenticated POST, PUT, PATCH and DELETE requests need
  `X-CSRF-Token`. Requests authenticated by API key are exempt.
- **Permissions.** Each route declares a `Permission` from
  `atlas_core.accounts.policy`. "Public" means no authentication.
  "Operator" means `users.is_operator`.

Roles are cumulative: viewer < analyst < admin < owner.

## Slice 0

| Method and path | Permission | Notes |
|---|---|---|
| `GET /health` | public | Liveness |
| `GET /ready` | public | Database reachable and migrations at head |
| `GET /auth/providers` | public | Which sign-in methods are enabled (Google, and dev in local only) |
| `GET /auth/google/start` | public, rate-limited | Starts PKCE and redirects to Google |
| `GET /auth/google/callback` | public, rate-limited | Validates the ID token and creates a session, or redirects to request access |
| `POST /auth/dev-login` | public, local only, rate-limited | The route exists only when `ATLAS_ENV=local` and `ATLAS_DEV_LOGIN=true` |
| `POST /auth/logout` | authenticated | Revokes the session |
| `GET /me` | authenticated | User, active organization, role, permissions, memberships |
| `POST /me/active-organization` | authenticated | Switches the session's organization; the user must be a member |
| `GET /organizations/current` | `org:read` (viewer) | |
| `PATCH /organizations/current` | `org:manage` (owner) | Name, auto-join domain |
| `GET /organizations/current/members` | `members:read` (viewer) | |
| `PATCH /organizations/current/members/{user_id}` | `members:manage` (admin; only owners may grant or revoke owner) | Role change, audited |
| `DELETE /organizations/current/members/{user_id}` | `members:manage` (admin) | The last owner can't be removed |
| `GET /organizations/current/invitations` | `invitations:manage` (admin) | |
| `POST /organizations/current/invitations` | `invitations:manage` (admin) | Enforces the plan's seat entitlement |
| `DELETE /organizations/current/invitations/{id}` | `invitations:manage` (admin) | Revokes |
| `GET /api-keys` | `api_keys:manage` (admin) | Shows the prefix only |
| `POST /api-keys` | `api_keys:manage` (admin) | Requires the plan's `api_access`; returns the secret once |
| `DELETE /api-keys/{id}` | `api_keys:manage` (admin) | Revokes |
| `GET /usage` | `usage:read` (admin) | Current-month counts by kind, against plan limits |
| `GET /audit-log` | `audit:read` (admin) | Paginated by cursor |
| `GET /entitlements` | `org:read` (viewer) | The current plan and its limits |

## Slice 1

Every response carries the data envelope `{data, meta: {as_of, sources[], is_demo}}`,
and only rows from visible sources are returned.

| Method and path | Permission | Notes |
|---|---|---|
| `GET /search?q=&type=` | `data:read` (viewer, API key) | Trigram over names and aliases, ranked; returns context ("Gujarat, India") and the alias that matched |
| `GET /entities/{id}` | `data:read` | Type, aliases, external IDs, ancestors, location, bbox, children by type, commodity taxonomy |
| `GET /entities/{id}/nearby?radius_km=&type=` | `data:read` | Radius on the spheroid, measured to each item's real shape; at most 1,000 km |
| `GET /entities/{id}/within?type=` | `data:read` | Areas only: hierarchy members, plus points inside and lines crossing |
| `GET /map/layers` | `data:read` | Map-layer types with counts and a DEMO flag |
| `GET /map/tiles/{layer}/{z}/{x}/{y}.mvt` | `data:read` | `countries` and `states` (basemap) or any map-layer type; ETag plus 304 |
| `GET /commodities` | `data:read` | Taxonomy with parent keys |
| `GET /metrics` | `data:read` | Metric definitions |
| `GET /units/convert?value=&from=&to=&commodity=` | `data:read` | Flags approximate factors and cites every factor used |

## Later slices (groups reserved now so names don't drift)

| Group | Slice | Permission |
|---|---|---|
| `/series`, `/observations` | 2 | `data:read` (viewer) |
| `/sources`, `/datasets` (Data health) | 2 | `data:read` |
| `/admin/pipelines`, `/admin/runs`, `/admin/quarantine`, `/admin/licences`, `/admin/users` | 2 | operator |
| `/signals`, `/events` | 5 | `data:read` |
| `/related-series`, `/exports` | 6 | `data:read`; exports need `exports:create` (analyst) plus the entitlement |
| `/relationships`, `/impact`, `/admin/relationship-candidates` | 7 | `data:read`; operator for curation |
| `/ask`, `/investigations`, `/mcp` | 8 | `ask:create` (analyst) plus quota; MCP uses an API key with the `mcp` scope |
| `/watchlists`, `/alerts` | 9 | Read `workspace:read` (viewer); write `workspace:write` (analyst) |
