# ATLAS causation map: what is built against the proposal

Status on 2026-10-06, against `ATLAS_Causation_Map_Proposal.docx` (the client's concept paper).
Detail, numbers and sources for every row are in `CAUSATION_PLAN.md` and
`SOURCES_AND_LICENCES.md`. **Done** means live in the app with tests and cited evidence;
**Partial** means part of what the proposal describes; **Not started** means nothing built yet.

## Layers (proposal section 3)

| Proposal item | Status | What exists | What is missing |
|---|---|---|---|
| 1. Trigger events | Partial | Chokepoint closures (Hormuz, Bab el-Mandeb, Malacca, Suez) with share and duration; PortWatch disruptions on the map; traffic-drop checks (PortWatch tankers, GFW ships); GDELT news watches with operator confirmation | Field and pipeline outages, refinery fires, hurricanes, sanctions, OPEC+ decisions, reserve releases, export bans as scenario inputs |
| 2. Physical network: chokepoints, bypasses, sea routes | Done | 28 chokepoints, daily traffic since 2019; bypass pipelines (East-West, Habshan-Fujairah, SUMED); sea routing of every flow with added days | |
| 2. Ports and terminals | Partial | 884 tanker ports with tonnage and country shares | Terminal throughput and vessel limits; LNG terminals outside the EU (GEM gas tracker, owner to request) |
| 2. Refineries | Partial | 494 on the map: 463 from OpenStreetMap, 23 Indian from Wikidata with PPAC throughput, 8 DEMO | Capacity, crude slate and yields (only 34 tagged); some large sites missing (Ruwais, Yeosu, SK Ulsan, Dangote); US capacities from EIA not yet matched |
| 2. Pipelines | Done | 1,307 oil and NGL pipelines with routes, owners and capacity (GEM) | Product pipelines (Colonial, Plantation) as named networks |
| 2. Storage hubs, strategic reserves | Partial | 4 storage hubs; OECD commercial stocks (EIA) used by the engine | Fujairah and Singapore stocks; US SPR and India ISPRL as buffers in the engine |
| 2. Producing basins | Partial | Production by country (JODI 71 countries, EIA for the rest) | Basin- and field-level assets with grades |
| 3. Market: benchmarks, gas, freight proxy | Done | Brent, WTI, TTF, RBOB, heating oil; tanker and LNG shipowner shares as the freight stand-in; OPEC spare capacity | Freight rates and war-risk insurance as prices (paid data) |
| 3. Country import dependence | Done | UN Comtrade crude (33 importers) and LNG (31) by origin, routed; cut-off and delayed shares per country | Products and LPG flows |
| 3. Days of cover | Partial | EU gas storage; OECD commercial stocks | Days of cover per country |
| 3. Policy gates | Partial | India's managed pump prices (both ways); India's fuel export duty (live, PPAC); Kerala's sales tax cited | Other countries' gates; subsidies sized; export bans elsewhere |
| 4. Companies | Partial | 23 SEC-filing transport companies with fuel bills, ranked by extra cost per scenario; 6 shipowners; 575 pipeline owners (GEM) | Producers and refiners with sized exposure; Indian and Asian companies; chemicals, fertilizer |
| 5. Consumers | Partial | Kerala (fishing, remittances, rubber), Tennessee (trucking, Memphis air cargo), India and US diesel | The standard consumer template for every country; US states and Indian states |
| 5. Substitutes that gain | Partial | Natural rubber (direction only) | Ethanol, EVs, coal-for-gas switching, sized |

## Coverage design (section 4)

| Proposal item | Status | What exists | What is missing |
|---|---|---|---|
| Computed routes | Done | Every Comtrade flow routed between each side's busiest tanker ports; closures rerouted with added days | |
| Country baselines everywhere | Partial | Production, trade, stocks for 71+ countries; routed imports for 33 | Refining capacity, storage and consumption by sector for every country |
| Sub-national depth | Partial | Kerala and Tennessee | US states (EIA SEDS), Indian states (PPAC) |
| Standard consumer template | Not started | | Households, freight, aviation, farming, fishing, power, petrochemicals, fertilizer for every region |
| Ownership-driven companies | Partial | Pipeline owners linked to companies | Refinery and terminal owners (no GEM refinery tracker) |
| Special-channels library | Partial | Remittances (Kerala), rubber substitution, LNG competition shown | More channels researched and cited |

## Engine and views (sections 5 and 6)

| Proposal item | Status | What exists | What is missing |
|---|---|---|---|
| Physical stage | Done | Supply lost, bypasses, spare capacity (and the part trapped behind Hormuz), stock draws | |
| Market stage | Done | Price from the lost share and cited elasticities, plus a fitted stock effect (labelled) | Freight and insurance prices; gas price (no cited gas elasticity) |
| Exposure stage | Done | Countries cut off, delayed, paying most; exporters stranded and gaining; companies' extra fuel bills | |
| Scoring stage | Not started | | One ranked list: magnitude x exposure x size of who is affected, with lag and confidence |
| Shortage kept apart from price | Done | Physical and price effects reported separately everywhere | |
| Event -> everywhere | Done | Ranked lists for crude, LNG and companies | Filters by region, horizon, winners vs losers |
| Event -> one place | Done | Any of 73 countries or a state: physical, price and every cited path | Any company or consumer group as the place |
| Place -> upstream | Done | The "Why" tab on every map place | |

## Validation (section 7.3)

| Proposal item | Status | What exists | What is missing |
|---|---|---|---|
| Replays | Done | Abqaiq 2019, Hormuz 2026 (three windows), Red Sea 2024 scored against Brent: 4 of 5 inside; misses explained | Suez 2021 (no EIA source); Russia 2022 out of scope (a risk premium, not a physical loss) |

## Commercial layer (section 8)

| Proposal item | Status | Note |
|---|---|---|
| Alerts | Partial | Watchlist alerts on signals; news and traffic alerts for the operator |
| API | Partial | Every view is an API endpoint; personal-use data stays operator-only |
| Event playbooks, relative-value screens, signal feeds, backtests | Not started | On hold: several free sources (Comtrade, GIE, GFW, PortWatch, Yahoo) are personal-use only, and the compliance questions are open |

## Data foundations (section 9)

| Proposal source | Status | Used |
|---|---|---|
| IMF PortWatch | Done | Chokepoints, ports, disruptions (personal use) |
| EIA | Done | Prices, production, spare capacity, stocks, US diesel |
| UN Comtrade | Done | Crude and LNG flows (personal use) |
| JODI, IEA, ministries | Partial | JODI; PPAC (India); IEA not used (paid) |
| Live vessel flows | Partial | GFW ships near 7 chokepoints, about four days behind (non-commercial); aisstream tested and rejected (no Gulf coverage) |
| Prices, freight, insurance | Partial | Benchmarks and futures; no freight or insurance prices |
| Companies | Partial | SEC filings; GEM ownership |
| Consumer exposure | Partial | World Bank retail fuel prices; Kerala and Tennessee studies |
