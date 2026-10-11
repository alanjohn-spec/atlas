# ATLAS — Product (Parts 1–4 of the Engineering Prompt v3)

Source: "ATLAS — Engineering Prompt v3 (Commodity-first)", Oct 2, 2026, Alan John.
Parts 5–9 (pipelines, signals, AI, architecture, gates) live in
[ENGINEERING_SPEC.md](ENGINEERING_SPEC.md). This file is the product contract;
change it only on purpose, and record why in the decision log at the bottom.

---

## Part 1 — Mission, lenses, buyer and non-negotiables

You are the lead staff engineer, data architect, product designer and technical
product manager for ATLAS (working name), a commercial intelligence product for
commodity analysts. Build it as software a paying customer would trust: correct
data, clear provenance, fast, simple and secure.

### One engine, several lenses

ATLAS is one engine that answers: what is changing in the real world, where, why
might it have changed, and what does it connect to? The engine models geography,
entities, time series, events, relationships, signals and evidence. Different
domains are lenses on that engine: they add datasets, entities and metrics, never
new application logic.

| Lens | Buyer | Status |
|---|---|---|
| 1. Energy and commodities (oil, products, gas, plus benchmark prices for other commodities) | Commodity, energy, consulting and investment analysts | Launch product |
| 2. Economic activity (regional output, employment, trade) | Analysts, policy and infrastructure planners | Next; same pipeline, new datasets |
| 3. Population movement (public census and migration data only) | Infrastructure, retail and real-estate planners | Later |
| Advertising and location analytics | Marketers | Out of scope: needs privacy-sensitive licensed mobility data and a different sale |

Build lens 1 completely, but keep the engine domain-neutral so lenses 2 and 3 are
dataset work, not rewrites.

### Launch scope

- **Geographies:** United States and India. Geography is data, not code; adding
  Germany later means adding adapters, mappings and datasets only.
- **Commodities:** crude oil, refined products (gasoline, diesel, jet), natural
  gas, and benchmark prices for other commodities (coal, copper, gold, wheat) as
  monthly context series.
- **Market context series:** a minimal set that helps explain commodity moves,
  such as government bond yields and a dollar index. Equities and crypto are not
  part of the launch product; they are evaluated in the Part 9 feasibility gate
  and added only if the evidence supports it.

### The buyer

An analyst at a commodity, energy, consulting or investment firm, with five
minutes between meetings, who needs a defensible answer with sources. Not a data
engineer. The weekly questions they should be able to answer here: what moved in
oil, gas or products this week, what else moved with it, what does it affect
downstream, and how do I know?

### Market positioning (design every decision against this)

Incumbents already cover parts of the space. Kpler leads in physical commodity
flows with proprietary ship-tracking, satellite and port data. CEIC and Macrobond
lead in governed macro time series with lineage and revision history; Macrobond
now offers an AI data feed over MCP. Free tools such as FRED cover basic data
access. None is a simple, map-first, explainable commodity product for the US and
India at an analyst-friendly price.

Therefore ATLAS must:

- **Not compete on proprietary data at launch.** Build on official and licensed
  public data. Ship tracking is only a gated experiment (Part 9).
- **Compete on the explainable layer:** signals with their calculation, visible
  provenance, evidenced impact chains, honest wording, cited AI answers.
- **Compete on simplicity and price:** one clear screen per question; self-serve
  plans small teams can afford; REST and MCP access as a product channel.
- **Never overclaim.** Public energy and commodity data is mostly daily, weekly or
  monthly. Never call it "real-time" or "live". Show true cadence and last update
  beside every dataset.
- **Match the table stakes:** revisions, lineage and licensing records are not
  differentiators; the premium vendors already sell on them.

### Non-negotiables

1. **Never fabricate data.** Demo or fixture data is flagged `is_demo` at the
   source level and shown with a DEMO badge; demo and live data are never silently
   mixed.
2. **Every number is traceable** to a source, raw record, pipeline run and
   transformation, one click away.
3. **The LLM is never the source of truth.** It plans and explains; the backend
   supplies numbers and evidence.
4. **The pipeline is a product.** Adding a dataset must not touch core code;
   refreshing data is one click, one command or one schedule.
5. **Licensing is a gate.** No dataset is shown to customers until its licence,
   display rights and attribution are recorded (Part 5).
6. **Correlation is not causation.** The product may say two series "move
   together"; it may never say one causes the other without documented evidence
   (Part 6).
7. **Sellable from day one.** Google sign-in, organization tenancy, roles, usage
   metering and an audit log exist from the first slice.
8. **Simple beats powerful.** Every screen answers one question; a feature that
   needs a manual gets redesigned.
9. **Modular monolith.** No Kafka, Neo4j, Spark or microservices without a
   measured need and an ADR (architecture decision record).
10. **Priority order:** correctness, provenance, working pipelines, analytics,
    world model, AI, UI polish. The polish bar is still high (Part 2).

### Out of scope for v1

Advertising and location analytics, person-level or mobility data, ship tracking
and satellite data in the launch product (experiment only), equities and crypto
(pending the gate), more than two countries, what-if simulation, checkout
(billing-ready only), native mobile apps, SSO beyond Google, and black-box ML.

### Working rules

- Build vertical slices; each has data, backend logic, tests, an API, a UI and a
  demo path.
- Record significant choices as short ADRs in `docs/adr/`.
- Never stop at a plan. After the audit in Part 9, start building.

---

## Part 2 — Product and UX specification

The interface must feel calm, fast and obvious: closer to a well-designed research
tool than an enterprise dashboard. Before building any screen, write a one-page
design brief in `docs/design/` covering the principles, tokens and components
below, and follow it.

### Design principles

1. **One question per screen.** The title is the question it answers ("What
   changed in crude oil this week?").
2. **Answer first, evidence one click away.** Show the conclusion and its number;
   expand for "Why" and "Where from". Never lead with controls.
3. **Progressive disclosure.** Three levels: summary, detail, evidence; one level
   visible at a time.
4. **No dead ends.** Every number, entity and signal is clickable and leads
   somewhere useful.
5. **Trust is visible.** Cadence, last update, source and DEMO badges sit beside
   the data.
6. **Plain language.** "Unusually high compared with the last 5 years", not
   "z = 2.7" (the number is one click away).
7. **Fast by default.** Skeletons not spinners, no layout shift.

### Information architecture

Customer navigation follows the product's flow (revised 2026-10-07, when the causation map had
outgrown the four-item menu): event -> where -> why -> what if -> who pays.

| Area | Question it answers | Contains |
|---|---|---|
| Overview | What is ATLAS, and what is happening? | One-paragraph description; Today (top changes, the benchmark Hormuz scenario with the hardest hit); How ATLAS works (five numbered modules, each with live numbers from the endpoint its page uses and links into the exact view); Can you trust it? (replays, data health); Tools; Coming next (greyed, "Coming soon") |
| Changes | What changed? | Ranked signal feed by commodity, important events, watchlist highlights; region and commodity are remembered filters, not a first-run gate |
| Map (`/explore`) | Where is it happening? | Map, time slider, layers, entity search, entity pages |
| Why (`/impact`) | Why, and what does it affect? | The curated causal graph and chains, one factor at a time |
| What if (`/scenario`) | What if, and who pays? | The scenario engine, the ranking, one place, past-event replays |
| Compare, Ask | Tools | Series side by side; cited natural-language answers |
| Watchlists | What should I monitor? | Watchlists, alert rules, alert history |

On a phone the bottom bar keeps Overview, Changes, Map, Why, What if and Watchlists. Overview
links into What if by section (`#ranked-title`, `#one-place-title`, `#replays`).

In the account menu: Data health (sources, coverage, cadence, freshness, licence
and attribution, read-only for everyone), Settings, Team, Usage, API access, Sign
out. Admin (role-gated): pipelines, runs, quarantine, source configuration,
licence records, users. The causal graph also appears as an Impact tab inside signals and
entities.

### Screens

**Sign-in.** One screen: name, one sentence of value, one "Continue with Google"
button, and a private-beta message for accounts not on the allowlist.

**First run (under 60 seconds).** Pick a region (India, US, both) and commodities
of interest (crude, products, gas), then land on a pre-populated Overview.
Dismissible inline hints, no tutorial modals.

**Overview.**
- Header: region switcher, commodity filter, time range (7d, 30d, 90d, 1y).
- Main column: 5–10 ranked signal cards, each with entity, metric, the change in
  plain words, a sparkline, severity, cadence and last update, and a DEMO badge
  where relevant.
- Related signals group into one story (for example crude imports, refinery runs
  and product stocks) with a combined headline.
- Right column: events, suggested questions (one click opens Ask), and watchlist
  highlights.

**Explore.**
- Full-bleed MapLibre map framed on India and the US, with commodity-relevant
  layers: ports, refineries, storage hubs, pipelines and trade lanes where data
  exists, and events.
- A command palette (Cmd/Ctrl+K) searches entities, metrics and questions.
- A layers panel (collapsed by default) with at most six toggles, and a time
  slider that drives colouring.
- Clicking an entity opens a side panel (Overview, Activity, Connections, Impact,
  Sources) with an "Open full page" link. Stay smooth with 10,000 features.

**Signal detail.** Fixed order: (1) headline and number; (2) time-series chart with
baseline band and the anomaly highlighted; (3) "Why this is flagged" in plain
words, calculation on expand; (4) Moves with: other series that have moved
together with this one, each with strength, lag, sample size, stability and the
words "historically related" (never "causes"); (5) possible explanation in hedged
language with evidence cards; (6) Impact (connected entities and sectors);
(7) "Add to watchlist" and "Ask about this".

**Entity page.** One template for every entity type (port, refinery, state,
commodity). Sections adapt to the metrics and relationships that exist; empty
sections are hidden.

**Ask.** One input with example questions. Answers stream with a fixed structure
(finding, numbers, evidence, caveats) and a collapsible "How this was calculated"
trace. Answers can be saved, shared with the team, and turned into a watchlist.

**Watchlists and alerts.** Create one from any entity or signal in two clicks.
Alerts use a sentence builder ("Notify me when [Houston refinery utilization] is
[unusually low]"), email first.

**Exports and sharing.** Charts export as PNG and CSV with source and as-of date
embedded; signals and answers have organization-internal links.

**Data health.** One row per dataset: source, coverage, cadence, last updated,
status chip (Fresh, Late, Stale, Failed), expand for methodology, licence and
attribution.

### Visual system

- Design tokens first (colour, spacing, radius, type, elevation as CSS variables);
  light and dark themes; WCAG AA contrast.
- A calm neutral base with one accent. Colour carries meaning (increase, decrease,
  severity), never decoration, and is never the only signal.
- One sans family; tabular numerals for all figures; five or six type sizes.
- Generous density on Overview and Ask, denser on Explore and tables. No generic
  admin-template styling or card-in-card nesting.
- shadcn/ui customised to the tokens; one chart library (ECharts or visx) with a
  shared theme; the causal graph as a readable left-to-right node-link layout
  (React Flow), not a force-directed hairball.
- Muted basemap; self-hosted vector tiles (for example PMTiles) to avoid per-load
  fees.

### States and quality bar

- Every screen has designed loading, empty (explains why and what to do), error
  (plain language plus retry), partial-data and stale-data states.
- Keyboard navigable, screen-reader labels, visible focus, reduced-motion support.
- Fully usable on laptop and tablet; Overview, Ask and Watchlists usable on phone;
  Explore degrades gracefully.
- Budgets: Overview interactive in under 2.5 s on broadband; map at 60 fps with
  the demo dataset; signal API p95 under 500 ms.
- Copy: sentence case, no jargon, no exclamation marks, numbers always with units
  and period.

### The five-minute test

A new analyst, unaided, signs in, sees what changed in crude oil and gas for India
and the US, opens a signal, understands the evidence and what it moves with, asks
a follow-up, and adds something to a watchlist. If any step needs explaining, fix
the design before adding features.

---

## Part 3 — Authentication, tenancy and commercial readiness

Build the account layer in Slice 0 so every later feature is tenant-aware.

### Google sign-in

- Use Google OpenID Connect (authorization code flow with PKCE). The backend owns
  the flow and issues a server-side session in an HttpOnly, Secure, SameSite=Lax
  cookie. Never store tokens in localStorage.
- Fully validate the ID token (signature, iss, aud, exp, email_verified). Store
  only the Google sub, email, name and avatar URL.
- Hide the provider behind an AuthProvider interface so Microsoft, magic links or
  SAML can be added later.
- CSRF protection on state-changing requests; rate-limit auth endpoints.
- Private beta: an allowlist (emails or domains, in config or an admin screen)
  decides who may create an account; others see a polite "request access" screen.
- Local development: a clearly named dev-login is allowed only when `ENV=local`;
  the app refuses to start in any other environment if it is enabled.
- Document Google Cloud setup in the README: consent screen, client ID and secret,
  redirect URIs for local, staging and production.

### Organizations and roles

- Users belong to one or more organizations through a membership with a role:
  owner, admin, analyst, viewer.
- The first user from a new domain or invite creates the organization; admins
  invite teammates by email; automatic domain join exists but is off by default.
- All permission checks live in one central policy module. Test every role against
  every endpoint group.

### Tenant isolation

- Economic and market data (entities, metrics, series, observations, signals,
  evidence) is global and shared.
- User-created data (watchlists, alert rules, investigations, saved views, API
  keys) is scoped to an organization.
- Enforce twice: in the repository layer (every query takes a tenant context) and
  with PostgreSQL row-level security. Automated tests prove organization A cannot
  read or write organization B's data through any endpoint, including AI tools and
  MCP.

### Plans, entitlements and usage (billing-ready, not billing-built)

- Tables for plans, subscriptions (stub) and usage_events.
- One entitlements service answers "may this organization do X?": seats,
  watchlists, alerts, AI questions per month, history depth, exports, API and MCP
  access. Plans are data, not code.
- Entitlements also enforce data licences: a plan may only expose datasets whose
  recorded display rights allow it (Part 5).
- Meter AI questions, alert deliveries, exports and API calls from day one.
- Suggested beta plans (configuration, change freely): Free (limited history and
  AI questions), Team (full history, alerts, exports, API), Enterprise (contact
  us; SSO later).
- No checkout yet; leave a documented seam for Stripe.

### API keys

Organizations create scoped, revocable keys (hashed at rest, shown once, last-used
recorded) for the REST API and MCP server. Keys are rate-limited and metered
through entitlements.

### Security and compliance basics

- Secrets only from the environment or a secret manager; secret scanning in CI.
- Security headers (CSP, HSTS, frame protection), typed input validation,
  parameterized queries only, dependency scanning in CI.
- Append-only audit log for sign-ins, role changes, invitations, API keys,
  exports, admin pipeline actions, licence changes and entitlement changes.
- Privacy: minimal personal data; account data export and deletion; placeholder
  Terms, Privacy and Disclaimer pages ("not investment advice", source
  attributions).
- Backups and restores are tested, not assumed; document the procedure.

---

## Part 4 — World model and database

Use PostgreSQL with PostGIS from the first migration, managed with Alembic. Model
the world as an object-centric ontology, but keep it lean: add types, commodities
and metrics as data rows, not code or enums, so new lenses need no migration.

### Core modelling rules

1. **Entity types are data.** `entity_types` (country, state, county, district,
   city, port, terminal, refinery, storage hub, pipeline, power plant, company,
   commodity, instrument, industry) defines each type and its allowed attributes.
   `entities` holds id, type_id, name, aliases, country_id, geometry (PostGIS,
   SRID 4326), parent_id, metadata (JSONB) and timestamps. External IDs (EIA,
   PPAC, FIPS, ISO, Wikidata, benchmark codes) live in `entity_external_ids`.
2. **Geography is hierarchical and queryable** (country, state, county or
   district, city), with radius, containment and nearest-neighbour queries in SQL.
3. **Commodities are entities with a taxonomy.** A commodity (crude oil, diesel,
   natural gas, copper) has a class, grades or variants, and canonical units. Unit
   conversion (barrels, tonnes, cubic metres, MMBtu) is a first-class, tested
   service; every observation keeps its original unit.
4. **Metrics are definitions, not strings:** name, description, domain, unit,
   frequency, aggregation, geography_level, methodology, good_direction,
   importance, and kind (physical flow, stock, price, index, rate, activity).
5. **Price series say which price they are.** For kind = price, store price_type
   (spot, futures settlement, assessed, index, auction), venue_or_benchmark,
   currency, contract_month where relevant, and adjustment (nominal or real).
   Brent spot, a futures contract and a monthly benchmark average are different
   series and are never silently merged.
6. **Observations hang off a series.** A series is one metric for one entity from
   one dataset (entity_id, metric_id, dataset_id, frequency). Two sources can
   report the same metric for the same place without colliding.
7. **Keep every vintage.** Never overwrite. An observation holds series_id,
   period_start, period_end, value, unit, original_value, original_unit, known_at,
   revision, is_current, quality_status, pipeline_run_id and raw_record_id. A view
   `observations_current` exposes the latest vintage, and point-in-time queries
   ("as we knew it on date X") work. Unique key: (series_id, period_start,
   revision).
8. **Plan for volume.** Range-partition observations by period (yearly), BRIN plus
   a (series_id, period_start) btree, and materialized rollups for latest and
   recent values. TimescaleDB is allowed through an ADR if measurements demand it.
9. **One generalized edge table for relationships:** relationship_class (Part 6),
   relationship_type, source_entity_id, target_entity_id, confidence, lag_days,
   valid_from, valid_to, methodology, curation_status. Statistical relationships
   between series also store sample size, period, effect size, stability and the
   exact test parameters.
10. **Evidence attaches to anything.** `evidence` (title, publisher, URL, published
    date, excerpt, content hash, retrieval time) and a polymorphic
    `evidence_links` (evidence_id, subject_type, subject_id, role) supporting
    observations, signals, events, entities, relationships, causal edges,
    investigation steps and AI answers.
11. **Signals are reproducible:** store method, window, baseline definition,
    parameters, code version and computed values.
12. **Events are separate from observations** (type, title, start_time, end_time,
    geometry, linked entities, confidence, source).
13. **Licences are data.** Every dataset has a licence_record (Part 5) that the
    entitlements service and Data health read.

### Table groups

| Group | Tables | Key rules |
|---|---|---|
| Accounts | users, organizations, memberships, invitations, plans, subscriptions, usage_events, api_keys, audit_log, sessions | Row-level security on organization-scoped tables; audit log append-only |
| Ontology | entity_types, entities, entity_aliases, entity_external_ids, entity_hierarchy, commodity_taxonomy, unit_conversions | Aliases drive search and resolution |
| Metrics and data | metrics, datasets, series, observations (partitioned), events | Append-only with vintages; units normalized, originals kept |
| Sources and pipelines | data_sources, licence_records, pipeline_definitions, pipeline_runs, pipeline_run_steps, raw_artifacts, quarantined_records, quality_check_results | Raw artifacts immutable and content-hashed; every run logged step by step |
| Intelligence | signals, signal_clusters, relationships, series_relationships, causal_rule_sets, relationship_candidates | Signals store their calculation; relationships carry class, confidence, evidence |
| Evidence | evidence, evidence_links | Polymorphic; documents hashed |
| Workspace | watchlists, watchlist_items, alert_rules, alert_events, investigations, investigation_steps, saved_views | Organization-scoped; cascade behaviour tested |

### Seed and demo data

- `make seed-demo` loads a realistic, clearly labelled DEMO dataset for both
  countries: geographies, ports, refineries, storage hubs, commodities, several
  years of series with planted anomalies and planted co-movements, relationships
  and events.
- Demo sources are flagged `is_demo = true`; every API response and UI element
  with demo data carries the flag.
- The app runs fully offline on demo data with no external credentials.

---

## Decision log (product owner)

| Date | Decision | Effect |
|---|---|---|
| 2026-10-02 | ATLAS is a standalone repo, not part of investment-os. Foundry conventions apply where they add value. | `~/Downloads/atlas` |
| 2026-10-02 | Source files are proprietary: `© 2026 Alan John. All rights reserved.` | Header on every source file |
| 2026-10-02 | Private-beta allowlist: `alanjohnacn@gmail.com`, `alan.john@flowtogen.com`. | `ATLAS_ALLOWLIST` default in `.env.example` |
| 2026-10-02 | **Gate A (customer discovery interviews) is waived by the product owner.** No interviews will be run before Slice 5. | The Overview defaults and metric list use the spec's own launch scope: crude, products and gas for the US and India, with the benchmark and rates context series. Revisit these if real customer feedback arrives. |
| 2026-10-02 | Visual direction: **"Analyst instrument"**. Dark-first, dense, figures in tabular mono, a scannable signal table, keyboard-first. Chosen over "editorial research" and "cartographic" after the first build looked generic. | docs/design/BRIEF.md v2; Part 2's principles (one question per screen, answer first, trust visible) still hold. |
| 2026-10-02 | No Claude or Anthropic API key is used without explicit product-owner approval. | The AI layer is built and tested against a deterministic fake provider until a key is approved. |
| 2026-10-02 | **All licence records confirmed** (ATLAS, Natural Earth, demo, Treasury, Fed via FRED, World Bank incl. link discovery, EIA incl. daily spot prices). **JODI accepted without written confirmation** from JODI; raw-value exports stay off. **PPAC accepted** under its "reproduced free of charge, source prominently acknowledged" terms, including the Indian basket. | Every real dataset is visible to customers. Reviewer recorded as the product owner in `licence_records`. |
| 2026-10-03 | PPAC is read from the JSON its public pages load (one form POST per financial year, paced, identified user agent; no HTML parsing, no login-only historical files). | India consumption, trade, gas, refining and the Indian basket are live from April 2020. Reverse if PPAC objects or publishes a documented feed. |
| 2026-10-03 | The EIA API key pasted into the chat during setup is kept, not rotated (product owner: low risk). | SECURITY_REVIEW.md open items |
| 2026-10-04 | World equity indices may be pulled for the **product owner's personal use** (Yahoo Finance) until a licensed feed is bought for customers. | Licence `yahoo-personal-use` (display false, `personal_use` true); operator-only World markets panel on signal and series pages; QUESTIONS.md Q8 |
| 2026-10-04 | **Compare** page: overlay up to six series on one chart, each rebased to 100 at a common start, never two y-axes; optional log scale. Six validated categorical slots (`--series-1..6`, green and red left out); the colour stays with the series when others are removed. | `/compare`, `GET /compare`; series pages link to it |
| 2026-10-11 | **BEA (US state GDP) and FAO (nitrogen fertiliser use) licence records confirmed** by the product owner: BEA as US government work (public domain, cited), FAOSTAT under CC BY 4.0. | Both datasets are visible to customers; reviewer recorded as the product owner in `licence_records`. |
