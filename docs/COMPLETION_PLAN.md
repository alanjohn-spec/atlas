# Plan to finish the causation-map proposal

Written 2026-10-06, from `PROPOSAL_STATUS.md` (what is built) and the client's proposal.
Same rules as `CAUSATION_PLAN.md`: free data, personal use for now; every size cited or, where
ATLAS fits it, labelled as fitted and tested out of sample; each increment shipped, checked in
the browser (light and dark), CI green, docs updated, then stop for review.

## What is left

| # | Gap (proposal section) | How to close it | Data | Needs the owner? |
|---|---|---|---|---|
| 1 | Gas pipelines (3) | **Done 2026-10-06.** Load GEM's gas pipelines like the oil ones | GEM GGIT gas pipelines (downloaded) | No |
| 2 | Refinery capacity (3) | **Done 2026-10-07.** US: EIA Refinery Capacity Report, matched to the map's refineries by town and name. India: PPAC refinery-wise capacity. Everyone: Energy Institute country capacity (EIA's API has none), operator only | EIA, PPAC (public); EI (private use) | No |
| 3 | Days of cover (3) | **Done 2026-10-07.** Closing stocks / consumption per country, monthly | JODI (loaded) | No |
| 4 | Strategic reserves as buffers (3, 5) | **Done 2026-10-07** (the IEA collective action is not yet cited or sized). US SPR (EIA weekly) and India ISPRL (cited capacity) as a release lever in the engine | EIA, DOE, ISPRL | No |
| 5 | US and Indian states (4) | **Done 2026-10-07** (by sector in the US, by fuel in India: PPAC has no state sector split). Fuel use by sector for every state; the Kerala/Tennessee pattern becomes a template | EIA SEDS (US), PPAC state-wise sales (India) | No |
| 6 | Consumer template for every country (4, 5) | **Done 2026-10-07** with UN energy statistics as the weights (fertiliser waits for the gas price; India's unsplit diesel shown, not estimated). Eight endpoints (households by cooking fuel, road freight, aviation, farming, fishing, power, petrochemicals, fertilizer), each weighted from data and labelled "estimated" where the weight is national | World Bank WDI, Ember (power mix, CC BY), JODI product demand, FAO (fishing fleets) | No |
| 7 | More trigger types (3, 5) | Generalise the engine input from "closed chokepoints" to "a shock at a node with a size": refinery or pipeline outage (capacity from 1-2), OPEC+ cut, reserve release, hurricane (refineries in a region), export ban (a gate) | Built on 1-4 | No |
| 8 | Scoring stage (5) | One ranked list of every endpoint (countries, states, consumer groups, companies): magnitude x exposure share x size (population, GDP or revenue), with lag and confidence; filters for region, horizon, winners vs losers | Built on 5-7 | No |
| 9 | Event -> one place for companies and consumer groups (6) | Extend the place view to any company or consumer endpoint | Built on 6, 8 | No |
| 10 | Producers and refiners (4) | US refiners and producers from SEC filings (refining margin and production exposure); Indian oil marketing companies from cited annual reports; link GEM and OpenStreetMap owners to companies | SEC (public), company reports | No |
| 11 | Basins and fields (3) | Fields with owners and production, so an outage has an owner | GEM Global Oil and Gas Extraction Tracker | **Yes: one more GEM download** |
| 12 | Gas price (5) | A cited short-run gas demand elasticity, so LNG losses move TTF/JKM like crude losses move Brent; replay on 2026 TTF | Literature (to find), Yahoo TTF (loaded) | No |
| 13 | Freight (3, 8) | A freight-pressure index from ATLAS's own routing (tanker-days needed vs normal), checked against tanker-owner shares; war-risk premiums cited, not priced | Routing (built), Yahoo (loaded) | No |
| 14 | Gates beyond India (3) | Administered prices and subsidies by country; export bans as events | IMF fuel subsidy data, World Bank fuel prices (loaded) | No |
| 15 | Substitutes sized (5) | Ethanol, EVs, coal-for-gas switching with cited elasticities, beside natural rubber | Literature, EIA | No |
| 16 | More replays (7.3) | Use the new triggers: Hurricane Harvey 2017 (refineries), Libya 2011 (supply), the 2022 SPR release; Suez 2021 if a primary source is found | EIA (public) | No |
| 17 | Commercial layer (8) | For personal use now: event playbooks (pre-computed scenarios per chokepoint and terminal), a second-order signal feed. Relative-value screens and backtests after 8-10. Selling any of it needs commercial licences for Comtrade, PortWatch, GIE, GFW and Yahoo, and the compliance review | — | **Yes: licensing and compliance decisions** |
| 18 | Running it reliably | The shared link dies when Cloudflare retires the free tunnel; the worker stops when the Mac sleeps. A named tunnel (free Cloudflare account) or a small server fixes both | — | **Yes: a Cloudflare account or a server** |

Out of reach for free, and stated as such in the product: crude slates and product yields per
refinery, live tanker positions in the Gulf, freight and insurance prices, IEA data.

## Order

| Phase | Increments | Why this order | Rough size |
|---|---|---|---|
| A. Fill the physical layer | 1, 2, 3, 4 | Data in hand or public; everything later sizes from it | 1-2 sessions |
| B. Consumers everywhere | 5, 6 | The proposal's "place x sector" endpoints; the scoring stage needs them | 2 sessions |
| C. Engine generalised | 7, then 8, then 9 | New triggers reuse A; scoring ranks B's endpoints | 2-3 sessions |
| D. Companies | 10 (11 when the GEM file arrives) | Producers and refiners need A's assets | 1-2 sessions |
| E. Market depth | 12, 13, 14, 15 | Each needs research for a cited size; independent of each other | 2-3 sessions |
| F. Calibration | 16 | Replays need C's triggers | 1 session |
| G. Product | 17, 18 | Playbooks are scenarios saved from C; the rest waits on the owner's decisions | 1 session + decisions |

About 10-14 working sessions in all. Each phase ends with the status table, the plan and the
shared app updated.

## What the owner needs to do

1. Download GEM's **Global Oil and Gas Extraction Tracker** (same form as before) before phase D.
2. Decide on hosting before relying on the shared link: a free Cloudflare account (named tunnel,
   stable address) or a small server.
3. Before anything is sold: commercial licences for the personal-use sources, and the
   compliance review.
4. Keep confirming or dismissing news spikes (Admin > News watches) so the event history fills.

## Phase C plan (written 2026-10-07)

Three increments, each shipped, checked in Chrome light and dark, CI green, docs updated.

| Step | What | How it is sized | Shown where |
|---|---|---|---|
| C7a. Crude shocks (**done 2026-10-07**) | The scenario input becomes "a shock at a node with a size", alongside closures: a **production outage** in any producing country (a share of its latest production), an **oil pipeline outage** (any GEM pipeline with a capacity), an **OPEC+ cut** (a size in million b/d). Each feeds the same physical -> market -> exposure stages; spare capacity does not offset a cut (the cutters hold it back). | Production from JODI/EIA (loaded); pipeline capacity from GEM, with the flow as a stated 50-100% of capacity (GEM gives no flow); the cut as chosen, "as announced" | What if > Scenario: a "Shock" selector beside "Close" |
| C7b. Product shocks (**done 2026-10-07**; product prices direction only, see the log) | **Refinery outage** (any refinery with a capacity: the EIA and PPAC ones from A2), **hurricane** (every refinery with a capacity within a radius of a point, e.g. the US Gulf Coast) and **export ban** (a country's product exports from JODI). A product stage: the lost share of the region's product supply, net of what product stocks cover, moves product prices through a cited short-run demand elasticity. | Refinery capacities (A2); JODI product exports and stocks; elasticities from the literature, cited | Same selector; steps for products beside crude |
| C8. Scoring (**done 2026-10-07**; no region filter, no state yardstick) | One ranked list of every endpoint the scenario reaches: countries (cut-off share, extra crude bill), US and Indian states, consumer groups (the template), companies; each with magnitude (extra $ a month), size (GDP, revenue or the group's own bill), lag and confidence, and filters (region, winners vs losers). | Bills from B5/B6 and the companies view; GDP from World Bank WDI (to load) | What if > Scenario: "Ranked: who is hit most" |
| C9. One place for companies and groups (**done 2026-10-07**) | "Does it reach one place?" accepts a company (SEC fuel users, GEM owners) or a consumer group in a country, with its bill and the curated paths to it. | As C8 | What if > Scenario > Does it reach one place? |

Stop for the owner's review after C9.
