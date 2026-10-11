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
| `GET /entities/{id}/ownership` | `data:read` | Owners of an asset and assets of an owner (GEM ownership tracker): effective share through the chain (percent, or null when GEM records it as unknown), whether held directly, and the chain. Largest share first; both ends read through `sources_visible` |
| `GET /entities/{id}/nearby?radius_km=&type=` | `data:read` | Radius on the spheroid, measured to each item's real shape; at most 1,000 km |
| `GET /entities/{id}/within?type=` | `data:read` | Areas only: hierarchy members, plus points inside and lines crossing |
| `GET /map/layers` | `data:read` | Map-layer types with counts and a DEMO flag |
| `GET /map/countries?measure=&years=&year=` | `data:read` | A country data layer for the map: one value per country with the years compared. Measures: data_series, diesel_pass_through, via_hormuz, via_malacca, via_bab_el_mandeb, via_suez, via_cape (route exposure, operator-only), population, population_change, population_growth, net_migration_rate, crude_production_change, crude_imports_change, crude_exports_change, refinery_intake_change. Changes are over `years` (1, 3, 5, 10, 20, 40) ending at `year` (each country's latest if unset); oil uses calendar-year totals of complete years, JODI first. |
| `GET /routes/sea?from=&to=&closed=&vessel=` | `data:read` | Sea route between two place entities (ports): distance (nautical miles), days at sea at the vessel's assumed speed, and the chokepoints passed in voyage order. With `closed` chokepoint ids (up to 6): whether the route is affected, the detour and added distance and days, or `rerouted: null` when no sea route avoids them. `vessel`: vlcc (default; no Panama, no laden Suez), suezmax, aframax, product_tanker, lng_carrier. Places are read through `sources_visible`, so PortWatch ports and chokepoints route for operators only. |
| `GET /routes/chokepoints` | `data:read` | The chokepoints `/routes/sea` can close (visible ones only, west to east), with positions. Empty for anyone who cannot see the PortWatch chokepoints. |
| `GET /map/tiles/{layer}/{z}/{x}/{y}.mvt` | `data:read` | `countries` and `states` (basemap) or any map-layer type; ETag plus 304 |
| `GET /commodities` | `data:read` | Taxonomy with parent keys |
| `GET /metrics` | `data:read` | Metric definitions |
| `GET /units/convert?value=&from=&to=&commodity=` | `data:read` | Flags approximate factors and cites every factor used |

## Slice 2

| Method and path | Permission | Notes |
|---|---|---|
| `GET /datasets` | `data:read` | Data health: status (Fresh, Late, Stale, Failed, Not loaded yet), coverage, cadence, last update, licence, methodology. Visible datasets only. |
| `GET /series?entity_id=&metric=` | `data:read` | Visible series with their latest value |
| `GET /series/{id}/observations?from=&to=&as_of=` | `data:read` | `as_of` gives values as they were known then. A hidden dataset returns 404 with a licence message. |
| `GET /series/{id}/observations/{period}/lineage` | `data:read` | The full source trail for one value |
| `GET /series/{id}` | `data:read` | One series with its latest value and source |
| `GET /compare?ids=…&from=&to=&reference=` | `data:read` | Compare: up to 6 series rebased to 100 at a common start (the latest first date among them in the window); each point carries its stored value and its index; a zero or negative base is refused with the reason. `co_movement`: how each series moved with the reference (first unless named) over the same window: same-week (or month) correlation with 95% interval, average % move per +10% of the reference, and its average move in the reference's top and bottom 10% periods; at least 30 overlapping periods, STATISTICAL wording. Reads through `series_data`, so visibility matches the series page (a hidden series is a 404). |
| `GET /series/{id}/related?limit=` | `data:read` | "Moves with": discovered statistical relationships with wording-policy sentences (`phrase_for`), timing, strength, evidence and caveat. Both series must be customer-visible; the same thing from another source is left out. |
| `GET /series/{id}/markets` | operator | World markets: the 5 equity markets whose same-week (or same-month) changes moved most with the series and the 5 that moved least, with r, Spearman, 95% interval on the effective sample, and wording-policy sentences (`atlas-market-sensitivity-v0.1`). Personal-use data (migration 0013): an operator's own session only. |
| `GET /series/{id}/export` | `data:read` + plan `exports` | CSV with source, attribution and licence on every row. Refused (`403 licence_restricted`) when the licence does not allow redistribution (JODI, PPAC). Audited (`data.exported`) and metered. |
| `GET /admin/pipelines` | operator | Every dataset, including hidden ones, with `visible_to_customers` |
| `POST /admin/pipelines/{id}/runs` | operator | Queues a job (202); 409 if one is already pending; audited |
| `GET /admin/pipelines/{id}/runs`, `GET /admin/runs/{id}` | operator | Runs; stages, quality, artifacts |
| `GET /admin/quarantine`, `GET /admin/licences` | operator | |

## Slice 5

| Method and path | Permission | Notes |
|---|---|---|
| `GET /signals?region=both\|us\|in&commodity=all\|crude\|products\|gas&range=7d\|30d\|90d\|1y&limit=` | `data:read` | Ranked by severity × metric importance × recency × confidence; latest signal per series; related signals grouped into clusters |
| `GET /impact/scenario?closed=&closure=&brent=&observed_loss=&months=&start=&place=&release=&outage=&outage_share=&pipeline=&opec_cut=&refinery=&hurricane=&export_ban=` | `data:read` | A chokepoint closure (`hormuz`, `bab_el_mandeb`, `malacca`, `suez`; the last two from routed flows, 422 until `atlas routes exposure` has run) propagated through the published, cited edges: oil lost, world crude price, India retail diesel (gated), India's diesel export duty in force (PPAC, the export gate) and Kerala exposures, each a 10th-90th percentile range from 2,000 draws, with the edges and evidence used. `closure` 0-1; `start` a month (YYYY-MM-01) whose Brent average and OPEC spare capacity the scenario starts from; `brent` a starting price instead (latest real EIA Brent and spare if neither is set, never DEMO); spare capacity outside a closed strait offsets the loss; a shock instead of or beside a closure (`closed` may be empty): `outage` (a country from `producers`) with `outage_share`, `pipeline` (an oil pipeline from `pipelines`), `opec_cut` (million b/d announced), `field` (an oil field from `fields`, GEM: its output is lost, and listed owners' crude sales), `lng_terminal` (an export terminal from `lng_terminals`, GEM: 87-100% of its capacity is lost, moving the gas and fertiliser steps), `refinery` (from `refineries`), `hurricane` (a region from `hurricanes`), `export_ban` (a country from `exporters`) (JODI, or a cited yearly total where JODI has none; its explanation names the country's recorded past bans); each is its own physical step, product shocks with an unsized product-price step; `release` (`us_spr`, `india_spr`, repeatable) releases strategic reserves after spare capacity, one step each: the US SPR at 0.8-1.3 million b/d (EIA's fastest sustained weekly draws) from 13 days after the decision, capped by its latest EIA stock; India's caverns 5.03-5.33 Mt, assumed full and drawn evenly over the closure (an upper bound); ignored in a replay, whose observed loss already includes any release; drawn-down stocks add a fitted (not cited) price effect when EIA stock data is loaded, shown as its own step; `observed_loss` replays a past event with the loss that happened. 422 for closures the engine has no supply model for. `everywhere` (when routed flows are visible): ranked importers cut off and delayed, who pays most, exporters stranded and exporters who gain. `companies`: fuel-heavy transport companies (SEC filings) ranked by the extra fuel bill a month at the scenario's Brent range, with crude's share of each fuel's price; `places`: the countries and states `place` accepts; `place` (an entity id) adds Event -> one place: a templated verdict, its routed crude and LNG flows cut off or detoured (a state uses its country's), the engine's steps for it, and every curated path from the closed chokepoint to its own factors; for any US or Indian state, `place.fuel`: its fuel users (SEDS sectors, or PPAC petrol, diesel and other) with barrels a year, share and the extra crude cost a month at the scenario's price range; for a country, `place.fuel` is the consumer template (UN energy statistics: households, cars, road freight, aviation, farming, fishing, power plants, petrochemicals, and diesel not split by sector). `places` now lists every country in the template and every US and Indian state. `places` include companies (kind `company`); with a company `place`, `place.company` gives its fuel bill and owned pipelines in stranded countries (bypasses marked); `place.pump` (a country, or a state's country): its measured diesel pass-through over 2020-22 (`pass_through`, `reading` held / partly passed / passed in full, the diesel and Brent prices at both ends) and `pump_cents_litre` for the scenario; `group` (with a country `place`) picks one consumer group, returned as `place.group`. `ranking`: the scoring stage, every endpoint reached (kind country, group, state or company; side loses or gains) with `usd_m_month`, `burden_pct` of a month of its `yardstick` (GDP or revenue), `channel`, `physical`, `lag_days` and `confidence`. `energy` (phase D): refiners, producers and India's oil marketing companies (`edge` india-gate-to-omcs: the crude rise a held pump price leaves with them; a step `india_omcs` sits beside the India gate), each hit with `side`, `channel`, `usd_m_month` (None when listed but not sized), `share_of_revenue`, `sized` (how), `edge`, `evidence` (its 10-K) and for an outage the owner's `refineries` stopped and `runs_bpd`; `outage_owned_share`: of the runs a refinery shock stops, the share whose owner ATLAS lists. A company `place.company` adds `energy` (its hit) and `refineries` (the map refineries it owns, with share and whether the scenario stops them). a step `tanker_demand` (stage physical, place World: tonne-days at sea against normal for the routed crude, operator only, with a direction check on tanker owners' shares) when a chokepoint is closed; a step `lng_gas_price` (stage market, place World) gives the gas price change where LNG sets it (TTF and JKM, %), followed by `nitrogen_fertiliser_price` (0.7-0.9 of it, gas's share of ammonia's cost) when LNG is kept in and the Energy Institute market data is visible (operator only); `lng` (same visibility): LNG trapped (Mt a year) of the LNG ATLAS routes, importers cut off and delayed, exporters stranded (flows under 0.5 Mt a year not listed), and observed 2026 gas facts (TTF move, EU storage against a year earlier); no gas price is modelled. |
| `GET /impact/entities/{entity_id}` | `data:read` | Place -> upstream: the curated causal factors tied to a map entity (by its own link, or a country by country code), the chains that lead to them (chokepoints and events first, up to 6 links) and from them. Empty for a place with none or one you cannot see. |
| `GET /impact/replays` | `data:read` | The closure engine on past events (Abqaiq 2019, the 2026 Hormuz closure, the 2023-24 Red Sea diversion; Russia 2022 listed as out of scope), each with the observed input (and the observed OECD stock draw), Brent before and after (EIA spot), the predicted 10th-90th range and a verdict (inside, above, below, not replayed) with the reason. |
| `GET /impact/graph` | `data:read` | Curated factors and published (evidenced) edges with class, sign, lag, wording, evidence and last quote check |
| `GET /impact/nodes/{id}/chains?direction=downstream\|upstream&depth=` | `data:read` | Ordered chains, depth ≤ 3, cycle-protected |
| `GET /series/{id}/impact` | `data:read` | The series' factors, what it may affect and what may drive it |
| `GET /admin/relationship-candidates?status=` | operator | Statistical candidates for curation |
| `POST /admin/relationship-candidates/{id}/decision` | operator | `accepted_for_curation` or `rejected`, with a note; never creates an edge; audited |
| `GET /admin/news-watches` | operator | GDELT news watches: each watch's daily conflict mentions (and share per 1,000 of all news) for the last 42 counted days, the spikes found (pending first) with their links, and the method |
| `POST /admin/news-alerts/{id}/decision` | operator | `confirmed` (optional title) or `dismissed`, with a note; final (409 if decided); audited. A confirmed spike is written as an event by the worker (each minute) or the next `atlas news sync` / `atlas news publish` (the API never writes events) |
| `GET /signals?…&entity_id=` | `data:read` | The same feed limited to one entity and everything inside it |
| `GET /signals/export?region=&commodity=&range=` | `data:read` + plan `exports` | The feed as CSV; only signals whose licence allows derived use. Audited (`signals.exported`) and metered. |
| `GET /signals/{id}` | `data:read` | Calculation, baseline, window, params, history for the chart, earlier versions; provenance of this signal's own dataset only |
| `GET /events?region=&range=` | `data:read` | |

## Later slices (groups reserved now so names don't drift)

| Group | Slice | Permission |
|---|---|---|
| `/admin/users` | 9 | operator |
| `/relationships`, `/impact`, `/admin/relationship-candidates` | 7 | `data:read`; operator for curation |
| `/ask`, `/investigations`, `/mcp` | 8 | `ask:create` (analyst) plus quota; MCP uses an API key with the `mcp` scope |
| `/watchlists`, `/alerts` | 9 | Read `workspace:read` (viewer); write `workspace:write` (analyst) |

## Ask, investigations and MCP (Slice 8)

| Endpoint | Access | Notes |
|---|---|---|
| `POST /ask` | `data:read` | Answer one question; returns the saved investigation (answer segments, numbered citations, tools, evidence, validation, corrections). Counts against `ai_questions_per_month`. |
| `POST /ask/stream` | `data:read` | The same as server-sent events: `stage`, `tool`, then `answer` (or `error`). |
| `GET /investigations?saved=&limit=` · `GET /investigations/{id}` · `PATCH /investigations/{id}` | `data:read` | The organization's questions (row-level security); save with a title. |
| `POST /mcp` | `data:read` via API key + plan `mcp_access` | JSON-RPC 2.0: `initialize`, `tools/list`, `tools/call` (the read-only tools and `ask`), `ping`. Results carry as_of, sources, licence attribution, evidence ids, is_demo and relationship wording. |

