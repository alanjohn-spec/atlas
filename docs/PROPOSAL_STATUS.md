# ATLAS causation map: what is built against the proposal

Status on 2026-10-10 (phases A-C done, phase D in progress: D10a-d done, D11 waits for the GEM download; what is left: `docs/COMPLETION_PLAN.md` > Remaining steps), against `ATLAS_Causation_Map_Proposal.docx` (the client's concept paper).
**Done** means live in the app with tests and cited evidence; **Partial** means part of what
the proposal describes; **Not started** means nothing built yet. Detail and numbers for every row
are in `docs/CAUSATION_PLAN.md`; every source and its licence is in
`docs/SOURCES_AND_LICENCES.md`; every endpoint is in `docs/API_MAP.md`.

**Where to find it** gives the screen first (sign in as the operator; personal-use data is
operator-only), then the main code. Screens, in the menu's order (renamed 2026-10-07 to follow the product's
flow): **Overview** (what ATLAS is, the benchmark scenario, each module's live numbers and links),
**Changes** (the signal feed), **Map** (`/explore`), **Why** (`/impact`, the causal graph), **What
if** (`/scenario`, the Scenario panel, the ranking and the replay table), **Admin** (operator
queues). Code paths are relative to the repo:
`core/` = `packages/atlas_core/src/atlas_core/`, `web/` = `apps/web/src/`.

## Layers (proposal section 3)

| Proposal item | Status | What exists | What is missing | Where to find it |
|---|---|---|---|---|
| 1. Trigger events | Partial | Chokepoint closures (Hormuz, Bab el-Mandeb, Malacca, Suez) with share and duration; **supply shocks**: a production outage in any of 70 producing countries (a share of its latest production), an outage of any of the 60 largest operating oil pipelines starting in a producer (GEM capacity, flow assumed 50-100%), an OPEC+ cut (delivered 50-100%, never offset by spare); **product shocks**: a refinery outage (any of 145 US and Indian refineries with a capacity), a hurricane on four Gulf Coast refinery regions, a fuel export ban (40 exporters, JODI); products sized physically, their price by direction only; reserve releases (lever); PortWatch disruptions on the map; traffic-drop checks; GDELT news watches | A product price size (needs the Harvey replay, F16); refinery capacities outside the US and India; sanctions as a shock | What if > Scenario > Close, or a shock. `core/causal/scenario.py` (Shock), `core/causal/scenario_service.py` (producers, oil_pipelines), `core/routes/disruptions.py`, `core/routes/news.py` |
| 2. Chokepoints, bypasses, sea routes | Done | 28 chokepoints, daily traffic since 2019; bypass pipelines (East-West, Habshan-Fujairah, SUMED); sea routing of every flow with added days | | Map > Chokepoints layer, Sea route button, Routes (crude imports via) shading. `data/routes/chokepoints.yaml`, `core/routes/sea.py`, `core/routes/exposure.py` |
| 2. Ports and terminals | Partial | 884 tanker ports with tonnage and country shares; 309 LNG import and export terminals worldwide with capacity and owners (GEM) | Oil terminal throughput and vessel limits; LNG terminals not yet tied to the routed LNG flows | Map > Ports and LNG terminals layers. `data/routes/ports.yaml`, `core/ontology/gem_lng.py` |
| 2. Refineries | Partial | 559 on the map: 463 from OpenStreetMap, 65 US refineries added from EIA at their town, 23 Indian from Wikidata, 8 DEMO. **Capacity**: every US refinery from EIA's Refinery Capacity Report 2026 (124, 18.16 million b/d; 57 map refineries matched, 65 added); every Indian refinery from PPAC (24, 267 Mt a year); every country's total from the Energy Institute (72 countries, operator only) | Capacity outside the US and India per refinery; crude slate and yields; some large sites missing (Ruwais, Yeosu, SK Ulsan, Dangote) | Map > click a refinery > Overview (Capacity, Capacity source); Map > Country data > Refining capacity. `scripts/generate_eia_refineries.py`, `core/ontology/eia_refineries.py`, `core/ontology/ppac_refineries.py`, `core/pipelines/configs/ei_refining_capacity.yaml` |
| 2. Pipelines | Done | 1,307 oil and NGL and 2,772 gas pipeline segments with routes, owners and capacity (GEM; gas in bcm a year) | Product pipelines (Colonial, Plantation) as named networks; gas pipelines not yet in the engine (no gas-flow routing) | Map > Pipelines layer; click one for owners. `core/ontology/gem_pipelines.py` |
| 2. Storage hubs, strategic reserves | Partial | 4 storage hubs; OECD commercial stocks used by the engine; **strategic reserves as a release lever**: the US SPR (rate from EIA's weekly SPR stocks, 13-day lead and 4.4 million b/d ceiling from DOE, capped by the latest stock) and India's ISPRL caverns (5.03-5.33 Mt, assumed full: fill not published) | Fujairah and Singapore stocks; other countries' reserves; an IEA collective action sized | What if > Scenario > Release reserves (two checkboxes), then "US SPR released" and "India's caverns released" under World. `core/causal/scenario.py` (Reserves), `data/causal/rules.yaml` (us-spr-to-world-supply, india-spr-to-world-supply) |
| 2. Producing basins | Partial | Production by country (JODI 71 countries, EIA for the rest) | Basin- and field-level assets with grades | Map > Country data > Crude production change |
| 3. Market: benchmarks, gas, freight proxy | Done | Brent, WTI, TTF, RBOB, heating oil; tanker and LNG shipowner shares as the freight stand-in; OPEC spare capacity | Freight rates and war-risk insurance as prices (paid data) | Compare; Changes; What if > Scenario > "Spare capacity used". `core/pipelines/configs/yahoo_energy_markets.yaml`, `eia_steo_spare_capacity.yaml` |
| 3. Country import dependence | Done | UN Comtrade crude (33 importers) and LNG (31) by origin, routed; cut-off and delayed shares per country | Products and LPG flows | What if > Scenario > "Who is hit, who gains" and "LNG". `core/causal/exposure_shares.py` |
| 3. Days of cover | Done | Days of oil cover for 56 countries: crude + products stocks over products demand a day, each country's latest credible month (JODI, tonnes); EU gas storage; OECD commercial stocks | The IEA's days of net imports (paid data); gas days of cover outside the EU | Map > Country data > Days of oil cover. `core/oil_cover.py`, `core/pipelines/configs/jodi_world_products.yaml` |
| 3. Policy gates | Partial | India's managed pump prices (both ways); India's fuel export duty (live, PPAC); Kerala's sales tax cited | Other countries' gates; subsidies sized; export bans elsewhere | What if > Scenario > India and Kerala ("India's duty on diesel exports"). `core/causal/scenario_service.py` (export_duty_step), `data/causal/rules.yaml` |
| Gas price (5) | Partial | **TTF and JKM** move with lost LNG: lost share of the gas the LNG-priced markets use (Energy Institute 2025: Europe and every country whose LNG is a tenth or more of its gas, 42 countries, 1,359 bcm; operator only) over a short-run demand elasticity of 0.05-0.38 (Bank of Italy QEF 941); Hormuz from Feb 2026 +20% to +83%; scored against TTF: March-June 2026 inside (+47%), September above (+132%, storage refill). **Nitrogen fertiliser price**: 70-90% of the gas move (gas's cost share, GAO, 2005 testimony): +16% to +66%; urea March-June inside (+49%), September below (-14%: most urea is made on cheaper gas or coal) | Farmers' fertiliser bills (no use by country loaded); storage as a buffer; Henry Hub (US gas is not LNG-priced) | What if > the world steps; LNG section, observed lines. `core/causal/gas_price.py`, `scripts/generate_ei_gas_config.py` |
| 4. Companies | Partial | 23 SEC-filing transport companies with fuel bills, ranked by extra cost per scenario; **8 US refiners** (lost margin when their refineries stop: own 10-K margin per barrel) and **6 US producers** (extra crude revenue at the scenario price), linked to 67 map refineries by EIA parent; **India's 3 oil marketing companies** (IOC, BPCL, HPCL: the crude rise on their petrol and diesel a held pump price leaves with them, 0-70% held; 14 refineries by PPAC operator); 6 shipowners; 1,235 pipeline owners (GEM, oil and gas) | LNG terminal owners (not loaded); refiners' margin under a crude shock (direction only until F16); Asian companies; chemicals, fertilizer | What if > Scenario > "Companies hit: extra fuel bill" and "Refiners and producers"; one place (a company lists its refineries, stopped or running); Map > pipeline > owners. `core/causal/companies_view.py`, `core/causal/energy_view.py`, `core/ontology/energy_companies.py`, `data/companies/fuel_users.yaml`, `data/companies/energy_companies.yaml` |
| 5. Consumers | Partial | Kerala (fishing, remittances, rubber), Tennessee (trucking, Memphis air cargo), India and US diesel; every US and Indian state's fuel users by sector or fuel, and every country's consumer template (UN), with their extra crude cost | Fertiliser sized; a diesel split where countries report none | What if > Scenario > India and Kerala, US and Tennessee; every US and Indian state: Does it reach one place? > Who uses the fuel. `core/causal/scenario.py`, `core/causal/state_fuel.py`, `core/causal/consumer_template.py` |
| 5. Substitutes that gain | Partial | Natural rubber (direction only) | Ethanol, EVs, coal-for-gas switching, sized | What if > Scenario > "Kerala rubber growers" |

## Coverage design (section 4)

| Proposal item | Status | What exists | What is missing | Where to find it |
|---|---|---|---|---|
| Computed routes | Done | Every Comtrade flow routed between each side's busiest tanker ports; closures rerouted with added days | | Map > Sea route button. `core/routes/exposure.py` (run by `atlas routes exposure`) |
| Country baselines everywhere | Partial | Production, trade, stocks for 71+ countries; routed imports for 33; refining capacity for 72 (EI, operator only) | Storage and consumption by sector for every country | Map > Country data (all layers). `core/country_measures.py` |
| Sub-national depth | Partial | Every US state and DC (EIA SEDS: petroleum use by sector, and transport by fuel) and every Indian state and UT (PPAC: petrol, diesel and all products sold), each with its extra crude cost a month by user group in Event -> one place; Kerala and Tennessee keep their curated paths | Consumer groups below sector level outside Kerala and Tennessee (fishing, trucking...); district level | What if > Scenario > "Does it reach one place?" > any state > "Who uses ...'s fuel". `core/causal/state_fuel.py`, `core/pipelines/configs/eia_seds_state_petroleum.yaml`, `ppac_state_sales.yaml` |
| Standard consumer template | Partial | Every country with UN energy data (221): households (cooking, heating, lighting), cars, road freight and buses, aviation, farming, fishing, power plants and petrochemicals, each from the oil the country reports that group using, with its extra crude cost a month; diesel a country does not split by sector is its own row | Fertiliser (gas-based: needs the gas price, item 12); a split for countries that leave most diesel unspecified (India 91%), e.g. a cited national end-use survey, labelled "estimated" | What if > Scenario > "Does it reach one place?" > any country > "Who uses ...'s fuel". `core/causal/consumer_template.py`, `core/pipelines/configs/un_energy_oil_use.yaml` |
| Ownership-driven companies | Partial | Pipeline owners linked to companies (GEM); US refineries linked to their owner (EIA parent corporation, reviewed list: 67 refineries, 10 companies); Indian refineries to IOC, BPCL and HPCL (PPAC operator: 14); GEM pipeline owners merged into those companies by a reviewed id list (213 holdings, 12 companies; the GEM duplicate is no longer offered as a place) | Private Indian refiners (Reliance, Nayara) and subsidiaries (CPCL, MRPL, NRL); terminal owners tied to listed companies | Map > pipeline > owners. `core/ontology/gem_ownership.py` |
| Special-channels library | Partial | Remittances (Kerala), rubber substitution, LNG competition shown | More channels researched and cited | Why > graph, and the "Why" tab on map places. `data/causal/rules.yaml` |

## Engine and views (sections 5 and 6)

| Proposal item | Status | What exists | What is missing | Where to find it |
|---|---|---|---|---|
| Physical stage | Done | Supply lost, bypasses, spare capacity (and the part trapped behind Hormuz), stock draws | | What if > Scenario > World. `core/causal/scenario.py` |
| Market stage | Done | Price from the lost share and cited elasticities, plus a fitted stock effect (labelled) | Freight and insurance prices; gas price (no cited gas elasticity) | What if > Scenario > "World crude price (Brent)". `core/causal/scenario.py`, `core/causal/stocks.py` |
| Exposure stage | Done | Countries cut off, delayed, paying most; exporters stranded and gaining; companies' extra fuel bills | | What if > Scenario > "Who is hit, who gains", "Companies hit". `core/causal/scenario_service.py` |
| Scoring stage | Done | One ranked list of everyone a scenario reaches (about 1,300 rows for a Hormuz closure): countries (the crude cost of their oil use; routed cut-offs beside it), consumer groups (the template), US and Indian states, companies (extra fuel bill), exporters that lose (stranded exports) and gain (exports that still sail); each with $ a month, burden (% of a month of GDP or revenue), the channel, lag and confidence; filters: who, losers or gainers, size or burden, country | A region filter (no region data on countries yet); a yardstick for states (state GDP not loaded); lag and confidence vary little because most rows run through the world price | What if > Scenario > "Ranked: who is hit most". `core/causal/scoring.py` |
| Shortage kept apart from price | Done | Physical and price effects reported separately everywhere | | What if > Scenario > "Does it reach one place?" (physical, then price, then paths) |
| Event -> everywhere | Done | Ranked lists for crude, LNG and companies | A region and a horizon filter (the ranked list filters who, losers or gainers, size or burden, country) | What if > Scenario > "Who is hit, who gains", "LNG", "Companies hit" |
| Event -> one place | Done | Any country, US or Indian state, consumer group in a country, or company (the SEC fuel users and the 40 largest GEM owners of oil pipelines): physical, price, its bill, and every cited path; a company shows its extra fuel bill and the oil pipelines it owns in countries the closure strands, bypass pipelines marked as in use | Companies outside SEC filings and GEM ownership (Indian oil marketing companies: phase D) | What if > Scenario > "Does it reach one place?" (and the consumer-group picker under a country). `core/causal/place_view.py`, `core/causal/company_place.py` |
| Product overview | Done | The Overview explains the product to clients: Today (top changes, the benchmark Hormuz scenario), five numbered modules with live numbers and links into each view, replays and data health, and greyed "Coming soon" boxes for phases D-G | Event playbooks as Overview cards (G17) | Overview. `web/app/(app)/overview/overview.tsx` |
| Place -> upstream | Done | The "Why" tab on every map place | | Map > click a place > Why tab. `core/causal/service.py` (for_entity) |

## Validation (section 7.3)

| Proposal item | Status | What exists | What is missing | Where to find it |
|---|---|---|---|---|
| Replays | Done | Abqaiq 2019, Hormuz 2026 (three windows), Red Sea 2024 scored against Brent: 4 of 5 inside; misses explained | Suez 2021 (no EIA source); Russia 2022 out of scope (a risk premium, not a physical loss) | What if > "How the engine did on past events" (and Overview > Can you trust it?). `core/causal/replays.py` |

## Commercial layer (section 8)

| Proposal item | Status | Note | Where to find it |
|---|---|---|---|
| Alerts | Partial | Watchlist alerts on signals; news and traffic alerts for the operator | Watchlists; Admin > News watches |
| API | Partial | Every view is an API endpoint; personal-use data stays operator-only | API access screen; `docs/API_MAP.md` |
| Event playbooks, relative-value screens, signal feeds, backtests | Not started | On hold: several free sources (Comtrade, GIE, GFW, PortWatch, Yahoo) are personal-use only, and the compliance questions are open | |

## Data foundations (section 9)

| Proposal source | Status | Used | Where to find it |
|---|---|---|---|
| IMF PortWatch | Done | Chokepoints, ports, disruptions (personal use) | Map; Admin > Pipelines (`portwatch_chokepoints`) |
| EIA | Done | Prices, production, spare capacity, stocks, US diesel | Admin > Pipelines (`eia_*` datasets) |
| UN Comtrade | Done | Crude and LNG flows (personal use) | Admin > Pipelines (`comtrade_*`) |
| JODI, IEA, ministries | Partial | JODI; PPAC (India); IEA not used (paid) | Admin > Pipelines (`jodi_world_oil`, `ppac_*`) |
| Live vessel flows | Partial | GFW ships near 7 chokepoints, about four days behind (non-commercial); aisstream tested and rejected (no Gulf coverage) | Admin > Pipelines (`gfw_chokepoint_presence`); Map > click a chokepoint |
| Prices, freight, insurance | Partial | Benchmarks and futures; no freight or insurance prices | Compare |
| Companies | Partial | SEC filings; GEM ownership | Admin > Pipelines (`sec_fuel_costs`) |
| Consumer exposure | Partial | World Bank retail fuel prices; Kerala and Tennessee studies | Map > Country data > Diesel price |
