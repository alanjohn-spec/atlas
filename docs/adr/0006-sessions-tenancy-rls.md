# ADR-0006: Server-side sessions, CSRF, and tenancy enforced twice (repository + RLS)

- Status: Accepted, 2026-10-02

## Decision: sessions
- After a successful sign-in the API creates a `sessions` row keyed by
  SHA-256(token) and sets cookie `atlas_session` = token: HttpOnly, Secure,
  SameSite=Lax, Path=/, 14-day sliding expiry. Tokens never touch localStorage.
- **CSRF:** signed double-submit. A non-HttpOnly cookie `atlas_csrf` carries
  HMAC-SHA256(secret, session_token); state-changing cookie-authenticated requests
  must send it back in `X-CSRF-Token`. API-key requests are exempt (no ambient
  credentials).
- **OIDC:** authorization code + PKCE (S256) + nonce. State, verifier and nonce live
  server-side in `auth_flows` (single use, 10-minute expiry). The ID token is
  validated with Google's JWKS: signature (RS256), `iss`, `aud`, `exp`, `iat`,
  `nonce`, `email_verified`. Only `sub`, email, name and picture are stored.
  Google is one `AuthProvider` implementation; others plug in beside it.

## Decision: tenancy
- Org-scoped repositories take a `TenantContext` argument — missing it is a type
  error.
- Every transaction sets `app.org_id`/`app.user_id` via `set_config(..., true)`.
- RLS is ENABLED on org-scoped tables; the app connects as `atlas_app` (not owner,
  no BYPASSRLS), so policies apply even if a repository forgets a WHERE. RLS is
  deliberately not FORCED: FORCE would also bind the owner role, which would break
  the narrow SECURITY DEFINER lookups below on hosts where the owner is not a
  superuser (Cloud SQL). The owner role is never used by the running app.
- Pre-tenant lookups (API key by hash; invitations by email at sign-in) go through
  `SECURITY DEFINER` SQL functions returning the minimum columns, owned by the
  migration role, with `search_path` pinned.
- Tests prove isolation at both layers: through every endpoint group, and directly
  at SQL level with a WHERE-less query under org B's context.

## Consequences
Two layers to maintain, but a bug in either is caught by the other, and the tests
make that claim checkable.
