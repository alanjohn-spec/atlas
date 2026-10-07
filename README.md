# ATLAS

An energy causation map: it follows a disruption (a closed strait, a refinery
outage, an OPEC+ cut) through the physical network to crude and fuel prices, and on
to the countries, states, companies and households that pay. Underneath is the
original commodity-intelligence app: what changed in oil, gas and refined products,
why it might have changed, and what it may affect. Every number is traceable to its
source, every size is a range, and every link says how strong its evidence is.

Screens, in the order of the flow: Overview, Changes, Map, Why, What if, Compare,
Ask, Watchlists.

- Start here (state, how to run, history): [docs/HANDOFF.md](docs/HANDOFF.md)
- What is built against the client's proposal: [docs/PROPOSAL_STATUS.md](docs/PROPOSAL_STATUS.md)
- What is left, step by step: [docs/COMPLETION_PLAN.md](docs/COMPLETION_PLAN.md)
- Detailed log with numbers: [docs/CAUSATION_PLAN.md](docs/CAUSATION_PLAN.md)
- Product contract: [docs/PRODUCT.md](docs/PRODUCT.md)
- Build contract: [docs/ENGINEERING_SPEC.md](docs/ENGINEERING_SPEC.md)
- The original slices (0-9): [docs/SLICE_PLAN.md](docs/SLICE_PLAN.md)
- Architecture and decisions: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/adr/](docs/adr/)
- Open questions for the product owner: [docs/QUESTIONS.md](docs/QUESTIONS.md)
- Quality records: [performance](docs/PERFORMANCE.md), [security review](docs/SECURITY_REVIEW.md), [Gate B validation](docs/validation/feasibility.md)

## Run it locally

You need Docker, Python 3.11 and Node 20.9 or newer.

1. `make setup` creates `.venv`, installs the API and web dependencies, and
   copies `.env.example` to `.env`.
2. `make migrate` starts PostGIS on `localhost:5434` and applies the migrations.
3. `make seed-demo` loads reference data, Natural Earth boundaries (downloaded once to
   `.cache/atlas`) and the labelled DEMO facilities. It runs as the `atlas_worker` role.
4. `make api` serves the API on `http://localhost:8100`.
5. `make web`, in a second terminal, serves the app on
   `http://localhost:3100`. The app proxies `/api/*` to the API.
6. `make worker`, in a third terminal, runs the schedule: dataset syncs, watchlist alerts, the
   weekly evidence check, monthly route exposure, PortWatch events, the daily GDELT news
   count, and publishing news spikes the operator confirmed (checked every minute).
7. Open `http://localhost:3100`. With `ATLAS_DEV_LOGIN=true` (local only),
   sign in with any allowlisted email. Until Google sign-in is configured,
   that is how you get in.

Data pipelines (run as `atlas_worker`):

```
.venv/bin/atlas pipeline list
.venv/bin/atlas pipeline run demo_us_weekly            # one incremental run now
.venv/bin/atlas pipeline run demo_us_weekly --dry-run  # what would change, writes nothing
.venv/bin/atlas pipeline backfill <id> --from 2015-01-01
.venv/bin/atlas worker                                 # queued jobs, schedules, alerts, daily relationships
.venv/bin/atlas seed facilities                        # real refineries and hubs (Wikidata locations)
.venv/bin/atlas seed causal                            # the curated causal rule set
.venv/bin/atlas causal verify                          # re-check every cited quote at its URL
.venv/bin/atlas analyze relationships                  # rescan "Moves with" (also daily in the worker)
.venv/bin/atlas analyze feasibility                    # regenerate docs/validation/feasibility.md
.venv/bin/atlas alerts evaluate                        # evaluate watchlist alerts now
```

Live sources need `ATLAS_EIA_API_KEY` (free, from eia.gov). `ATLAS_SHOW_DEMO` controls whether
DEMO data is visible (default: only in local development). Ask runs on an offline provider;
`ATLAS_AI_PROVIDER=claude` needs an approved key and model names. `make restore-test` backs up the
database, restores it into a scratch database and verifies the copy.

`make check` runs the definition-of-done gate: lint, type checks, all three
test tiers, and the web build. `make test-unit` runs only the offline tier.

| Port | Service |
|---|---|
| 3100 | Web (Next.js) |
| 8100 | API (FastAPI); OpenAPI docs at `/api/v1/docs` locally |
| 5434 | PostgreSQL 16 + PostGIS |

## Google Cloud setup (Google sign-in)

1. In the [Google Cloud console](https://console.cloud.google.com/), create a
   project (or pick one), then open **APIs & Services → OAuth consent screen**.
   Choose **External** and fill in the app name (ATLAS), support email and
   developer email. Add the scopes `openid`, `email` and `profile`. While the
   app is in **Testing**, add each beta tester under **Test users**.
2. Go to **APIs & Services → Credentials → Create credentials → OAuth client
   ID**. Choose **Web application** and add these **Authorized redirect URIs**:
   - Local: `http://localhost:3100/api/v1/auth/google/callback`
   - Staging: `https://<staging-host>/api/v1/auth/google/callback`
   - Production: `https://<production-host>/api/v1/auth/google/callback`

   No JavaScript origins are needed, because the backend runs the whole flow.
3. Copy the client ID and secret into `.env`:
   ```
   ATLAS_GOOGLE_CLIENT_ID=....apps.googleusercontent.com
   ATLAS_GOOGLE_CLIENT_SECRET=...
   ```
   Restart the API. The sign-in page now shows **Continue with Google**.
4. Outside local, set `ATLAS_ENV=staging` or `production`, set a unique
   `ATLAS_SESSION_SECRET` of at least 32 characters, and set
   `ATLAS_DEV_LOGIN=false`. The API refuses to start if dev-login is on
   anywhere but local.

Only verified Google emails are accepted. ATLAS stores the Google account ID,
email, name and picture, and nothing else.

## Who can get in

- `ATLAS_ALLOWLIST` lists the emails or `@domains` that may create an account
  during the private beta.
- Anyone an admin invites from **Team** can also join, even if they are not on
  the allowlist.
- `ATLAS_OPERATORS` lists the ATLAS staff who may run pipelines and edit
  licence records ([ADR-0007](docs/adr/0007-platform-operator.md)). They need
  the separate Admin area, which arrives with Slice 2.

## Repository layout

```
apps/api/            FastAPI app (REST now, MCP in Slice 8) and Alembic migrations
apps/web/            Next.js app
packages/atlas_core/ Domain modules, with no web-framework imports
tests/               unit/ (offline), gates/ (coverage gates), integration/ (PostGIS)
docs/                Spec, architecture, ADRs, design brief, runbooks, validation
infra/               Docker and database bootstrap
```

## Licence

Proprietary. © 2026 Alan John. All rights reserved.

## Sharing the running app (temporary link)

`scripts/share.sh` opens a Cloudflare quick tunnel (`https://….trycloudflare.com`) to a
separate, locked-down copy of ATLAS on ports 8101/3101: `ATLAS_ENV=staging`, developer login
off, Secure cookies, a fresh session secret, Google sign-in for the allowlist only. Add the
printed redirect URI to the Google OAuth client (the quick-tunnel URL changes each run).
Requires `brew install cloudflared`. Ctrl-C stops it.
