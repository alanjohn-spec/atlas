# ATLAS — Engineering spec (Parts 5–9 of the Engineering Prompt v3)

Product contract, buyer and world model: [PRODUCT.md](PRODUCT.md). This file is
the build contract. Where the build departs from it, the departure is recorded in
an ADR under `docs/adr/` and listed at the bottom of this file.

---

## Part 5 — Data pipeline platform, sources and licensing

The pipeline framework is the core of the product and the reason the data stays
trustworthy. Build a reusable platform, not ingestion scripts. A developer adds a
dataset by writing one adapter and one config file, with no change to core code.
An operator refreshes data with one click, one command or one schedule.

### Pipeline stages

Every run executes the same stages in order:

1. **Plan:** decide the window (incremental from the stored watermark, or an
   explicit backfill range).
2. **Extract:** the adapter fetches data and stores it unchanged as a
   content-hashed raw artifact. If the hash matches the previous run, skip the
   rest and record "no change".
3. **Validate:** schema, required fields, types, drift detection.
4. **Normalize:** parse dates and periods; convert to canonical units while keeping
   the original value and unit; standardize names.
5. **Resolve:** map source identifiers and names to entities (external ID first,
   then exact alias, then fuzzy plus geographic match above a threshold; anything
   lower goes to a review queue). Map source fields to metrics and series.
6. **Quality checks:** range, null rate, duplicates, unit sanity, spikes versus
   history, row-count drops, freshness. Severity warn or fail.
7. **Stage and publish:** write to staging, diff against current data (new,
   revised, unchanged, rejected), then publish atomically. Any fail check
   publishes nothing; rejected records go to quarantine with reasons.
8. **Derive:** recompute signals, clusters and relationship statistics only for
   affected series; refresh rollups; evaluate alert rules.
9. **Record:** run metrics, lineage, freshness update.

### Adapter contract

A small typed interface (a Python Protocol) that every source implements:

- `describe()`: source and dataset metadata, licence reference, attribution text,
  expected cadence, geography.
- `extract(window)`: yield raw records or files.
- `schema()`: expected fields, for drift detection.
- `to_canonical(raw)`: yield canonical rows (source identifier, period, value,
  original unit, optional geometry).

Support three adapter kinds: API (pagination, rate limits, keys), file download
(CSV, XLSX, and tables in PDFs where an official file exists) and feed. Everything
else lives in one YAML config per dataset, validated at load: entity mappings,
unit conversions, series mappings, schedule, freshness target and validation
thresholds.

### Making refresh easy

- **Schedule:** per-dataset cron-style schedules with a freshness target (for
  example "expect new data weekly; late after 9 days").
- **Refresh now:** an admin button, `POST /api/v1/admin/pipelines/{id}/runs`, and a
  CLI: `atlas pipeline run eia_petroleum_imports`.
- **Backfill:** by date range, chunked and resumable:
  `atlas pipeline backfill <id> --from 2015-01-01 --to 2026-09-30`.
- **Reprocess from raw:** rerun normalize-and-below on stored artifacts after a
  mapping or unit fix, without calling the source.
- **Dry run:** show what would be created, revised or rejected, with counts and
  samples; change nothing.
- **Idempotent:** the same window twice gives the same result.
- **Resilient:** timeouts, retries with exponential backoff and jitter, per-source
  rate limits, one concurrent run per dataset, a circuit breaker, clear errors.
- **Notifications:** failures and stale datasets email admins; optional Slack
  webhook.

### Orchestration

Default to a Postgres-backed job queue (for example Procrastinate) plus a
scheduler loop in a separate worker, with run state in our own `pipeline_runs`
and `pipeline_run_steps` tables as the single source of truth. Keep the stage
interface clean so Dagster or Prefect can replace the runner later; record the
choice in an ADR.

### Observability and lineage

- Admin pipeline page: per dataset, status (Healthy, Late, Stale, Failed), last
  run, duration, records read, created, revised and rejected, errors, next run;
  run detail by stage with counts and logs.
- Lineage from any observation to its raw record, run, source URL and
  transformation.
- Structured JSON logs with run and dataset IDs.
- Customer-facing Data health shows status, coverage, cadence, last update,
  methodology, licence and attribution.

### Source tiers and the licensing gate

Data rights are a product constraint. Classify every dataset into a tier and
record the licence before it can appear in the UI.

| Tier | What | Examples | Rule |
|---|---|---|---|
| A: official and open | Government and intergovernmental data with open or public-domain terms | EIA, US Treasury yield curve, JODI oil database, World Bank commodity price data, BEA, Census, BLS, India's PPAC and open-government datasets, FRED series without third-party copyright | Default for launch; still record licence and attribution |
| B: licensed commercial display | Paid vendors whose plan allows commercial display | A market-data API on a business plan with external-display rights; crypto prices from a vendor whose paid plan allows commercial use with attribution | Only after a written confirmation of display rights and of whether derived metrics are covered |
| C: exchange or redistribution licensed | Raw exchange feeds, ship-tracking positions, anything needing a redistribution agreement | Indian exchange end-of-day data (priced per display medium), commercial AIS feeds | Not in the launch product; decide per customer demand |

Implement a `licence_record` per dataset: licence name and URL, tier, commercial
use allowed, display allowed, derived-data use allowed, redistribution allowed,
attribution text, review date, reviewer. Rules:

- A dataset without a complete record cannot be published to customers.
- The entitlements service and the API check display and redistribution rights
  before returning data; the MCP server and exports follow the same rules.
- Display attribution automatically in the UI and exports.
- Pipelines filter out series flagged as third-party copyrighted (for example
  certain FRED series).
- Where only derived outputs (changes, correlations, indexed charts) are licensed
  for display, the UI shows only those and not raw values.

### Initial source adapters (candidates; verify access, licence and cadence for each)

| Lens area | Source | Candidate data | Cadence and notes |
|---|---|---|---|
| US oil and gas | EIA API v2 | Crude imports, refinery utilization, stocks, production, spot prices (WTI, Brent, Henry Hub), natural gas, electricity | Daily to monthly; free key; build first |
| US oil | EIA company-level petroleum imports | Monthly imports by company | Public domain; useful for validation |
| Global oil | JODI oil database | Production, trade, stocks, refinery intake for 90+ countries | Monthly; free; calibration and cross-checks |
| India oil | PPAC and open-government portals | Crude and product imports and exports, refinery output, Indian basket price | Often portal or file based; file adapter; confirm terms |
| Commodity benchmarks | World Bank commodity price data | Monthly prices for oil, gas, coal, metals, agriculture since 1960 | Monthly; confirm licence text before use |
| Rates context | US Treasury par yield curve | Daily yields from 1 month to 30 years | Daily business days; official |
| India rates context | FBIL and RBI publications | Government securities yields and curves | Confirm direct terms; vendors resell history |
| Regional economy (lens 2) | BEA, Census, BLS; Indian official statistics | GDP, income, population, employment | Annual to monthly |

Preference order: official APIs, published government datasets, permitted feeds,
licensed datasets. Do not scrape sites without confirming the terms allow it.

**Gate:** adding the PPAC adapter after EIA must require zero changes to core
application code and the canonical schema. If it does, fix the abstraction before
moving on.

---

## Part 6 — Signals, correlations and causality

This layer turns data into judgement and is where ATLAS differentiates from
raw-data vendors. It must be explainable, reproducible and careful with its
claims. Use transparent statistics in v1; no black-box ML.

### Signal engine

Signal types: `PERCENT_CHANGE`, `ANOMALY`, `THRESHOLD`, `TREND`, `EVENT`,
`RELATIONSHIP_CHANGE`.

- Baselines: rolling mean and standard deviation, plus a robust variant (median
  and MAD). Same-period-last-year and seasonal comparison when at least three full
  seasons exist.
- Minimum history per metric (configurable; for example 24 observations for
  monthly data) before raising an anomaly; below that, report change only.
- Each signal stores entity, metric, current value, baseline value, absolute and
  percent change, score, severity, confidence, window, method, parameters and code
  version.
- Every signal renders a plain-language explanation and the exact calculation, for
  example: "Current 8.4 mb/d; 5-year same-month average 7.7 mb/d; +8.4%; 2.1
  standard deviations above baseline; window 2021–2026."
- Signals on demo, estimated or low-quality data are labelled; no signal is raised
  on a stale series.
- Recompute when a value is revised, and note in the UI when a past signal changed
  because of a revision.

### Ranking "What changed?"

Rank by severity, metric importance, recency, and relevance to the user's
watchlists, region and commodities. Group related signals into clusters using the
relationship graph (for example crude imports, refinery runs and product stocks)
so the Overview tells one story.

### Correlation engine ("Moves with")

Correlation between series is a feature customers will value and the easiest way
to mislead them. Follow these rules exactly:

1. **Correlate changes, not levels.** Use log returns or period-on-period changes
   (or detrended series). Never report correlations of trending levels.
2. **Align frequency honestly.** Compare daily with daily, monthly with monthly.
   When resampling, use a documented method (average or end-of-period) and record
   it; do not compare series with different cadence as if they were aligned.
3. **Handle revisions.** Use the vintage known at the time where it matters, so
   correlations are not inflated by hindsight.
4. **Scan lags explicitly** within a sensible window per cadence, and report the
   best lag together with how much the result depends on the lag chosen.
5. **Require sample size.** Set a minimum number of overlapping observations and a
   minimum effective sample size; below it, report nothing.
6. **Test stability.** Compute rolling-window correlations and report whether the
   relationship holds across sub-periods and regimes; unstable relationships are
   labelled so.
7. **Control for multiple testing.** When scanning many pairs, apply a
   false-discovery-rate correction and report adjusted significance; never present
   the best of hundreds of pairs as a discovery.
8. **Report effect size and uncertainty,** not just significance: coefficient,
   confidence interval, sample size, period, method.
9. **Prefer robust methods** (rank-based correlation) alongside Pearson, and flag
   when they disagree.
10. **Store everything needed to reproduce the result** (series, vintages,
    transformation, window, lag, method, code version) in `series_relationships`.

Output is a STATISTICAL relationship (below). Surface it in the UI as "historically
related" with strength, lag, stability and sample size, and keep it clearly
separate from causal claims.

### Relationship classes

Every edge has exactly one class, and the class decides how it may be described:

| Class | Meaning | Example | Allowed wording |
|---|---|---|---|
| WORLD | A fact about how the world is arranged | A refinery is located in Gujarat; a company operates it | State as fact, with source |
| STATISTICAL | A measured co-movement | Refinery utilization has tracked crude imports with a 14-day lag (sample size, period, strength stored) | "Historically related to", "has moved with" |
| CAUSAL_HYPOTHESIS | A curated, plausible mechanism not yet documented | Higher crude prices may raise airline fuel costs | "May affect", "potentially affects" |
| DOCUMENTED_CAUSAL | A mechanism supported by cited sources or methodology | Jet fuel is a major airline operating cost | "Evidence suggests", with sources shown |

Implement one function, `phrase_for(class, confidence)`, used by the UI and the AI
layer, so wording can never overstate a claim. Never upgrade a statistical link to
a causal one automatically.

### Causal impact graph (rule-driven in v1)

- Causal edges come from a curated, versioned rule set (YAML or database rows
  reviewed like code). Each edge has direction, sign, lag_days, qualitative
  strength, scope (country or sector), confidence, valid_from, valid_to,
  methodology and at least one evidence link. An edge without evidence cannot be
  published.
- Traversal is depth-limited (default 3), ranked by confidence and lag, with cycle
  protection; results are ordered chains such as crude price, then refinery
  margins, then product prices, then transport costs.
- The system may suggest candidate links from the correlation engine into a review
  queue (`relationship_candidates`) for a human curator, and never publishes them
  itself.
- Seed 30–50 high-quality edges for energy and commodities, each with documented
  evidence. Quality beats size; this curated, cited graph is part of what
  customers pay for.

---

## Part 7 — AI layer, API and MCP access

The AI is a planner and explainer on top of the backend. Quantitative facts come
only from backend tools; the model never invents a number, a source or a
relationship. The same tools power a REST API and an MCP server so customers can
use ATLAS from their own AI tools.

### Investigation flow

1. **Understand:** classify intent; extract entities, commodities, metrics,
   geography and time range.
2. **Resolve:** use the same resolution services as the pipelines; if ambiguous,
   ask one short clarifying question.
3. **Call tools:** the model picks from typed backend tools, which run with the
   user's tenant context and licence entitlements.
4. **Assemble an evidence bundle:** numbers, series references, relationships,
   evidence IDs, caveats.
5. **Explain:** the model writes the answer only from the bundle, following the
   wording policy from Part 6.
6. **Validate** the draft (below).
7. **Persist** the question, tool calls, bundle, answer and evidence links as an
   investigation.

### Tools (typed, read-only)

`search_entities`, `search_metrics`, `query_observations`, `calculate_change`,
`calculate_anomaly`, `find_related_series` (correlation engine results),
`find_relationships`, `find_causal_paths`, `find_nearby_entities`, `find_events`,
`get_signals`, `get_evidence`, `get_source`. No free-form SQL, arbitrary URLs or
writes.

### Validation and honesty rules

- **Numeric grounding:** every number in the answer must appear in tool outputs
  (within rounding). On failure, regenerate once, then return a safe answer
  without it.
- **Evidence enforcement:** every factual statement carries evidence or series
  IDs, rendered as citations.
- **Hedging by class:** wording follows `phrase_for`; correlation is never
  described as cause, and relationships found by scanning many pairs are described
  as exploratory.
- **Licence compliance:** answers and tool outputs only include data the
  organization's plan is licensed to display.
- **No data, no answer:** when tools return nothing relevant, say so and suggest
  what is missing.
- **Cadence honesty:** state the data's period and last update; never call weekly
  or monthly data real-time.
- **Demo flag:** answers using demo data say so.
- **Prompt-injection defence:** retrieved text is data, never instructions; tool
  outputs are delimited and cannot trigger tools.
- **Transparency:** each answer has a "How this was calculated" panel (tools,
  parameters, windows, sources).

### Cost, speed and limits

- Put the model provider behind a configuration interface; never hard-code a model
  name. Use a smaller model for intent extraction and a stronger one for the final
  explanation.
- Cache tool results and repeated questions; stream answers; set per-request token
  and tool-call ceilings.
- Enforce per-organization quotas through entitlements and record usage in
  `usage_events`.

### REST API and MCP server (product channels)

Macrobond already ships an AI data feed over MCP, and customers increasingly work
inside AI assistants.

- **REST API:** the versioned `/api/v1` endpoints in Part 8, authenticated with
  organization API keys, rate-limited and metered.
- **MCP server:** read-only, exposing the tools above (no free-form SQL),
  authenticated with organization API keys or OAuth and scoped to the
  organization's entitlements. Every response includes `as_of`, source references,
  evidence IDs, `is_demo`, licence attribution and the wording-policy phrasing.
- Both channels use exactly the same service layer as the web app, with no
  separate query logic.

### Evaluation (part of CI)

Build a golden set of at least 30 questions across both countries and several
commodities. For each, record expected tools, expected numbers (computed
independently from the database) and required citations. CI fails if numeric
grounding, citation coverage or hedging checks regress. Include adversarial cases:
unknown entities, empty data, conflicting sources, injected instructions in
evidence text, cross-tenant access attempts, requests for "real-time" data,
requests to say a correlation proves causation, and requests for data the plan is
not licensed to show.

---

## Part 8 — Architecture, stack, API and deployment

Start as a modular monolith with a separate worker process. Keep module boundaries
clean so any module can be extracted later.

### Stack

| Layer | Choice | Notes |
|---|---|---|
| Frontend | Next.js, TypeScript, Tailwind, shadcn/ui, MapLibre GL, ECharts or visx, React Flow, cmdk | Typed API client generated from the OpenAPI schema |
| Backend | Python, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic | Strict typing; ruff and mypy in CI |
| Analytics | pandas or polars, statsmodels and scipy | Correlation engine, baselines; every method unit-tested against known results |
| Database | PostgreSQL 16+ with PostGIS; pgvector only if semantic search is used | Row-level security on tenant tables |
| Jobs | Postgres-backed queue and scheduler in a worker | See Part 5 |
| Object storage | S3-compatible (MinIO locally) | Raw artifacts, exports |
| Cache and rate limits | In-database first; Redis or Valkey only when measurements justify it | Sessions stay in Postgres |
| Map tiles | Vector tiles from PostGIS (`ST_AsMVT`) for dynamic layers; PMTiles basemap | Cache tile responses |
| AI | Provider-agnostic interface, tool-based orchestration | Model names from configuration |
| MCP | Read-only MCP server in the API deployment | Part 7 |

### Repository layout

```
atlas/
  apps/web/                 Next.js application
  apps/api/                 FastAPI application (REST + MCP)
  packages/atlas_core/      domain modules (no web or framework imports)
    ontology/  metrics/  observations/  signals/  correlations/
    graph/  evidence/  licensing/
    pipelines/  (framework, adapters/, configs/)
    ai/  accounts/  entitlements/  alerts/
  data/demo/                labelled demo fixtures
  experiments/              gated research (for example flow tracking); never imported by product code
  docs/                     PRODUCT.md, adr/, design/, runbooks/, validation/
  infra/                    docker, CI, deployment
  Makefile
```

Organize adapters by domain and source, never by country. Country is a field in
the dataset config.

### Developer experience

- `docker compose up` starts the database, API, worker, web app and MinIO.
- `make dev`, `make migrate`, `make seed-demo`, `make test`, `make lint`,
  `make refresh SOURCE=eia` all work from a fresh clone; the README explains setup
  in under ten steps.
- Twelve-factor configuration with a documented `.env.example`.

### API conventions

- Versioned base path `/api/v1`; published OpenAPI; cursor pagination; one
  consistent error shape. Every data response carries `as_of`, source references,
  licence attribution and an `is_demo` flag.
- Endpoint groups: auth, me, organizations, entities, commodities, metrics,
  series, observations, signals, related-series, events, relationships, impact,
  map and tiles, search, ask, watchlists, alerts, exports, sources and datasets
  (read-only for customers), usage, api-keys, and admin/pipelines, admin/runs,
  admin/quarantine, admin/licences, admin/users.
- Every endpoint declares its required role and is covered by the permission tests
  from Part 3.

### Deployment and operations

- Containerized; separate web, API and worker deployments; managed PostgreSQL with
  PostGIS; GitHub Actions CI/CD with lint, type check, tests, migration check,
  security scan and build; local, staging and production environments.
- Choose the hosting target in an ADR. Google Cloud (Cloud Run with Cloud SQL)
  fits well with Google sign-in, but any managed container host with managed
  Postgres and PostGIS is acceptable.
- Health and readiness endpoints, structured logs, error tracking, uptime checks,
  database backups with a tested restore, and a short runbook for common failures
  (pipeline stuck, source format changed, migration failed, licence expired).

---

## Part 9 — Validation gates, delivery slices, testing and launch

### First task (before writing significant code)

1. Inspect the repository, dependency files, database and environment
   configuration, and any existing UI. State whether this is greenfield or an
   existing app.
2. Produce in `docs/`: an architecture audit, the schema, the API map, the
   pipeline architecture, the source and licence plan for US and India (Part 5),
   and the slice plan below with its gates.
3. Write ADRs for hosting, orchestration, charting library and tile strategy.
4. Then start Slice 0 immediately. Do not stop at planning.

### Two validation gates (these decide whether to keep building)

**Gate A: customer discovery (a human task).** Before Slice 5, ask the product
owner for the results of 5–10 interviews with commodity analysts: what they check
weekly, what they pay for today, what frustrates them, what would make them
switch. Record the findings in `docs/PRODUCT.md` and adjust the metric list and
Overview defaults accordingly. If the interviews do not confirm the problem, stop
and report; do not build more screens.

> **Status: waived by the product owner on 2026-10-02** (see the PRODUCT.md
> decision log). Defaults come from the launch scope in Part 1.

**Gate B: data and correlation feasibility (Slice 4).** Prove that the pipeline
and statistics work on real data before building the intelligence UI. Use the
Part 5 framework to ingest at least 12 series from at least 4 sources, for
example: WTI, Brent and Henry Hub spot prices; US crude imports, stocks and
refinery utilization; India crude imports (PPAC) and the JODI series for India; a
US Treasury yield; a dollar index; and one or two World Bank benchmark
commodities. Optionally add one Tier B series (an energy ETF or a crypto price)
only if its licence is confirmed. Then run the Part 6 correlation engine and write
`docs/validation/feasibility.md` covering:

- coverage, cadence, history length and licence status of every series;
- idempotent refresh proof (second run is a no-op; a revised value creates a new
  vintage);
- sanity checks: relationships that economics says should exist (for example
  Brent and WTI changes, crude and gasoline price changes) are recovered with
  sensible lags;
- negative controls: shuffled or randomly lagged series produce no discoveries
  after false-discovery-rate correction;
- stable relationships found, unstable ones labelled, and anything surprising
  flagged as exploratory;
- a go or no-go recommendation, with the reasons.

The product owner reviews this report before Slice 5 starts.

### Slices and gates

Build in this order. Do not start a slice until the previous gate passes.

1. **Slice 0, foundation and accounts.** Repository, CI, docker compose, design
   tokens and app shell, Google sign-in, organizations and roles, allowlist, audit
   log, entitlements stub. *Gate:* an allowlisted user signs in with Google and
   lands on an empty, fully designed Overview; tenant isolation tests pass.
2. **Slice 1, ontology, commodities and demo data.** Entity types, entities,
   hierarchy, commodity taxonomy and unit conversions, PostGIS queries, demo seed
   for both countries, Explore map with search and entity panel. *Gate:* both
   countries render with commodity layers; radius and containment queries work;
   unit conversion tests pass; DEMO badges visible.
3. **Slice 2, pipeline framework and EIA.** Framework, raw store, validation,
   quarantine, atomic publish, scheduler, refresh now, dry run, backfill, licence
   records and the licence gate, admin pipeline page, Data health page, live EIA
   adapter. *Gate:* a refresh from a clean database loads real EIA data; a second
   run is a no-op; a revised value creates a new vintage; a dataset without a
   licence record cannot reach customers.
4. **Slice 3, India and market context through the same framework.** PPAC, JODI,
   World Bank commodity prices and the Treasury yield curve. *Gate:* all of it
   flows end to end with zero core code changes; if not, fix the abstraction
   first. If PPAC proves awkward, ship India with fewer metrics rather than weaken
   the abstraction.
5. **Slice 4, feasibility spike.** Correlation engine v0 and the validation report
   above. *Gate:* Gate B passes and the product owner approves.
6. **Slice 5, signals and Overview.** Baselines, anomaly detection, clusters,
   ranking, the Overview feed. *Gate:* planted demo anomalies are found; every
   signal shows its calculation; the five-minute test passes through "what
   changed".
7. **Slice 6, signal detail, "Moves with", evidence and entity pages.** Evidence
   model, citations, the fixed signal-detail layout, the correlation panel, the
   entity template, exports. *Gate:* every number opens its source trail;
   correlation wording tests pass.
8. **Slice 7, relationships and Impact.** Relationship classes, `phrase_for`, the
   curated causal rule set (30–50 evidenced edges), the candidate review queue,
   the Impact graph. *Gate:* no causal edge without evidence.
9. **Slice 8, Ask, API and MCP.** Tools, evidence bundles, validators, streaming
   UI, saved investigations, quotas, golden evaluation set, API keys, REST and
   MCP. *Gate:* numeric grounding and citation coverage hold at 100% on the golden
   set; MCP responses carry the same provenance and licence fields as the UI.
10. **Slice 9, watchlists, alerts and launch hardening.** Watchlists, alert rules
    with email delivery, onboarding, empty and error states, accessibility,
    performance, security review, restore test, Terms and Privacy placeholders.
    *Gate:* the launch checklist below passes.

### Experiment track: India crude-import flow tracker (gated, outside the launch product)

Start only after Gate B passes and the product owner approves; build it in
`experiments/`, not in product modules.

- **Question:** can vessel arrivals at Indian crude-import ports estimate monthly
  import volumes before official statistics are published, and how accurately?
- **Scope:** 8–10 crude-import ports (candidates to verify: Sikka, Vadinar,
  Paradip, Mundra, Kochi, Mangalore, Haldia, Visakhapatnam, Chennai area).
- **Method:** obtain a licensed vessel-position sample (vendor terms on derived
  outputs confirmed in writing); geofence ports and terminals; detect tanker port
  calls; infer loaded or empty from draught changes; estimate volume ranges from
  vessel capacity and draught; aggregate monthly.
- **Validation:** calibrate on 12 months, then compare out-of-sample months with
  PPAC's monthly import figures and, for cross-checking, JODI.
- **Proposed success criteria (the product owner confirms):** estimates fall within
  an agreed error band in most out-of-sample months, and arrive at least two weeks
  before the official figure. Publish the error alongside every estimate.
- **Rules:** estimates are labelled "estimated", show their error band and method,
  and never appear without the reconciliation against official data. Nothing from
  this track ships to customers without a licence record and a Part 5 review.

### Testing requirements

| Area | Must cover |
|---|---|
| Data | Schema validation, missing data, duplicates, unit conversion (barrels, tonnes, cubic metres, MMBtu), revisions and point-in-time queries, idempotent reruns, atomic publish, drift detection |
| Licensing | Datasets without complete licence records are blocked; attribution appears; plans cannot see data they are not licensed for; copyrighted third-party series are filtered |
| Resolution | Aliases, external IDs, fuzzy-match thresholds, review queue |
| Analytics | Baselines, percent change, z-score, robust variants, seasonality, minimum-history rules, recompute on revision |
| Correlations | Changes not levels, frequency alignment, lag scan, minimum sample, stability, false-discovery control, sanity relationships recovered, negative controls produce nothing |
| Geography | Radius, containment, hierarchy, spatial joins |
| Graph | Relationship classes, wording policy, path traversal, cycle protection, evidence requirement |
| Accounts | Every role against every endpoint group, cross-tenant isolation (web, API, MCP, AI tools), allowlist, dev-login disabled outside local, API key scoping |
| AI | Tool selection, numeric grounding, citation coverage, hedging, injection resistance, quota enforcement, licence compliance |
| UI | Component and end-to-end tests for the five-minute path; accessibility checks in CI |

### Working agreements

- Each slice ends with a working demo path, passing tests, updated ADRs and
  README, and a short report: what shipped, how to run it, known gaps.
- Small, reviewable commits. No dead code, no unlabelled placeholders, no fake data
  outside the demo dataset.
- If any requirement conflicts with correctness, provenance or licensing, those
  win; say so in the report.

### Launch checklist (definition of done for v1)

- A new allowlisted analyst can sign in with Google, see what changed in crude
  oil, products and gas for India and the US, open a signal, see its calculation,
  sources and "Moves with" panel, explore the Impact graph, ask a question and get
  a cited answer, save it, and add an item to a watchlist.
- An API key holder reaches the same data through REST and MCP with the same
  provenance, licence and wording fields.
- Data health shows true cadence, freshness and licence for every dataset; an
  admin can refresh any dataset in one click.
- Gate A findings are recorded and Gate B passed; no correlation is presented as
  causation anywhere.
- Performance, accessibility and security targets are met; tenant isolation tests
  pass; a backup restores.
- No unlabelled demo data is reachable in production views; every shown dataset
  has a complete licence record; nothing describes daily, weekly or monthly data
  as real-time.

---

## Recorded departures from this spec

| Spec item | Departure | Why | ADR |
|---|---|---|---|
| Gate A before Slice 5 | Waived by the product owner | No interviews will be run | PRODUCT.md decision log |
| Part 9 "do not stop" vs gates | Build continues through slices; it pauses only for missing credentials or a Gate B no-go | Product-owner instruction, 2026-10-02 | — |
| Foundry's "no database in tests" | Two test tiers: offline unit tests, plus integration tests against a throwaway PostGIS | Row-level security, PostGIS and atomic publish can't be honestly tested without a real database | [ADR-0005](adr/0005-testing-tiers.md) |
| Dollar index | Fed broad trade-weighted dollar index (FRED `DTWEXBGS`), not ICE DXY | DXY is proprietary to ICE | [source plan](SOURCES_AND_LICENCES.md) |
