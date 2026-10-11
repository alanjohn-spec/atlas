# ATLAS handoff (continuation brief)

Last updated 2026-10-11 (phase D done but D11; phase E started: the gas price). Read this first, then
`docs/COMPLETION_PLAN.md` (what to build next), `docs/PROPOSAL_STATUS.md` (what is built against
the client's proposal, and where to find it), `docs/CAUSATION_PLAN.md` (the detailed log of every
increment, with numbers), `docs/SOURCES_AND_LICENCES.md` and `docs/API_MAP.md`.

## 1. What ATLAS is now

A commodity-intelligence app (FastAPI + PostGIS + Next.js) turned, over 2026-10-05/06, into the
client's "causation map" (`~/Downloads/ATLAS_Causation_Map_Proposal.docx`): a chokepoint closure
propagated through cited links to world prices, countries, companies and consumers, every number
a range, every link cited, misses against history kept and explained. Personal use for now.
The menu follows the product's flow: Overview (what ATLAS is, today's changes, the benchmark
scenario, each module with live numbers, Coming next), Changes, Map, Why, What if, Compare, Ask,
Watchlists.

## 2. Standing rules from the owner (still in force)

- Build in this repo only; never touch another repository.
- Never use a Claude/Anthropic API key without the owner's approval.
- Personal-use data is visible to the operator only, never to customers, API keys or MCP.
- Work autonomously; commit and push when a piece is done; refresh the shared app.
- **After every push, watch GitHub CI to green** (`gh run watch`). Local checks passing is not
  enough: CI was red for two days unnoticed (missing type stubs, tests reading the local `.env`).
- Plan, build in reviewable increments, verify in Chrome in light and dark, update the docs in
  the same change, report honestly (misses, gaps, what was not verified).

## 3. Running it

| What | How |
|---|---|
| Database | Docker container `atlas-db-1` (PostGIS) on localhost:5434; migrations at **0022** (`make migrate`; after 0022 re-run `atlas routes exposure` so the fleet row exists) |
| API (local) | `kill $(lsof -tiTCP:8100 -sTCP:LISTEN); (set -a; . ./.env; set +a; nohup .venv/bin/uvicorn --factory atlas_api.main:app --port 8100 > .cache/api-local.log 2>&1 &)`. No `--reload`: restart after backend changes |
| Web (local) | Next.js dev on :3100 (`make web`); proxies `/api/*` to :8100 |
| Worker | `make worker` (or `nohup .venv/bin/atlas worker > .cache/worker.log &` with `.env` loaded). Runs dataset schedules, alerts, news count (01:20 UTC), events (07:30 and 17:30), publishes confirmed news spikes. Reads dataset configs only at start: **restart it after adding a dataset** |
| Shared copy | `scripts/share.sh` (API :8101, web :3101, Cloudflare quick tunnel). The address is random and **dies when Cloudflare retires the quick tunnel**; Chrome may also flag new `trycloudflare.com` addresses as dangerous (a sign-in form on an anonymous domain). Fix: a named tunnel on the owner's domain (plan item 18). Stop it before re-running (ports 8101/3101 must be free) |
| Shared copy, refresh | After a web-only change, keep the shared API (sessions survive): `cd apps/web && ATLAS_NEXT_DIST=.next-shared-new ATLAS_API_ORIGIN=http://localhost:8101 npx next build`, `git checkout -- apps/web/tsconfig.json` (the build rewrites it), stop :3101, swap `.next-shared-new` into `.next-shared`, then `ATLAS_NEXT_DIST=.next-shared ATLAS_API_ORIGIN=http://localhost:8101 nohup npx next start -p 3101`. After a backend change also restart :8101 with the environment `scripts/share.sh` sets (a new session secret signs everyone out) |
| Checks (all must pass) | `export PATH=/usr/bin:/bin:/usr/sbin:/opt/homebrew/bin:/usr/local/bin && set -o pipefail && make api-client && .venv/bin/ruff check . -q && .venv/bin/ruff format --check -q . && .venv/bin/mypy && env -i HOME=$HOME PATH=$PATH .venv/bin/pytest -q && (cd apps/web && npx tsc --noEmit -p . && npx eslint . --quiet)` |
| CI | `.github/workflows/ci.yml`: api (lint, mypy, migrations up/down/up, pytest, pip-audit), web (tsc, eslint, build, npm audit), secrets (gitleaks with `.gitleaks.toml` + `.gitleaksignore`) |
| Push | `GIT_TERMINAL_PROMPT=0 timeout 90 git push -q` (gh credential helper) |
| Browser checks | Playwright with system Chrome (`chromium.launch({ channel: 'chrome' })`), dev-login as the operator, `localStorage atlas-theme` = light/dark |
| Evidence | `atlas causal verify` re-reads every cited quote from its URL: **81 of 81** found (2026-10-07) |

Keys live only in `.env` (git-ignored): EIA, Comtrade (primary, secondary), GIE, aisstream
(unused: no Gulf coverage), GFW. `Settings` rejects unknown `.env` keys: declare a new key in
`core/config.py` before adding it.

## 4. Gotchas that cost time

- `Settings()` reads the repo `.env`; tests must build `Settings(_env_file=None, ...)` or CI fails.
- Dev tools and type stubs belong in `requirements-dev.txt` (CI and `make setup` share it).
- gitleaks reads any `key:`/`source_key:` field with an id as a credential: allowlisted for
  PortWatch, SEC and OSM ids in `.gitleaks.toml`. Check new id formats before pushing.
- GDELT's search API throttles (429, empty replies): ATLAS reads its 15-minute event files.
- PIB (pib.gov.in) answers 403 to non-browser clients: cite a reachable source of the same words.
- Overpass (OSM) times out often: the generator retries; re-run if it fails.
- GEM's gas pipeline routes are not in the GGIT workbook: they are in the GIS zip of the second
  download (`~/Downloads/gem-download new.zip`), extracted to `.data/gem`.
- The Energy Institute's site answers 403 to scripts (Cloudflare): its workbook was fetched once
  through Chrome (Playwright, a link click) into `.data/ei`; the dataset reads the file. Its
  terms allow private use only, so the data is operator-only (`ei-personal-use`).
- EIA's international API has no refining capacity (activity "Capacity" is electricity only).
- `atlas seed refineries` and `atlas seed facilities` reset refinery metadata, so each re-applies
  the capacities it touches at the end (refineries: EIA then PPAC; facilities: PPAC).
- Owner-downloaded files (GEM, EIA refcap, Census gazetteer, PPAC, EI) live in `.data/` (git-
  ignored); the generated YAML under `data/facilities/` is what is committed and loaded.
- Refreshing the shared copy without a new tunnel address: build into a spare dist directory
  (`ATLAS_NEXT_DIST=.next-shared-new`), stop :3101 and :8101, swap the directory in, start both
  as `scripts/share.sh` does with the URL from `.cache/share/tunnel.log` (users sign in again: a
  new session secret). Building into a new dist dir edits `apps/web/tsconfig.json`: revert it.
  The dist dir must be git-ignored (`.next-shared*/`): Tailwind scans every file git does not
  ignore, and on 2026-10-07 an unignored build dir fed binary junk into the dev server's CSS,
  so every local page returned 500 until `.next` was cleared and the dev server restarted.
- `curl` with `[]` in a URL needs `-g`. SQLAlchemy `text()` will not bind `:x::type`: use CAST.
- SEC: one sign-flipped fact (Southwest 2007 fuel -$2.69bn) and BNSF's revenue tag holding another
  line are handled in code; check new filers for the same.
- Screenshots: run Playwright from the scratchpad, never from the repo (files land in cwd).
- A dataset's metric `kind` must be one of physical_flow, stock, price, index, rate, activity;
  a `price` kind needs a `price:` block on its series.

## 5. History of the causation-map build (2026-10-05 to 07)

Commits are on `main` (`git log`). In order:

1. Proposal reviewed; free-data research; `docs/CAUSATION_PLAN.md` written (increments A1-F20).
2. Physical layer: 28 PortWatch chokepoints with daily transits; 870 tanker ports; PortWatch
   disruptions as events; GEM oil pipelines (1,307) and owners; JODI for 71 countries; EIA
   international production; World Bank retail fuel prices; GIE EU gas storage and LNG.
3. Routing: searoute graph; UN Comtrade crude (33 importers) and LNG (31) by origin, routed
   between each side's busiest tanker ports; route exposure and closures per chokepoint.
4. Engine: typed, parameterised edges with cited ranges; Monte Carlo propagation physical ->
   market -> exposure -> consumers; Hormuz, Bab el-Mandeb, Malacca, Suez; spare capacity (and the
   part trapped behind Hormuz); stock draws; India (gated pump price) and Kerala (fishing,
   remittances, rubber); US and Tennessee (trucking, Memphis air cargo).
5. Views: Event -> everywhere (crude and LNG, who is cut off, delayed, pays, gains); Place ->
   upstream ("Why" tab); Event -> one place (any of 73 countries or a state).
6. Replays against Brent: Abqaiq 2019, Hormuz 2026 (three windows), Red Sea 2024. Stock effect
   fitted on 2010-2025 EIA data (labelled as fitted): Sep 2026 moved inside, Aug 2026 moved below;
   4 of 5 inside, misses explained.
7. Event detection: PortWatch transit-drop check; GFW ships near 7 chokepoints (no earlier warning
   than PortWatch on the 2026 closure); GDELT news watches, 56 spikes waiting for the operator.
8. Companies: 23 SEC-filing transport companies, extra fuel bill per scenario.
9. Gates: India's fuel export duty (PPAC, live since 27 Mar 2026), Kerala's sales tax cited.
10. Assets: 463 OpenStreetMap refineries (GEM has no refinery tracker), 309 GEM LNG terminals.
11. CI repaired (it had never passed); worker running; `docs/PROPOSAL_STATUS.md` and
    `docs/COMPLETION_PLAN.md` written.
12. Phase A (2026-10-06/07): gas pipelines from GEM (2,772 segments, owners: companies now 1,235),
    on the one Pipelines toggle, gas in orange. Refinery capacity: US from EIA (124 refineries,
    65 added at their town), India from PPAC (24), every country from the Energy Institute (72,
    operator only); a Refining capacity country layer. Days of oil cover for 56 countries from
    JODI crude and products (new dataset jodi_world_products), a country layer. Strategic
    reserves (US SPR, India's ISPRL caverns) as a release lever in the scenario engine.
13. Phase B (2026-10-07): every US state (EIA SEDS, by sector) and Indian state (PPAC, by fuel)
    in Event -> one place, with each user group's extra crude cost a month. The consumer
    template for every country from UN energy statistics (221 countries), same view.
14. Phase C (2026-10-07): shocks beside closures (production outage, pipeline outage, OPEC+ cut,
    refinery outage, Gulf Coast hurricane, fuel export ban); the scoring stage (one ranked list,
    GDP from the World Bank as the yardstick); Event -> one place for companies and consumer
    groups.
15. Overview rebuilt (2026-10-07, owner's request, for clients seeing the product): it now says
    what ATLAS is, shows Today (top changes; the benchmark Hormuz closure from February 2026
    prices with the hardest hit), "How ATLAS works" as five numbered modules with live numbers
    from the same endpoints as the pages they open, "Can you trust it?" (replays, data health)
    and "Coming next" (greyed). The menu follows that flow: Overview, Changes (the old Overview
    feed, `/changes`, no first-run gate), Map (`/explore`), Why (`/impact`, the graph only),
    What if (`/scenario`, the Scenario panel and replays moved off Impact), Compare, Ask,
    Watchlists. Shortcuts g n (Changes) and g s (What if) added. A viewer who is not an operator
    sees no personal-use data on it (checked 2026-10-08 with a non-operator account): no
    chokepoints layer (a dash), no routed cut-offs or stranded exporters, so the hardest hit are
    US airlines, not Iraq and Kuwait; 3 of 4 replays (the Red Sea one needs PortWatch).
16. Phase D, first part (2026-10-10): 8 US refiners and 6 US producers
    (`data/companies/energy_companies.yaml`), every figure quoted from the company's 2025 10-K
    into the rule set and refused on load if the number is not in its quote; revenue from SEC
    XBRL (`sec_energy_companies`); 67 US map refineries linked to their owner by EIA's parent
    corporation (a reviewed list, no name matching). A refinery outage or hurricane costs each
    owner its gross margin on the stopped runs; producers gain crude revenue from the price
    move; both in the ranking, the new "Refiners and producers" table and a company's place
    (its refineries, stopped or running). 109 of 109 quotes verified.
17. Phase D, D10c (2026-10-10): IOC, BPCL and HPCL with their petrol and diesel sales and
    rupee revenue from their own reports (quoted; Indian digit grouping matched), the crude
    rise a held pump price leaves with them (0-70% held, from the India diesel pass-through), a
    step beside the India gate, and their 14 refineries by PPAC operator. The World Bank's
    official exchange rate is now loaded for 205 countries (WDI). 117 of 117 quotes verified.
18. Phase D, D10d (2026-10-10): GEM pipeline owners merged into the energy companies by a
    reviewed id list (213 holdings, 12 companies); `atlas seed owners` re-applies them.
19. Phase E, E12 (2026-10-11): the gas price where LNG sets it (TTF, JKM), a world step: lost
    LNG over the LNG-priced market's gas use (EI, 42 countries) over a cited short-run demand
    elasticity; scored against TTF in 2026 (March-June inside, September above, kept). Then the
    nitrogen fertiliser price (0.7-0.9 of the gas move), scored on World Bank urea.
20. Phase E, E13 (2026-10-11): freight pressure, tanker-days against normal from ATLAS's own
    routing (migration 0022), checked by direction on tanker owners' shares.
21. Phase E, E14 (2026-10-11): every country's pump gate, its measured 2020-22 diesel
    pass-through (123 countries), in Event -> one place.
22. Phase E, E15 (2026-10-11): substitutes (ethanol, EV sales, coal for gas) as cited,
    direction-only steps. Phase E is done.
23. Phase F, F16 (2026-10-11): Libya 2011 and Harvey 2017 replayed (both above, kept), the
    2022 SPR release listed; 4 of 7 replayed inside. EIA world production now from 2010.
24. Leftovers and G17 (2026-10-11): the ranking's region filter (World Bank regions), the
    Overview's hit-hardest link opens by burden, four chokepoint playbooks on the Overview,
    What if opens a closure from `?closed=`; the scenario went from 5.4 s to 0.7 s.
25. Phase D, D11 (2026-10-11): 7,055 oil and gas fields from GEM with output and owners, a map
    layer, a field-outage shock and owners' lost crude sales. Phase D is done. A BEA API key is
    in `.env` (`ATLAS_BEA_API_KEY`, declared in `core/config.py`) for US state GDP.
26. US state GDP (2026-10-11): BEA adapter and `bea_state_gdp` config built and tested, the
    ranking's state burden wired; not loaded, BEA answered 504. Run
    `atlas pipeline run bea_state_gdp` when BEA answers (it can take minutes). The BEA licence
    record waits for the owner's review (operator-only until then).
27. Farmers' fertiliser bills (2026-10-11): FAOSTAT nitrogen use (bulk download, new
    FaostatBulkAdapter), priced as urea, in the ranking and Event -> one place. FAO licence
    waits for the owner's review (operator-only).
28. LNG export terminal outages (2026-10-11): a shock for any operating export terminal into
    the gas price step; two terminal playbooks on the Overview; What if opens from
    `?lng_terminal=`.
29. Fuel export bans as events (2026-10-11): `data/events/export_bans.yaml` (4 cited bans, Russia
    and China), `atlas seed export_bans`; the export-ban shock now runs for Russia on a cited 2022 total, and
    its explanation lists past bans. Rule set 2026-10-11.7.

## 6. Where things stand and what is next

- All work committed and pushed; CI green; tree clean.
- **Phase A done 2026-10-07** (gas pipelines, refinery capacity, days of cover, strategic
  reserves). Open from A: an IEA collective action is not sized; EI's India refining capacity
  disagrees with PPAC's by about 8% (unexplained); whether each country's JODI stocks include
  government stocks is unresolved (the US figure sits between EIA's commercial and
  commercial-plus-SPR); days of cover is not yet an engine input.
- **Phase B done 2026-10-07** (every US and Indian state's fuel users; the consumer template
  for every country), waiting for the owner's review. Open from B: fertiliser is not sized (gas
  price, item 12); countries that leave most diesel unspecified (India 91%) show it as its own
  row, with no estimated split; Indian states are by fuel, not sector (PPAC has no sector split
  by state); industry in Texas and Louisiana is mostly gas-priced feedstock, so its crude cost
  is an overstatement (stated on the page).
- **Phase C done 2026-10-07** (supply and product shocks, the scoring stage, one place for
  companies and consumer groups), waiting for the owner's review. Open from C: product prices
  are direction only (no cited response; the Harvey replay in F16 is to give one); a refinery
  outage's crude effect is sized at world level and likely overstates Brent for a regional
  outage; pipeline flow is assumed 50-100% of capacity and OPEC+ delivery 50-100% (stated);
  refinery capacities exist only for the US and India; the ranking has no region filter and no
  state yardstick; C9's company view has no unit test (database-bound; checked through the API
  and in Chrome).
- **Overview and menu revised 2026-10-07** (history item 15), waiting for the owner's review.
  The Overview's "hit hardest" sorts by burden while the What if ranking opens sorted by size
  (the reader switches to Burden there); the Overview has no unit test (a page of existing
  endpoints; checked in Chrome light and dark, at 1440 and 390 px).
- Everything left is in `docs/COMPLETION_PLAN.md` > **Remaining steps** (phases D-G, step by
  step, the leftovers from A-C and the Overview, and the owner's actions in order).
- **Phase D in progress (2026-10-10)**: D10a US refiners, D10b US producers, D10c Indian oil
  marketing companies and D10d owners to companies done (history items 16-18). Open from D so far: refiners under a crude shock are listed, not
  sized (margin direction needs product prices, F16); ExxonMobil and Chevron file no margin per
  barrel, so their refinery outages are not sized; owners outside the 14 companies (Pemex Deer
  Park, Kinder Morgan, Shell, Motiva/Aramco, Citgo...) have no figures; producer revenue is gross
  of hedges, royalties and the discount to Brent; Diamondback is left out (no quotable oil-a-day
  total in its 10-K).
- D10c open items: the OMCs' refining gain, LPG and tax cuts are not sized; an Indian refinery
  outage lists its owner without a loss (no margin per barrel loaded).
- E12 open: Gulf urea exports
  stranded by Hormuz are not modelled; storage is not a buffer in the gas step; Henry Hub is not moved (US gas is not LNG-priced).
- E13 open: freight rates and war-risk premiums are not priced; replacement voyages are not
  routed (why Hormuz reads as less tanker demand while owners' shares rose).
- E14 open: subsidy amounts (the IMF's site refuses scripts: the owner downloads its fossil fuel
  subsidies spreadsheet into `.data/imf`).
- F16 open: spare capacity is treated as instant and grade-blind (Libya); the hurricane's crude
  effect is world-level (Harvey); no product-price size is fitted (one event).
- Next: phase G needs the owner (G17 commercial licences, G18 hosting); D11 fields once the owner downloads GEM's Global Oil and
  Gas Extraction Tracker (and its licence is checked).
- Owner actions open (2026-10-11; the owner chose to skip 3 and 4 for now): download the IMF
  subsidies spreadsheet (`.data/imf`) and the RBI handbook's GSDP table 21 (`.data/rbi`), both
  refused to scripts; (BEA and FAO licences confirmed 2026-10-11; the BEA key is activated, but BEA's API
  answered 503/504 on 2026-10-11, so `atlas pipeline run bea_state_gdp` is still to run); a fixed address
  (hosting); rotating the Google client secret before others sign in; commercial licences, to be
  entered later through an admin licence page (see COMPLETION_PLAN > Later), and the compliance
  review before anything is sold; review the 56 news spikes (Admin > News watches).
