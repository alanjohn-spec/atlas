# Architecture audit and architecture

## 1. Audit (Part 9, first task)

**State on 2026-10-02: greenfield.** `~/Downloads/atlas` did not exist before
this date. There is no existing UI, database or dependency set to inherit, and
the repo has no git remote.

Local toolchain checked: Docker 29.8 with the daemon running, so the
`postgis/postgis` image is used for local and test databases. Also present:
Python 3.11 and 3.13 (the project pins 3.11+), Node 25 with npm 11, and `gh`.
`uv` is not installed, so a plain `venv` plus `pip` is used.

What carries over from the author's other work, as conventions only (no code):
the Foundry engineering standard (`~/Downloads/foundry`). It is applied where it
adds value:

| Foundry principle | How it lands in ATLAS |
|---|---|
| Structured artifacts, not prose | Pydantic v2 models at every boundary: API schemas, adapter canonical rows, dataset YAML configs, entitlements, LLM tool I/O. A dict crossing a module edge is a defect. |
| 100% traceability | Every rendered number traces to an observation, then its raw record, pipeline run and source URL (Part 1, non-negotiable 2). |
| Deterministic coverage gates | `tests/gates/` walks registries and fails on incoherence: every route declares a permission, every dataset has a complete licence record, every causal edge has evidence, every metric has a definition. |
| Determinism over LLM judgement | Signal explanations and "Moves with" wording come from templates and `phrase_for`. The LLM only plans and explains from a validated bundle. |
| Offline eval, out of the live path | Unit tests are offline and fast. Integration tests use a throwaway PostGIS ([ADR-0005](adr/0005-testing-tiers.md)). No live LLM or network in any test. |
| No vendor SDK in product code | Google OIDC, the LLM provider, S3 storage and email sit behind interfaces in `atlas_core/*/providers`. |
| Strict typing and lint | mypy `strict` including tests; ruff with a broad ruleset at line length 100; `tsc` strict plus ESLint for web. |

What is deliberately not taken from Foundry: its orchestrator and CLI, which make
their own pay-per-token LLM calls, and its AGPL licence header. ATLAS is
proprietary.

## 2. System shape

A modular monolith with a separate worker process ([ADR-0002](adr/0002-orchestration.md)).

```
            browser
               │  same-origin (/api/* proxied by Next.js)
        ┌──────▼───────┐
        │  apps/web    │  Next.js App Router, Tailwind, tokens
        └──────┬───────┘
               │ HTTP
        ┌──────▼───────┐        ┌──────────────┐
        │  apps/api    │        │  worker      │  pipeline runs, scheduler,
        │  FastAPI     │        │  (Slice 2)   │  derive, alert evaluation
        │  REST + MCP  │        └──────┬───────┘
        └──────┬───────┘               │
               │   both import only atlas_core services
        ┌──────▼───────────────────────▼───────┐
        │  packages/atlas_core                 │
        │  accounts  entitlements  ontology    │
        │  metrics observations pipelines ...  │
        └──────┬───────────────────────┬───────┘
               │                       │
        PostgreSQL 16 + PostGIS    S3 / MinIO (raw artifacts, exports)
```

### Module rules

- `atlas_core` has no FastAPI, Starlette or Next imports. It may use SQLAlchemy,
  Pydantic, httpx and the analytics stack.
- `apps/api` is a thin adapter: it parses the request, builds a `TenantContext`,
  calls a service and serialises the response. It holds no query logic. MCP and
  REST call the same services (Part 7).
- Each domain module exposes `service.py` (the public API), `models.py` (tables),
  `schemas.py` (Pydantic) and `repository.py` (queries). Other modules import
  only `service` and `schemas`.
- `experiments/` is never imported by product code. A gate test enforces this.

## 3. Tenancy model

There are two kinds of data (Part 3):

- **Global:** entities, metrics, series, observations, signals, evidence,
  licences. No `org_id`, readable by every authenticated principal, subject to
  licence entitlements.
- **Organization-scoped:** memberships, invitations, subscriptions, API keys,
  usage, audit log, and later watchlists, alerts, investigations and saved views.
  Each row has `org_id`.

Enforcement happens twice ([ADR-0006](adr/0006-sessions-tenancy-rls.md)):

1. **Repository layer.** Every org-scoped repository function takes a
   `TenantContext` (org_id, user_id, role) as a required argument. mypy makes
   omitting it a type error.
2. **PostgreSQL RLS.** The app connects as `atlas_app`, which neither owns the
   tables nor bypasses RLS. Each transaction sets `app.org_id` and `app.user_id`
   with `set_config(..., true)` (transaction-local). Policies compare `org_id`
   against them, so a query with a missing `WHERE` still returns only the
   current organization's rows.

A small number of lookups have to happen before an organization is known: API
key resolution, and pending invitations for an email at sign-in. These go
through narrow `SECURITY DEFINER` functions that return the minimum needed, not
through a role that bypasses RLS.

Global data has its own guard: the API's database role can only read it. Writes come
from the `atlas_worker` role used by pipelines and seeders
([ADR-0008](adr/0008-worker-role-for-global-data.md)).

## 4. Identity and roles

- **Organization roles:** `owner`, `admin`, `analyst`, `viewer`. All checks live
  in `atlas_core/accounts/policy.py` as a `Permission → roles` table. Endpoints
  declare their permission with a dependency, and a gate test fails if any route
  declares none.
- **Platform operator:** pipelines, licences and sources are global, so an org
  admin can't control them. ATLAS staff who operate the data are flagged with
  `users.is_operator`, set from the `ATLAS_OPERATORS` config. The Admin area
  (pipelines, runs, quarantine, licences) requires operator status
  ([ADR-0007](adr/0007-platform-operator.md)).

## 5. Request lifecycle (API)

1. Security-headers and request-ID middleware.
2. Authentication: a session cookie (web) or `Authorization: Bearer atlas_…`
   (API key). Each yields a `Principal`.
3. CSRF check for cookie-authenticated, state-changing requests: an
   `X-CSRF-Token` header must equal an HMAC of the session.
4. Permission dependency: role → permission → allow or a 403 in the standard
   error shape.
5. The DB session opens a transaction, sets the RLS context and calls the
   service.
6. Entitlement and usage metering happen inside the service, in the same
   transaction.

## 6. Configuration

Configuration is twelve-factor: `pydantic-settings` reads the environment,
documented in `.env.example`. The app refuses to start if:

- `ATLAS_DEV_LOGIN=true` and `ATLAS_ENV` is not `local`, or
- `ATLAS_ENV` is not `local` and the session secret is the dev default or shorter
  than 32 bytes, or
- Google sign-in is enabled with no client ID or secret.
