# Security review (Slice 9)

Reviewed on 2026-10-03 against the running system and the code. Each line says how it is
enforced and where it is tested. Open items are at the end; none blocks the private beta, two
must be done before production.

## Identity and sessions

| Control | How | Evidence |
|---|---|---|
| Sign-in only through Google OIDC (code flow, PKCE S256, nonce, JWKS validation) | `accounts/providers/google.py` | `tests/unit/test_google_oidc.py` |
| Private beta allowlist | `ATLAS_ALLOWLIST`; others land on Request access and nothing is created | `test_accounts.py` |
| Dev login only when `ATLAS_ENV=local` | Settings refuse it otherwise | `test_settings.py` |
| Sessions are server-side, keyed by the SHA-256 of the cookie token | `accounts/sessions.py` | `test_accounts.py` |
| Cookies HttpOnly, SameSite=Lax, Secure whenever not local http | `routers/auth.py` | `test_accounts.py` (flags asserted; local http drops only Secure) |
| CSRF: signed double-submit on every unsafe request with a session | `deps.py` | `test_accounts.py` |
| Sign-in rate limit per address (Google start and callback, dev login) | `auth_rate_limit_per_minute` | `test_sign_in_is_rate_limited_per_address` (added in this review: it was untested) |

## Tenancy and authorization

| Control | How | Evidence |
|---|---|---|
| One policy module; every route declares exactly one access marker | `accounts/policy.py`, `deps.py` | `tests/gates/test_route_access.py` |
| Every role tried against every route | `tests/route_matrix.py` | `test_permission_matrix.py` (all routes, incl. Slice 6–9) |
| Row-level security on every organization table, twice (TenantContext + Postgres RLS); the app role has no BYPASSRLS | migrations 0001, 0009, 0011 | `test_tenant_isolation.py`; investigations, watchlists and notifications isolation in `test_golden.py`, `test_watchlists.py` |
| The worker spans organizations only where it must (alert evaluation) | per-table worker policies, 0011 | `test_watchlists.py` |
| API keys: hashed at rest, shown once, reach data only (`org:read`, `data:read`), gated by plan (`api_access` / `mcp_access`) | `accounts/api_keys.py`, `deps.py` | `test_accounts.py`, `test_golden.py` (MCP refused on Free) |
| API keys rate-limited (120/min) and metered | `deps.py`, migration 0012 | `test_ask_and_api_keys_are_rate_limited` |
| Platform administration only for operators (`ATLAS_OPERATORS`), never an org role | ADR-0007 | permission matrix (operator cases) |

## Data, licensing and exports

| Control | How | Evidence |
|---|---|---|
| Only licence-complete or DEMO data reaches customers; DEMO can be switched off everywhere | `datasets_visible` / `sources_visible`, migration 0010 | `test_pipelines.py`, `test_demo_data_leaves_every_read_path_when_switched_off` |
| Personal-use data (world indices) reaches only an operator's own browser session: `atlas.personal_data` is set in `deps._resolve` for operator sessions, never for API keys or MCP; licence display stays false | migration 0013, `deps.py` | `tests/integration/test_markets.py` (member 403/404, operator's own API key 403/404, scan and signals exclude it) |
| Raw values export only where the licence allows redistribution; exports audited and metered | `exports.py` | `test_exports_follow_the_plan_and_the_licence` |
| No user-supplied SQL or URLs anywhere (tools, MCP, Ask): typed arguments only | `ai/tools.py`, `routers/mcp.py` | MCP test refuses an unknown `run_sql` tool |
| SQL is parameterized; string-built SQL is linted (ruff S608) | `text()` with binds | lint gate |

## Ask, MCP and the model provider

| Control | How | Evidence |
|---|---|---|
| No model key used without approval; the Claude provider is inert unless configured | Settings refuse `ai_provider=claude` without key and models | `test_ai.py` |
| Retrieved text is delimited as data; instruction-like text is refused in answers; only the first sentence of retrieved headlines is repeated | `ai/claude.py`, `ai/validate.py`, `ai/provider.py` | golden case a10, `test_ai.py` |
| Every number grounded, every fact cited, wording within its class | `ai/validate.py` | golden set, 36/36 |
| Quotas (plan) and a per-minute limit per person or key | `ai/investigate.py` | `test_ask_and_api_keys_are_rate_limited` |

## Web

| Control | How | Evidence |
|---|---|---|
| Security headers: CSP, X-Frame-Options DENY, nosniff, Referrer-Policy, Permissions-Policy (web); `default-src 'none'` on the API | `next.config`, `middleware.py` | checked with `curl -I` on 2026-10-03 |
| No HTML from data is rendered as HTML (React escaping); the one `dangerouslySetInnerHTML` is the static theme script | `app/layout.tsx` | code search |

## Dependencies and secrets

| Check | Result (2026-10-03) |
|---|---|
| `npm audit --omit=dev` (web) | 0 vulnerabilities |
| `pip-audit` (Python environment) | setuptools 82.0.0 had PYSEC-2026-3447: upgraded to 83, build requirement raised to `setuptools>=83`; now no known vulnerabilities |
| Secrets | `.env` is git-ignored and never committed (`git log -- .env` is empty); the API key is never written into stored artifacts (EIA test) |

## Open items

1. **Google client secret**: rotate before production (it was pasted into a chat during setup). **EIA API key: the product owner chose on 2026-10-03 to keep it** (low risk: a free, rate-limited key for public-domain data); rotate if it is ever misused.
2. **Nonce-based CSP**: production still allows `'unsafe-inline'` scripts for the theme script and Next.js bootstrap; move to nonces. Before production.
3. Email alerts need a sender (Q2); until then alerts are in-app only, so no email-specific risks exist yet.
4. Production hosting (Q3): TLS, managed Postgres backups off this machine, and secret storage depend on it. The restore test (`make restore-test`) runs against the local database today.
