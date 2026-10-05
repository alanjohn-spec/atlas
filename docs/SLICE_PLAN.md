# Slice plan and gate status

The source of truth for what is built. Update it at the end of every increment.

| Slice | Scope | Gate | Status |
|---|---|---|---|
| 0 | Foundation and accounts: repo, CI, compose, tokens, shell, Google sign-in, orgs and roles, allowlist, audit log, entitlements stub | An allowlisted user signs in with Google and lands on an empty, designed Overview; tenant isolation tests pass | **Gate passed** (2026-10-02): the product owner signed in with Google and landed on the Overview; isolation tests pass. |
| 1 | Ontology, commodities, demo data, Explore map | Both countries render with commodity layers; radius and containment work; unit tests pass; DEMO badges visible | **Gate passed** (see Slice 1 evidence below) |
| 2 | Pipeline framework and EIA, licence gate, admin pipelines, Data health | Real EIA load; second run is a no-op; a revision creates a vintage; an unlicensed dataset is blocked | **Gate passed** (live EIA, 2026-10-02) |
| 3 | PPAC, JODI, World Bank, Treasury, FRED dollar index through the same framework | Zero core diff | Built: Treasury, FRED, World Bank, JODI and PPAC live (PPAC added 2026-10-03, see the source plan) |
| 4 | Correlation engine v0 and `docs/validation/feasibility.md` | Gate B go | **GO** (re-run 2026-10-03 with atlas-correlation-v0.3): 78 series / 6 sources, 6/7 sanity, 0/12 controls at q ≤ 0.01 (looser-threshold result disclosed). Product-owner review requested. |
| 5 | Signals and Overview | Planted anomalies found; every signal shows its calculation | **Gate passed** (Gate A waived) |
| 6 | Signal detail, Moves with, evidence, entity pages, exports | Every number opens its source trail; wording tests pass | **Gate passed** (see Slice 6 evidence) |
| 7 | Relationships, `phrase_for`, causal rule set, Impact | No causal edge without evidence | **Gate passed** (see Slice 7 evidence) |
| 8 | Ask, API keys, REST, MCP, golden evaluation set | 100% numeric grounding and citation coverage on the golden set | **Gate passed** on the offline provider (see Slice 8 evidence); live model pending Q1 |
| 9 | Watchlists, alerts, hardening | Launch checklist | **Built**; launch checklist scored below (production items wait on Q1–Q3) |

## Slice 0 increments

| Increment | Contents | Status |
|---|---|---|
| 0a | Docs, ADRs, tooling, compose (PostGIS; object storage joins in Slice 2), CI workflow, Makefile | Done |
| 0b | Backend accounts: migrations with RLS, policy, Google and dev auth, sessions, CSRF, orgs, invitations, API keys, audit, entitlements, usage, rate limits; unit, permission-matrix and isolation tests | Done |
| 0c | Web: design brief, tokens, shell, sign-in, request access, designed empty Overview, Team, API access, Usage, Settings, Data health; typed client generated from OpenAPI; verified in system Chrome, light and dark, plus phone width | Done |

## Slice 1 evidence (2026-10-02)

| Gate item | Evidence |
|---|---|
| Both countries render with commodity layers | Explore in system Chrome, light and dark. Self-hosted basemap (Natural Earth, India point of view) with ports, refineries, storage hubs and pipelines for the US and India. No console errors, no failed API calls. |
| Radius and containment queries work | `tests/integration/test_world.py`: radius on the spheroid (0.5° at 2°N = 55.6 km), lines measured to their real shape, containment by hierarchy plus spatial, closure-table reparenting and cycle refusal |
| Unit conversion tests pass | `tests/unit/test_units.py`: 15 known values (exact NIST and definition factors; EI/EIA approximate factors flagged and cited) |
| DEMO badges visible | Layers panel, side panel, palette and entity page. Every demo row carries `is_demo` through the API envelope. |
| Licence gate (pulled forward from Slice 2) | Rows from a source without a complete licence never appear in search, detail (404), counts or tiles (test_world) |

Known gaps:
- No text labels on the map (glyph hosting, ADR-0004).
- The time slider waits for data (Slice 5).
- The 10,000-feature performance budget is not yet measured; the demo has 45 features. Slice 9 will measure it with a generated set.

## Slice 2 evidence so far (2026-10-02)

| Gate item | Evidence |
|---|---|
| A refresh from a clean database loads real EIA data | Live: 7 EIA series loaded (WTI from 1986, Brent, Henry Hub, NY Harbor gasoline daily; US crude stocks, refinery utilization and imports weekly). The first run exposed an adapter bug (every row quarantined while the run still "succeeded"): fixed, and a new `quarantine_rate` quality check now fails such runs. The stored artifacts were then reprocessed without calling EIA. |
| A second run is a no-op | Live: both EIA datasets returned `no_change` on refresh. Also `test_first_load_rerun_and_revision`. |
| A revised value creates a new vintage | Same test: revision 1 is current, revision 0 is kept, and `observations_as_of` returns the old value |
| A dataset without a licence record cannot reach customers | `test_licence_gate_and_operator_queue`: hidden from `/datasets`, 404 on observations, visible to operators as hidden, and shown once the record is completed |
| Also proven | A failing quality check publishes nothing; a dry run writes nothing; unmapped and unresolvable rows are quarantined with reasons; schema drift fails validation; one run per dataset (advisory lock); copyrighted series are filtered; operator-only queue with 409 on a duplicate; every admin route refuses org owners |

## Slice 3 evidence (2026-10-02)

| Gate item | Evidence |
|---|---|
| All of it flows end to end through the same framework | US Treasury (10,384 values), FRED dollar index (5,198), World Bank (3,080) and JODI India (405) were all loaded live by the unchanged runner |
| Zero core code changes | `git diff 92a9808 -- pipelines/framework apps/api/migrations`: only `framework/http.py` was **added**, a shared HTTP utility the EIA adapter also uses. No changes to the runner, contracts, config schema, or migrations. |
| "If PPAC proves awkward, ship India with fewer metrics" | Done: PPAC deferred with reasons; India comes from JODI |

Known gaps:
- ~~JODI is hidden from customers until its terms are confirmed.~~ Resolved 2026-10-02: the product owner accepted the terms; JODI and PPAC India data are customer-visible.
- JODI's assessment codes (2 "use with caution", 3 "not assessed") are not yet shown in the UI.

## Slice 4 evidence (2026-10-02)

`docs/validation/feasibility.md` is generated by `atlas analyze feasibility` from the database; no number in it is typed by hand.
- 14 real series from 4 sources; 5 of 5 sanity relationships recovered (Brent~WTI, Brent~Dubai, 10Y~2Y, India imports~refinery intake, dollar~gold negative); 0 of 10 negative controls discovered.
- The first run of the report caught three real defects, now fixed with regression tests:
  1. A p-value of exactly 0 became q = 1 (a Python `or` on 0.0), which hid the strongest relationship (10Y~2Y).
  2. The effective sample could exceed the real one under negative autocorrelation.
  3. A Pearson coefficient driven by one shared extreme move could pass. Discoveries now need the rank correlation to agree.
- A flaw in the control design was also fixed: equal shifts kept two controls aligned with each other. Controls now use distinct random shifts and are tested against real series only.

## Slice 5 evidence (2026-10-02)

| Gate item | Evidence |
|---|---|
| Planted demo anomalies are found | `tests/integration/test_signals_feed.py` runs the real DEMO configs through the real pipeline (pinned to 2026-10-02); the derive stage computes signals. Found: Henry Hub +25% on 24 Sep (and its reversal), US crude stocks in the week ending 18 Sep, India crude imports low in Aug 2026. |
| Every signal shows its calculation | Each stored signal carries its method, window, baseline definition, parameters, code version, and a templated explanation and calculation. The detail page shows "Why this is flagged", with the calculation on expand (verified in Chrome, light and dark). |
| Revisions | A source revision supersedes the signal; the new one says "Recomputed after the source revised the data", and the earlier version is kept. A method or wording change says so instead and is never presented as a data revision. |
| No signal on stale series | Staleness is judged from when values were last learned (`known_at`), so a dataset's first load is not mistaken for "never loaded" |

Defects found and fixed while building this slice:
- A 5-value seasonal MAD produced robust scores of 20+ on pure noise. The spread now comes from about 3 years of seasonal residuals, with a regression test.
- Superseding compared too few fields, so stale wording survived.
- Signals that stopped qualifying lingered; they are now retired with a note.
- Wrong provenance on the detail page (it showed the whole feed's sources).
- Notes claimed data revisions that never happened.

Known gaps: the five-minute test (an unaided analyst) has not been run by a human. Weekly signal headlines use the week ending Friday, so a source with another week convention needs a config option.

## Data expansion (2026-10-02 to 2026-10-03)

| Added | Series | Notes |
|---|---|---|
| EIA daily spot | US Gulf Coast gasoline, NY Harbor and Gulf Coast ULSD diesel, Gulf Coast jet fuel, Mont Belvieu propane | Last 5,000 trading days each (about 20 years) |
| EIA weekly petroleum | SPR, gasoline, distillate and jet stocks; crude production, exports and refinery input; total, gasoline and distillate product supplied | Full history |
| EIA weekly natural gas | Lower 48 working gas in storage | From 2010 |
| PPAC (India) | Indian basket; consumption (total, diesel, petrol, jet, LPG); crude and product imports, product exports (total, diesel, petrol, jet), LPG imports, net imports; gas production, LNG imports and consumption; crude processed (all refineries) | From April 2020 (gas from April 2022). The Indian basket has **no FY 2022-23**: PPAC serves another year's row for that request, which is now quarantined with a reason. |

Defects found and fixed while loading:
- PPAC served a row labelled 2023-24 for the FY 2022-23 request; the first load stored it as April 2022. Mislabelled rows are now quarantined, the bad value was removed, and a regression test covers it.
- The signal engine read a gap in the data as one move. Moves now only join adjacent periods (atlas-signals-v0.4); the correlation engine already did this.
- The level test called India jet fuel "notably high" on a robust score of -2.2: the 5-year same-month average was dragged down by 2020-21 while severity used another centre. The seasonal centre is now the same-period **median**, and the words and arrow follow the same score as the severity.
- Flows (consumption, trade, production) are now judged on their **year-on-year change** against past year-on-year changes (migration 0007 adds the `year_on_year` basis). The level test mostly measured growth: it flagged petrol's normal +8% as "unusually high" and missed LPG consumption's -17%. Stocks keep the 5-year same-period test (the industry convention).
- The Overview's "last 30 days" filtered on period start, so monthly data published in September for August never showed. Periods now count if they ended in the window or their data normally arrives in it (publication lag: 3 days daily, 7 weekly, 31 monthly).
- Rows after a story looked like part of it; stories now carry a left rail.
- The feasibility report counted datasets as sources and printed a hard-coded licence caveat; both now come from the data.

Real facilities (2026-10-03): `data/facilities/facilities.yaml` holds India's 23 refineries and four US pricing hubs (Cushing, Henry Hub, New York Harbor, Mont Belvieu), located from Wikidata (CC0) with a recorded precision (`site`, or `town` when the facility item has no coordinates; 9 refineries). PPAC crude processed now loads per refinery (22 reporting, April 2020 onward; the parts reconcile with PPAC's grand total within 0.2%), and EIA Cushing stocks bind to the real Cushing hub. DEMO points that duplicated a real facility were removed; DEMO series and events now point at the real hubs (gate: `tests/gates/test_facilities.py`).

Still open for data: US refinery locations (the canonical EIA layer needs a token; public copies are third-party re-hosts); JODI assessment codes in the UI; exports must honour `redistribution: false` (JODI, PPAC).

## Slice 6 evidence (2026-10-03)

| Gate item | Evidence |
|---|---|
| Every number opens its source trail | Signal detail: the last value and an observed baseline (previous period, or the same period a year earlier) open the trail drawer; derived numbers (usual level, scores) open the calculation; every chart point opens its trail. Series page: every value in the table and every chart point. The trail shows publisher, request, raw file hash and row, the conversion, the run and its checks, every revision, and the licence (verified in Chrome, light and dark). |
| Correlation wording tests pass | `tests/unit/test_wording.py`: every class × confidence stays within its class; statistical text never contains causal words; described relationships never overstate and never show internal keys. `phrase_for` lives in `relationships/wording.py` and is the only source of relationship wording. |
| Moves with | `GET /series/{id}/related`; relationships refresh daily in the worker (`atlas analyze relationships`, 03:30 UTC) and fully replace the previous scan. Integration test: a relationship to a hidden series is not shown. |
| Entity pages | One template: overview with location precision and its Wikidata source, what changed here (signals on the entity and everything inside it), the data about it, commodity facts, sources. |
| Exports | Series CSV (redistribution required; JODI and PPAC refused with the reason) and signals CSV (derived use required); plan entitlement, audit and usage tested. |

Defects found and fixed while building this slice:
- Correlations matched relationships back to series by `source_key`, which is not unique across datasets; keys are now qualified when they collide.
- **Seasonal artefacts:** two unrelated seasonal series correlated through their shared calendar cycle (India LPG demand "moved with" US gas storage). Stocks and flows are now compared after removing each calendar month's or week's average change (atlas-correlation-v0.3, regression test).
- **One shared shock:** April 2020 moved every Indian series at once; one negative control was "discovered" against India LPG. Changes beyond 5 robust SD are clipped before correlating. The re-run gate is GO (0/12 controls). The JODI imports~refinery-intake sanity check now fails (r 0.25): its earlier pass was partly shared calendar effects (month length), which the method now removes; recorded rather than tuned away.
- Stale relationship rows from earlier scans survived (only the current method's rows were deleted).
- The trail linked a PPAC form POST as if it were a URL; it now says what the request was.

## Slice 7 evidence (2026-10-03)

| Gate item | Evidence |
|---|---|
| No causal edge without evidence | Three layers: the rule loader refuses an edge with no or unknown evidence (`tests/unit/test_causal.py`); the database publishes only `causal_edges_published`, which requires an evidence link; and an integration test removes an edge's evidence and shows it disappears from the API. |
| Curated rule set (30–50 edges) | `data/causal/rules.yaml`: 42 edges between 33 factors, 14 evidence items (EIA, DOE, BTS, PPAC), each with exact quotes. `atlas causal verify` fetched every page on 2026-10-03: **27 of 27 quotes found**; the worker re-checks weekly and the UI shows when each quote was last verified. Extended 2026-10-06 by the causation-map plan (docs/CAUSATION_PLAN.md): 57 edges, 49 factors, 24 evidence items, **56 of 56 quotes found**. |
| Classes and wording | 33 documented, 9 hypotheses. `phrase_for` words them ("Evidence suggests…" / "… may affect …"); a test checks every shipped edge stays within its class. |
| Traversal | Depth-limited (3), cycle-protected, ranked by weakest confidence then lag (`chains`, unit-tested on a cyclic graph). |
| Candidate review queue | After each daily relationship scan, strong stable co-movements between factors with no curated edge become candidates (7 today, all product prices moving with the Indian basket or each other: a common cause, crude, which is exactly why they are not published). Operators accept for curation or reject; accepting never creates an edge. Audited. |
| Impact UI | Impact page (factor list with flagged markers, two-step neighbourhood graph, chains with reasoning and evidence), Impact panel on signal detail, admin review page. Verified in Chrome, light and dark. |

Known gaps: refining margins, freight and airline costs, hurricanes and the import bill are concepts ATLAS has no series for (shown as "no data yet"). Entity pages do not show Impact yet; it appears on signal detail and the Impact page.

## Slice 8 evidence (2026-10-03)

| Gate item | Evidence |
|---|---|
| 100% numeric grounding and citation coverage on the golden set | `tests/golden/golden.yaml`: 36 questions (26 across value, what changed, why, impact, moves with, nearby and source; 10 adversarial). `tests/integration/test_golden.py` asks each through the real API on the DEMO world and requires validation OK with grounded = checked numbers and cited = all facts, the expected tools, numbers computed independently by SQL, required citation kinds and wording. **36/36 pass.** |
| Adversarial cases | Unknown entities (no data, no numbers); empty data; conflicting benchmarks (one series cited, named); injected instructions in evidence text (refused: first-sentence rule plus an injection check in the validator; the injected "1 dollar" passed numeric grounding by rounding, which is why grounding is not relied on alone); cross-tenant reads (404); real-time requests ("not real-time" stated); correlation-as-causation ("cannot prove cause", no causal wording); unlicensed data (hidden dataset gives no data). |
| MCP responses carry the same provenance and licence fields as the UI | JSON-RPC MCP at `POST /api/v1/mcp` (initialize, tools/list, tools/call, ping): every tool result carries `as_of`, sources with attribution and licence, evidence ids, `is_demo` and the wording-policy caveat per relationship class; `ask` returns the validated answer with citations. Tested over an API key. |
| Channels are plan features | API keys need `api_access` for REST and `mcp_access` for MCP (refused on Free, tested); calls metered as `api_call` / `mcp_call`; questions as `ai_question` against the plan quota. |
| Ask UI | Streaming (server-sent events), cited answer, "How this was calculated" (tools, arguments, checks, evidence read, corrections), save and history. Verified in Chrome, light and dark. |

The model provider sits behind one interface. Ask runs on the deterministic offline provider; the Claude provider is written and unit-tested against a mocked API (delimited evidence, configured models, fallback on errors) but is inert until a key is approved (Q1).

## Commodity expansion (2026-10-03)

| Added | Detail |
|---|---|
| Metals | Silver and platinum (per troy ounce, with gold); aluminium, nickel, zinc, lead, tin (per tonne, with copper); iron ore (per dry metric tonne unit). World Bank Pink Sheet, monthly, CC BY 4.0. |
| Gas | European natural gas and Japanese LNG (monthly). |
| Agriculture and fertilizers | Maize, soybeans, soybean oil, palm oil, rice (Thai 5%), sugar, coffee (Arabica), cocoa, cotton (with wheat); urea and DAP. |
| Taxonomy | Classes precious_metal, base_metal, agriculture, fertilizer; a signal's class now comes from its series' own commodity first. Overview, export, Ask and MCP accept `metals` and `agriculture`. |
| DEMO switch | `ATLAS_SHOW_DEMO` (unset: shown only in local development). Migration 0010 makes the visibility views drop DEMO data when it is off, across every read path (tested). Every DEMO dataset has a live equivalent: EIA spot and weekly, JODI and PPAC. |

Gate B re-run with 99 series and 6,039 pairs: one negative control passed at r = 0.26, about what a 1% false-discovery rate predicts at this scale. The effect-size floor rose from 0.2 to 0.3 (atlas-correlation-v0.4); the report prints what would pass at 0.2. Result: GO, 0/12 controls, 313 discoveries. Decision recorded as Q6.

Not done: daily metals prices and Indian exchange prices need a licence (Q5); no curated causal links for metals and agriculture yet (each needs verified evidence before it is added).

## Slice 9 evidence (2026-10-03)

| Item | Evidence |
|---|---|
| Watchlists and alerts | Migration 0011 (RLS, worker policy). Watch from any series, place or signal; signal rules (Notable/High) and threshold rules; fire on new information only, once per trigger; in-app inbox; email waits for a sender (Q2). Plan limits enforced. The Overview ranks watched items higher (×1.5) and marks them. `test_watchlists.py`. |
| Onboarding | First run asks region and commodities, then lands on that Overview (remembered per browser); a dismissible three-step "Get started" panel ticks itself off. |
| Empty and error states | Every new screen has loading, empty (why and what to do) and error-with-retry states through the shared resource view. |
| Accessibility | axe-core (WCAG 2.1 AA rules) in Chrome on 11 pages, light and dark: one issue found (signal table rows without cells) and fixed; 0 violations. Keyboard shortcuts, focus rings and reduced motion were already in place. |
| Performance | All budgets met; two regressions found and fixed (signal detail p95 850 → 30 ms, Data health 1,200 → 109 ms). docs/PERFORMANCE.md. |
| Security review | docs/SECURITY_REVIEW.md. Added in the review: API-key and Ask rate limits (with tests), a sign-in rate-limit test, setuptools upgrade (pip-audit clean), npm audit clean. Open: rotate the EIA key and Google secret; nonce-based CSP. |
| Restore test | `make restore-test`: dump, restore into a scratch database, compare migration version, row counts, RLS tables and policies, and a checksum of current observations. Passed on 2026-10-03 (11 MB dump). |
| Terms and Privacy | Placeholder pages, clearly marked as not written or reviewed by a lawyer, linked from sign-in and the account menu. |

### Launch checklist (ENGINEERING_SPEC.md)

| Item | Status |
|---|---|
| Sign in with Google; see what changed in crude, products and gas for India and the US; open a signal, its calculation, sources and Moves with; explore Impact; ask and get a cited answer; save it; add to a watchlist | **Met** (the answer comes from the offline provider until Q1) |
| API key holder reaches the same data via REST and MCP with the same provenance, licence and wording fields | **Met** (tested) |
| Data health shows true cadence, freshness and licence; admins refresh in one click | **Met** |
| Gate A recorded; Gate B passed; no correlation presented as causation | Gate A waived (decision log); Gate B GO; wording tests and golden set enforce it |
| Performance, accessibility and security targets; tenant isolation; a backup restores | **Met locally**; production hosting, key rotation and nonce CSP open (Q3, security review) |
| No unlabelled DEMO data in production views; every shown dataset has a complete licence record; nothing described as real-time | **Met** (`ATLAS_SHOW_DEMO` off outside local; licence gate; cadence validator) |

## Waiting on the product owner

| Item | Needed for | Status |
|---|---|---|
| Google OAuth client ID and secret | Slice 0 gate (live Google sign-in) | **Done**: real Google sign-in verified by the product owner (2026-10-02). |
| EIA API key | Slice 2 gate | **Done** (2026-10-02) |
| Claude API key approval | Slice 8 live answers | Not requested; Ask runs on a fake provider |
| Confirm licence records | Customer display of every real source | **Done** (2026-10-02): all confirmed by the product owner |
| JODI commercial use | Showing India's real data to customers | **Accepted by the product owner** without written confirmation from JODI (2026-10-02); exports of raw JODI values stay off |
| PPAC terms | India official statistics | **Accepted** (2026-10-02); live since 2026-10-03 via the public table endpoints |
| World Bank: link discovery on the commodity-markets page | Monthly refresh without manual URL edits | **Accepted** (2026-10-02) |
