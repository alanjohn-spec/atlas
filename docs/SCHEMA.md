# Schema

PostgreSQL 16 with PostGIS, managed by Alembic (`apps/api/migrations`). This file
is the reference for every table, grouped as in Part 4. **Status** says which
slice creates each one. Update this file in the same commit as the migration that
changes it.

Conventions:
- Primary keys are `uuid` (`gen_random_uuid()`), except append-only, high-volume
  logs (`bigint` identity).
- Every timestamp is `timestamptz`.
- Organization-scoped tables carry `org_id uuid not null`, have RLS enabled (not forced, see ADR-0006), and have a policy on `app.org_id`.
- Enumerations that are product vocabulary (roles, relationship classes, price
  types) are `text` with a `CHECK`. Enumerations that are domain data (entity
  types, metrics, commodities) are rows, never enums (Part 4).

## Accounts — Slice 0

| Table | Key columns | Notes |
|---|---|---|
| `users` | id, auth_provider, auth_subject, email, name, avatar_url, is_operator, created_at, last_login_at, deleted_at | Unique on (auth_provider, auth_subject). Stores only the provider sub, email, name and avatar (Part 3). Global, no RLS: users are reachable only by joining memberships. |
| `organizations` | id, name, primary_domain, auto_join_domain (default false), created_at | RLS: visible when it is the current org or the current user is a member. |
| `memberships` | id, org_id, user_id, role, created_at | Role is owner, admin, analyst or viewer. Unique on (org_id, user_id). RLS: current org, or the current user's own rows. |
| `invitations` | id, org_id, email, role, invited_by, created_at, expires_at, accepted_at, revoked_at | RLS on org. Read before an org is known only through `atlas_invitations_for_email()` (SECURITY DEFINER). |
| `plans` | id (text: free, team, enterprise), name, entitlements (jsonb), is_public | Global. Plans are data (Part 3). `entitlements` is validated by the Pydantic `PlanEntitlements` model on every read. |
| `subscriptions` | id, org_id, plan_id, status, provider, provider_ref, started_at, ended_at | RLS. Every org gets `free / active / provider = none` on creation. This is the seam where Stripe will plug in. |
| `usage_events` | id (bigint), org_id, user_id, api_key_id, kind, quantity, occurred_at, metadata | RLS. Append-only (UPDATE and DELETE revoked). Kinds: `ai_question`, `alert_delivery`, `export`, `api_call`, `mcp_call`. |
| `api_keys` | id, org_id, name, prefix, key_hash, scopes (text[]), created_by, created_at, last_used_at, revoked_at | RLS. `key_hash` is SHA-256 of a 256-bit random secret. The full key is shown once. Resolved by `atlas_resolve_api_key(hash)` (SECURITY DEFINER). |
| `audit_log` | id (bigint), org_id (nullable), actor_user_id, actor_api_key_id, action, target_type, target_id, metadata, ip, user_agent, occurred_at | Append-only, enforced by a trigger that raises on UPDATE or DELETE plus revoked privileges. RLS allows reading only the current org's rows. |
| `sessions` | id, token_hash, user_id, org_id, created_at, expires_at, last_seen_at, revoked_at, ip, user_agent | Keyed by the SHA-256 of a cookie token. No RLS: it is accessed only by token hash. `org_id` is the session's active organization. |
| `auth_flows` | state_hash, provider, code_verifier, nonce, redirect_after, created_at, expires_at | Server-side PKCE and nonce for an in-flight OIDC login. Single use, with a 10-minute expiry. |
| `rate_limit_counters` | key, window_start, count | Fixed-window counters in the database (Part 8: in-database first). |

## Licences, sources and ontology — Slice 1 (built, migration 0002)

All of these are global, with no `org_id`. `atlas_app` may only SELECT them;
`atlas_worker` writes them ([ADR-0008](adr/0008-worker-role-for-global-data.md)).

| Table or view | Key columns | Notes |
|---|---|---|
| `licence_records` | id, name, url, tier, commercial_use, display, derived_use, redistribution, attribution, reviewed_on, reviewer, notes | Loaded from `ontology/reference/sources.yaml`. Reviewer "engineering draft" means the product owner still has to confirm it; seeding removes records no longer in the YAML once nothing references them. |
| `licence_publishable` (view) | id | A record is complete when every field is answered and display is allowed |
| `data_sources` | id, name, publisher, homepage_url, licence_id, is_demo | |
| `sources_visible` (view) | all of `data_sources` | Demo sources, or sources with a publishable licence. Every read path joins this view. |
| `entity_types` | id, name, plural, geometry_kind, allowed_attributes, is_geography, map_layer, sort_order | These are rows, not an enum |
| `entities` | id, type_id, name, country_id, parent_id, geom (4326), geom_low (generated, simplified polygons), label_point, metadata, source_id, natural_key | Unique on (source_id, natural_key), so loaders are idempotent. GiST indexes on geom and geom_low, geography indexes on label_point (and on geom for points and lines), trigram index on name. |
| `entity_aliases` | entity_id, alias (citext), kind | Trigram-indexed; drives search |
| `entity_external_ids` | scheme, value, entity_id | ISO 3166-1/2, HASC, Wikidata, Natural Earth codes, commodity keys |
| `entity_hierarchy` | ancestor_id, descendant_id, depth | Closure table kept by a SECURITY DEFINER trigger, which also refuses cycles |
| `units` | id, name, dimension, symbol | |
| `unit_conversions` | from_unit, to_unit, factor, commodity_id, citation, approximate | Directed; inverses are derived in code. Commodity rows apply only when the caller names the commodity (or a grade of it). |
| `commodity_taxonomy` | entity_id, class, parent_commodity_id, canonical_unit | Commodities are entities |
| `metrics` | id, name, description, domain, kind, unit_id, frequency, aggregation, geography_level, methodology, good_direction, importance, commodity_id | |

`atlas_label_point(geometry)` gives a polygon's point-on-surface, a line's
midpoint, or a point itself.

## Datasets, series, observations and pipelines — Slice 2 (built, migration 0003)

| Table or view | Notes |
|---|---|
| `datasets` | One row per YAML config (id, source, licence, cadence, frequency, schedule, freshness, config SHA-256, enabled) |
| `datasets_visible` (view) | Enabled, and either demo or with a publishable licence. Every customer read of series and observations joins it. |
| `series` | One metric for one entity from one dataset (unique on dataset, source_key). Price series carry price_type, venue_or_benchmark, currency, contract_month and adjustment. |
| `observations` | Range-partitioned by year (1950–2040 plus a default partition). PK (series_id, period_start, revision). Keeps value and unit plus the original value and unit, `approximate`, `known_at`, `is_current`, `quality_status`, run, artifact and locator. BRIN on period_start; partial btree on current rows. |
| `observations_current` (view) | The latest vintage |
| `observations_as_of(series, ts)` | Point-in-time read |
| `pipeline_runs`, `pipeline_run_steps` | Run log: status, window, counts, code version, dataset config SHA-256 (migration 0004); one row per stage |
| `raw_artifacts`, `pipeline_run_artifacts` | Content-addressed (dataset, sha256) and immutable; which run saw which artifact |
| `quarantined_records` | Rows a run could not use, with the reason and the raw record |
| `quality_check_results` | Every check of every run |
| `pipeline_jobs` | Queue (ADR-0002 amendment) |

`atlas_app` may SELECT all of these and INSERT only into `pipeline_jobs`; `atlas_worker`
writes the rest. Events arrive with Slice 5.

## Intelligence — Slices 4 and 5 (built, migrations 0005 and 0006)

| Table | Notes |
|---|---|
| `series_relationships` | One row per scanned pair (statistical only): status, frequency, alignment, transformation, lag and lag profile, Pearson and Spearman, CI, n and effective n, p, lag-adjusted p, q, stability blocks, period, vintage as-of, pairs tested, method, params, code version |
| `signals` | Reproducible: values (current, previous, baseline, change, scores), severity, direction, confidence, basis (move or level), baseline definition, window, sample size, params, method, code version, headline, explanation, calculation, `data_known_at`. A partial unique index keeps one current row; `superseded_by` and `revision_note` keep the trail. |
| `signal_clusters` | Headline and rationale ("same place and commodity" or "historically related (statistical)") |
| `events` | Type, title, summary, dates, linked entity IDs, source (demo events are labelled) |

`relationships`, `causal_rule_sets` and `relationship_candidates` arrive with Slice 7.

## Evidence — Slice 6

`evidence`, `evidence_links` (polymorphic subject_type and subject_id).

## Workspace — Slices 8 and 9

`watchlists`, `watchlist_items`, `alert_rules`, `alert_events`, `investigations`,
`investigation_steps`, `saved_views`. All organization-scoped with RLS; cascade
behaviour is tested.

## Causation map — migrations 0013 to 0022 (built 2026-10-05/06; plan in CAUSATION_PLAN.md)

| Migration | Table or change | Notes |
|---|---|---|
| 0013 | `licence_records.personal_use`; `sources_visible` / `datasets_visible` | Personal-use licences are visible only to an operator browser session (`set_config('atlas.personal_data','on')`); customers, API keys and MCP never see them |
| 0014 | `causal_edges.edge_type`, `params` (jsonb); new node kinds | Typed edges (supplies, transits, stores, prices_into, gated_by, exposes, substitutes_for, grade_compatible); `params` are cited ranges, each naming its evidence |
| 0015, 0019, 0020 | `route_exposure` (country_id, commodity, side, passage, crude_kt, share, period, source_id) | Routed Comtrade flows by chokepoint, imports and exports, crude and LNG. Written by `atlas routes exposure`; read through `sources_visible` |
| 0016 | `atlas_label_point` | Handles multi-part lines |
| 0017, 0020 | `route_closures` (passage, commodity, crude_kt, rerouted_kt, blocked_kt, added_days, importers) | What closing each chokepoint does to the routed flows |
| 0018 | `entity_links` | Ownership (`owns`, share %): GEM pipeline owners (source `global_energy_monitor`), and since phase D refiners to the map refineries whose parent in EIA's Refinery Capacity Report they are (source `eia`, share = their EIA capacity at the plant) and India's oil marketing companies to their refineries by PPAC operator (source `ppac`); an energy company also takes the GEM pipeline holdings of the GEM owner ids in its `metadata.gem_entities` (source `global_energy_monitor`, path prefixed "GEM ownership (as ...)"). `metadata.marketing` / `metadata.revenue` carry an Indian company's petrol and diesel sales and its rupee revenue. Refiners' and producers' 10-K figures sit in the company entity's `metadata.refining` / `metadata.production`, each with its evidence id |
| 0022 | `route_closures.base_days` | Tonne-weighted normal voyage days of the flows through each chokepoint, and a `fleet` row (passage 'fleet') for every routed flow: the yardstick for a detour's extra tanker-days (freight pressure, completion plan E13) |
| 0021 | `news_watch_days` (watch_key, day, events, mentions, top_urls, files); `news_alerts` (watch, spell dates, peak, ratio, urls, status, title, note, event_id, decided_by/at) | GDELT news watches. The app role may only UPDATE a decision; the worker writes events |

## Database roles

| Role | Purpose |
|---|---|
| Owner (migration user) | Owns every table and runs Alembic. Never used by the running app. |
| `atlas_app` | The API login. No ownership and no `BYPASSRLS`. Has DML on tenant tables (UPDATE and DELETE on append-only tables are not granted) and SELECT only on global data. |
| `atlas_worker` | Pipelines and seeders. Writes global data; has no grants on tenant tables. |
