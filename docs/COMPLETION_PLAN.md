# Plan to finish the causation-map proposal

Written 2026-10-06, from `PROPOSAL_STATUS.md` (what is built) and the client's proposal.

**Status 2026-10-07:** phases A, B and C are done (items 1-9), and the Overview and menu were
revised to explain the product to clients. Everything left, step by step, is in **Remaining
steps** at the end of this file; phase D is in progress (D10a-d done 2026-10-10; D11 waits for the owner's GEM download).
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
| 7 | More trigger types (3, 5) | **Done 2026-10-07** (product prices direction only). Generalise the engine input from "closed chokepoints" to "a shock at a node with a size": refinery or pipeline outage (capacity from 1-2), OPEC+ cut, reserve release, hurricane (refineries in a region), export ban (a gate) | Built on 1-4 | No |
| 8 | Scoring stage (5) | **Done 2026-10-07** (no region filter, no state yardstick). One ranked list of every endpoint (countries, states, consumer groups, companies): magnitude x exposure share x size (population, GDP or revenue), with lag and confidence; filters for region, horizon, winners vs losers | Built on 5-7 | No |
| 9 | Event -> one place for companies and consumer groups (6) | **Done 2026-10-07.** Extend the place view to any company or consumer endpoint | Built on 6, 8 | No |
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

| Phase | Increments | Why this order | Rough size | Status |
|---|---|---|---|---|
| A. Fill the physical layer | 1, 2, 3, 4 | Data in hand or public; everything later sizes from it | 1-2 sessions | Done 2026-10-07 |
| B. Consumers everywhere | 5, 6 | The proposal's "place x sector" endpoints; the scoring stage needs them | 2 sessions | Done 2026-10-07 |
| C. Engine generalised | 7, then 8, then 9 | New triggers reuse A; scoring ranks B's endpoints | 2-3 sessions | Done 2026-10-07 |
| (Overview) | Product map, menu renamed to the flow | Owner's request: explain the product to clients | — | Done 2026-10-07 |
| D. Companies | 10 (11 when the GEM file arrives) | Producers and refiners need A's assets | 1-2 sessions | **Next** |
| E. Market depth | 12, 13, 14, 15 | Each needs research for a cited size; independent of each other | 2-3 sessions | |
| F. Calibration | 16 | Replays need C's triggers | 1 session | |
| G. Product | 17, 18 | Playbooks are scenarios saved from C; the rest waits on the owner's decisions | 1 session + decisions | |

About 10-14 working sessions in all; about 6-8 remain. Each phase ends with the status table, the plan and the
shared app updated.

## What the owner needs to do

See the end of **Remaining steps** (kept there so there is one list).

## Phase C plan (written 2026-10-07; done)

Three increments, each shipped, checked in Chrome light and dark, CI green, docs updated.

| Step | What | How it is sized | Shown where |
|---|---|---|---|
| C7a. Crude shocks (**done 2026-10-07**) | The scenario input becomes "a shock at a node with a size", alongside closures: a **production outage** in any producing country (a share of its latest production), an **oil pipeline outage** (any GEM pipeline with a capacity), an **OPEC+ cut** (a size in million b/d). Each feeds the same physical -> market -> exposure stages; spare capacity does not offset a cut (the cutters hold it back). | Production from JODI/EIA (loaded); pipeline capacity from GEM, with the flow as a stated 50-100% of capacity (GEM gives no flow); the cut as chosen, "as announced" | What if > Scenario: a "Shock" selector beside "Close" |
| C7b. Product shocks (**done 2026-10-07**; product prices direction only, see the log) | **Refinery outage** (any refinery with a capacity: the EIA and PPAC ones from A2), **hurricane** (every refinery with a capacity within a radius of a point, e.g. the US Gulf Coast) and **export ban** (a country's product exports from JODI). A product stage: the lost share of the region's product supply, net of what product stocks cover, moves product prices through a cited short-run demand elasticity. | Refinery capacities (A2); JODI product exports and stocks; elasticities from the literature, cited | Same selector; steps for products beside crude |
| C8. Scoring (**done 2026-10-07**; no region filter, no state yardstick) | One ranked list of every endpoint the scenario reaches: countries (cut-off share, extra crude bill), US and Indian states, consumer groups (the template), companies; each with magnitude (extra $ a month), size (GDP, revenue or the group's own bill), lag and confidence, and filters (region, winners vs losers). | Bills from B5/B6 and the companies view; GDP from World Bank WDI (to load) | What if > Scenario: "Ranked: who is hit most" |
| C9. One place for companies and groups (**done 2026-10-07**) | "Does it reach one place?" accepts a company (SEC fuel users, GEM owners) or a consumer group in a country, with its bill and the curated paths to it. | As C8 | What if > Scenario > Does it reach one place? |

Stop for the owner's review after C9.

## Remaining steps (written 2026-10-07)

Same rules for every step: cited sizes or labelled fits, ranges not points, personal-use data
operator-only, each increment shipped with Chrome checked light and dark, docs updated in the same
commit, pushed, CI watched to green, the shared app refreshed. Stop for the owner's review at the
end of each phase. When a step lands, update the Overview: move its "Coming next" box into the
module it belongs to and give it live numbers.

### Phase D. Companies (1-2 sessions) — done (D10a-d 2026-10-10, D11 2026-10-11)

| Step | What | Data and sizing | Shown where |
|---|---|---|---|
| D10a. US refiners (**done 2026-10-10**: 8 refiners, 2023-2025 margin per barrel and throughput quoted from each 10-K; a refinery outage or hurricane costs each owner its share of the stopped runs x its own margin range; under a crude shock listed, not sized) | The large independent refiners (Marathon, Valero, Phillips 66, HF Sinclair, PBF, Delek, CVR, Par Pacific): throughput, margin per barrel, refineries owned, linked to the map's refineries | SEC 10-K figures (cited per filing); a refinery outage costs throughput x margin; a crude rise moves margins by direction only until F16 sizes product prices | What if > one place (company); ranking (refiners as losers or gainers) |
| D10b. US producers (**done 2026-10-10**: ExxonMobil, Chevron, ConocoPhillips, EOG, Occidental, Devon; Diamondback left out, its 10-K gives no quotable oil-a-day total) | The largest oil and gas producers (ExxonMobil, Chevron, ConocoPhillips, EOG, Occidental, Devon, Diamondback...): production a day | SEC 10-K production; extra revenue = production x the scenario's price rise, gross of hedges (stated) | Ranking (gainers); one place |
| D10c. Indian oil marketing companies (**done 2026-10-10**: petrol and diesel sales FY 2025-26 from IOC's investor deck, BPCL's annual report and HPCL's results; revenue in rupees at the World Bank official rate; held share 0-70% from the crude-to-india-diesel pass-through; a step beside the India gate; their 14 refineries linked by PPAC operator; refining gain and LPG not sized) | IOC, BPCL, HPCL: throughput, retail sales, the loss when retail prices are held (the PPAC gate already in the engine) | Cited annual reports; loss = volume x (cost rise - pass-through allowed), a range | Ranking; one place; the India gate step |
| D10d. Owners to companies (**done 2026-10-10**: 67 US map refineries to 10 companies by EIA parent, 14 Indian ones to IOC, BPCL and HPCL by PPAC operator, and 213 GEM pipeline holdings to 12 companies through a reviewed list of GEM owner ids; separately listed affiliates (MPLX, Delek Logistics) not merged; LNG terminal owners are not loaded by ATLAS at all, so there is nothing to tie) | Tie GEM pipeline and LNG owners and OpenStreetMap refinery operators to D10a-c's companies, so a company's place lists its assets | Name matching with a reviewed list (no guessing; unmatched owners stay unlinked) | Map > asset > owners; one place |
| D11. Fields (**done 2026-10-11**: 7,055 fields from GEM's extraction tracker (CC BY 4.0, March 2026) with status and latest output, 5,152 owner links by exact GEM name, a map layer, a field-outage shock (the 100 largest operating), owners' lost crude sales, a company's fields in its place) | Oil and gas fields with owners, production and status, so an outage at a field has an owner | GEM Global Oil and Gas Extraction Tracker (**the owner downloads it**; check its licence first) | Map layer; shock selector; one place |

### Phase E. Market depth (2-3 sessions; each starts with finding a cited size)

| Step | What | Data and sizing |
|---|---|---|
| E12. Gas price (**gas price done 2026-10-11**: lost LNG over the LNG-priced market's gas use, priced out through the cited short-run demand elasticity range; Hormuz 2026 inside for March-June, above for September, kept; fertiliser price added the same day as a step, 0.7-0.9 of the gas move, scored on World Bank urea: March-June inside, September below, kept; farmers' fertiliser bills sized 2026-10-11 from FAOSTAT nitrogen use, priced as urea) | Lost LNG moves TTF and JKM the way lost crude moves Brent; then fertiliser in the consumer template | A cited short-run gas demand elasticity (literature, to find); replayed on 2026 TTF (Yahoo, loaded); fertiliser's gas share from a cited cost study |
| E13. Freight (**done 2026-10-11**: tanker-days against normal from ATLAS's routing, detours add, blocked cargoes free; checked by direction on tanker owners' shares: Suez/Red Sea same direction, Hormuz opposite, kept) | A freight-pressure index: tanker-days needed against normal, from ATLAS's own routing of detours | Routing (built); checked against tanker-owner share prices (Yahoo, loaded); war-risk premiums cited, never priced |
| E14. Price controls beyond India (**pump gate done 2026-10-11**: every country's own measured pass-through over 2020-22, 123 countries, the map layer's number, applied to the scenario; 36 held, 70 passed in full; export bans done 2026-10-11 as events: 4 bans, Russia and China, each cited, and Russia's export-ban shock sized from a cited 2022 total; only the IMF subsidy amounts remain) | Administered fuel prices and subsidies by country; export bans as events; pass-through per country | IMF fuel subsidy database, World Bank retail prices (loaded); labelled where a pass-through is assumed |
| E15. Substitutes (**done 2026-10-11, by direction only**: ethanol (EIA), EV sales (a hypothesis, from a reported association), coal for gas in power (Bank of Italy; inside the gas elasticity, not added); no cited short-run size for any, so none is sized) | Ethanol blending, electric vehicles, coal-for-gas switching, beside natural rubber | Cited elasticities (literature, EIA) |

### Phase F. Calibration (1 session)

| Step | What | Why |
|---|---|---|
| F16. More replays (**done 2026-10-11**: Libya 2011 above, Harvey 2017 above, the 2022 SPR release listed, not replayed; 4 of 7 replayed inside; Suez 2021 not added, no primary source found) | Hurricane Harvey 2017 (refinery outage), Libya 2011 (supply loss), the 2022 US SPR release (and the IEA collective action), Suez 2021 if a primary source is found; misses kept and explained | Harvey gives the product-price response C7b lacks and tests the hurricane's Brent effect (likely overstated); Libya tests the spare-capacity offset; 2022 tests the reserve lever |

### Phase G. Product (1 session plus the owner's decisions)

| Step | What | Needs the owner? |
|---|---|---|
| G17. Commercial layer (**chokepoint playbooks done 2026-10-11**: four Overview cards, each a month's closure from February 2026 prices, opening What if with that closure; the selling part waits for licences) | Event playbooks (a saved scenario per chokepoint and terminal, shown as Overview cards); a second-order signal feed; relative-value screens and backtests after D | **Yes**: selling needs commercial licences for Comtrade, PortWatch, GIE, GFW, Yahoo and the Energy Institute, and the compliance review |
| G18. Running reliably | A stable address and a worker that survives the Mac sleeping | **Yes**: a free Cloudflare account (named tunnel) or a small server |

### Leftovers from A-C and the Overview (do them where they touch a phase)

- A4: the IEA collective action is not cited or sized (with F16's 2022 replay).
- A2: the Energy Institute's India refining capacity is about 8% off PPAC's, unexplained;
  refinery capacity per plant exists only for the US and India (no free source elsewhere).
- A3: whether JODI stocks include government stocks is unresolved; days of cover is not yet an
  engine input.
- B5: Indian states are by fuel, not sector (PPAC has no state sector split).
- B6: India leaves 91% of its diesel unspecified; a split needs a cited end-use survey,
  labelled "estimated".
- C7: product prices are direction only (F16); the hurricane's Brent effect is likely overstated
  (F16); pipeline flow (50-100% of capacity) and OPEC+ delivery (50-100%) are stated assumptions.
- C8: **region filter done 2026-10-11** (World Bank region from Natural Earth on every country;
  groups and states take their country's, companies their headquarters'). US states' yardstick is
  built (BEA Regional SAGDP2, dataset `bea_state_gdp`, the ranking uses it once loaded) but not
  loaded: BEA's API answered 504 on 2026-10-11; the licence waits for the owner's review
  (operator-only until then). Indian states: MOSPI, not started.
- C9: the company view's test added 2026-10-11 (integration: refineries stopped or running,
  fields and shares, the owner's lost margin).
- Overview: the "hit hardest" link now opens the ranking by burden (`?by=burden`, done
  2026-10-11); event playbooks (G17, the chokepoint part) done 2026-10-11, and the two largest LNG export terminals' playbooks the
  same day (an LNG terminal outage shock); no unit test; its load time is not measured (PERFORMANCE.md measured the
  old feed).

### Later (the owner's direction, 2026-10-11)

- **Licences and data in Admin.** An admin page where the people running ATLAS enter the
  commercial licence they hold for each personal-use source (Comtrade, PortWatch, GIE, GFW, the
  Energy Institute, a market-data feed in place of Yahoo) and, where needed, their own data or
  key; a source whose licence record is complete then becomes visible to customers through the
  existing licence gate. Built after the remaining functionality.

### What the owner needs to do, in order

1. Review the Overview and phases A-C.
2. ~~Download GEM's Global Oil and Gas Extraction Tracker (for D11).~~ Done 2026-10-11.
3. Decide on hosting (G18) before relying on the shared link.
3a. Download two files the sites refuse to scripts (as the Energy Institute's): the IMF's fossil
    fuel subsidies spreadsheet (country level) into `.data/imf`, for subsidy amounts (E14); the
    RBI Handbook of Statistics on Indian States, table 21 (GSDP, current prices), into
    `.data/rbi`, for Indian states' yardstick (C8).
3b. ~~Review the BEA and FAO licence records.~~ Done 2026-10-11.
4. Before anything is sold: commercial licences and the compliance review (G17).
5. Keep confirming or dismissing news spikes (Admin > News watches).
