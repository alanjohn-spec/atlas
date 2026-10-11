# Causation map: build plan

Turns the client proposal (ATLAS_Causation_Map_Proposal.docx, Oct 2026) into increments.
Context: personal use for now, so free sources under non-commercial terms are fine. Each one
gets a licence record with `personal_use: true` (migration 0013) so it stays visible to the
operator only, and a commercial licence is the switch if ATLAS is ever sold.

Every increment ends green on all gates, is verified with real values, and updates this file.

## Decisions (from the research of 2026-10-05)

| Question | Picked | Why |
|---|---|---|
| Propagation maths | Staged model on the cited links, magnitudes from published ranges, run as a Monte Carlo over the ranges | Explainable and cited; a fitted VAR is the black box the proposal rejects |
| Price response to lost supply | Literature range: ~5-15% per 1% of world supply lost (Caldara, Cavallo & Iacoviello, Fed IFDP 1173), after buffers, scaled by expected duration | Abqaiq 2019: ~6% of supply out, Brent +15% for under two weeks |
| Retail pass-through | Measured per country from the World Bank Global Fuel Prices DB; IMF WP/16/254 (about 1.2x, peak at ~6 months) as the prior | Managed-price countries (India, Gulf) differ, and the data shows by how much |
| Routes | Country-pair flows (Comtrade, JODI) x per-port tanker volumes (PortWatch), routed with `searoute` (Apache-2.0), which can block Hormuz, Malacca, Bab el-Mandeb, Suez, Sunda, Gibraltar, Bosporus, Panama and the Cape. Exact data overrides where it exists: EIA company-level imports (US), PPAC (India) | Covers every country; exact where possible |
| Scoring | Rank within a layer only, as a share of normal (% of supply, % cost, days of cover), with native units beside it. Physical shortage is a separate flag from price-only effects | Barrels, dollars and people can't share one ranking |
| Companies | GEM ownership (CC BY 4.0) for asset owners; SEC XBRL fuel expense for US fuel users; hand-curated for 30-50 Indian/Asian names | Automatic where possible |
| Local depth | US states (EIA SEDS) and Indian states (PPAC); everywhere else national, labelled estimated | Real data only where it exists |
| Replays | Score whether the observed move fell inside the predicted range at about the predicted lag, measured against the pre-event normal | Exact-number error is false precision |
| Event detection | PortWatch transit drops (computed) + GDELT keyword watches + NOAA, UKMTO and JWC changes; the operator confirms | Free; hours, not seconds |
| First slice | Malacca vs Hormuz -> India/Kerala and US/Tennessee, replayed against Red Sea 2023-24 and Hormuz 2026 | The proposal's own example; touches every layer once |

The 2026 Hormuz closure is live. PortWatch shows tanker transits fell from about 50 a day
(2025) to about 1 a day from March 2026. This is the main calibration case, not a hypothetical.

## Increments

### A. Physical layer (free data)
1. **Chokepoints** as map entities (28 from PortWatch, with oil-relevant bypasses) and PortWatch
   daily transits and tanker capacity per chokepoint from 2019. **Done 2026-10-05**: 28 chokepoints
   on the Explore map (operator-only), 84 daily series, 237,468 values; Hormuz verified against
   PortWatch (closure from 1 March 2026).
   **Ships near chokepoints added 2026-10-06** (Global Fishing Watch, owner's free
   non-commercial token): daily distinct cargo ships and tankers and their hours in a box at 7
   oil chokepoints from 2024, about four days behind (PortWatch is weekly). GFW does not separate
   tankers from other cargo ships, so PortWatch stays the tanker measure; the traffic-drop check
   runs on both. aisstream.io (shore receivers only) was tested first and sees nothing in the
   Gulf, the Red Sea, Suez, India or the Black Sea, so it is not used.
   Checked on the 2026 closure: GFW ships near Hormuz fell from about 100 a day (2025) to 36 in
   March, 62 in April (ships waiting at anchor count as present) and about 45 since. The drop
   check flags it from 6 March on GFW data and 4 March on PortWatch's; in real time they arrive
   about together (PortWatch publishes weekly, GFW about four days behind), so GFW adds
   coverage and ship identity, not an earlier warning here. Presence never falls as far as
   transits, so today GFW sits at the 50% line and does not flag; the threshold was not moved.
2. PortWatch **disruptions** database as dated events on the map. **Done 2026-10-06**: 132
   PortWatch events (storms, earthquakes, HORMUZ-26, RED SEA TENSIONS) linked to their ports and
   chokepoints; `atlas events sync`, run by the worker after PortWatch's Tuesday update. Events
   with no end date now count as ongoing (they used to drop out of recent windows).
3. PortWatch **ports**. **Done 2026-10-05 (positions and shares)**: 789 ports with at least 100
   tanker calls (data/routes/ports.yaml, scripts/generate_ports.py), each with its share of its
   country's seaborne imports and exports. Daily per-port volumes are still to load.
4. **Global assets with owners** from Global Energy Monitor (refineries, terminals, pipelines,
   LNG), replacing the hand-entered 27. **Pipelines done 2026-10-06**: the owner downloaded GEM's
   Global Oil Infrastructure Tracker (CC BY 4.0, kept in .data/gem); 1,307 operating or
   under-construction oil and NGL pipelines with routes, owners and capacity (`atlas seed
   pipelines`). Hormuz bypasses: Saudi East-West 5.0 + 2.0 million b/d, UAE Habshan-Fujairah 1.8,
   SUMED 2.5. The Ownership Tracker is downloaded too (to link owners to companies, F19).
   **Refineries from OpenStreetMap done 2026-10-06**: GEM does not track refineries at all (the
   earlier note that they need "GEM's other trackers" was wrong), and its ownership tracker's
   "Oil & Gas Plant" assets are gas power stations. `scripts/generate_osm_refineries.py` keeps
   named `industrial=refinery` objects (ODbL), drops names that say tank, terminal, depot or
   field (19), merges objects of one site (56) and skips the 23 Wikidata refineries already
   loaded (16): 463 refineries, countries resolved spatially, 494 on the map with the Wikidata
   and DEMO ones. Positions only: 34 carry a capacity as mappers tagged it. Coverage is
   OpenStreetMap's: Jamnagar, Kochi, Ras Tanura, Port Arthur and Memphis are there; Ruwais,
   Yeosu, SK Ulsan and Dangote were not. Next: US capacities from EIA's Refinery Capacity
   Report (matched by city).
   **LNG terminals done 2026-10-06**: the owner downloaded GEM's Global Gas Infrastructure
   Tracker (CC BY 4.0; LNG terminals Sep 2025, gas pipelines Nov 2025, kept in .data/gem).
   `atlas seed lng` groups 1,206 units into terminals with a unit operating or under
   construction: 309 (257 operating, 52 under construction), capacity by status
   in million tonnes a year; operating export capacity adds up to 501 Mt a year, about the world's
   liquefaction capacity. Floating plants far offshore (Prelude, Ichthys, Coral South) take GEM's
   country. Owners kept as GEM writes them.
   **Gas pipelines done 2026-10-06** (completion plan, phase A1): GEM's gas pipelines GeoJSON
   (Nov 2025, in the GGIT download's GIS zip) loaded by the same `atlas seed pipelines` as the
   `pipeline` type with `carries` = natural gas: 3,257 segments operating or under construction,
   of which 485 have no route (GEM writes them as empty geometry collections: "not mapped",
   "capacity expansion only", "included in other ProjectID"), so **2,772 on the map**, 14,401
   billion cubic metres a year of capacity added up across segments (segments of one system
   overlap, so this is not world capacity). Check: Power of Siberia phase I 38 bcm a year, as
   Gazprom states it. Loading one fuel never removes the other's segments. Owners from the
   tracker's "Gas Pipeline Ownership" sheet: 2,406 of 2,772 gas segments have one; companies
   575 -> 1,235, `owns` links 5,863 -> 20,929. One map toggle (the layers panel keeps six): oil
   and NGL grey, gas in the LNG terminals' orange.
   **Refinery capacity done 2026-10-07** (completion plan, phase A2). US: EIA's Refinery Capacity
   Report 2026 (operable atmospheric crude distillation, barrels per calendar day, 1 January):
   124 refineries, 18,160,493 b/cd, equal to EIA's published total. EIA gives company, state and
   town, not a position, so each is placed at its town's Census gazetteer centroid and matched to
   the nearest OpenStreetMap refinery within 25 km that shares a company or site word (or sits
   within 3 km). Distance alone was tried first and was wrong in refinery towns (Ferndale's two
   plants swapped; Carson onto Valero Wilmington); two closed OSM plants are excluded by hand.
   59 matched (57 map refineries: Suncor Commerce City and HF Sinclair Tulsa report two sites
   each), 65 added at their town and labelled approximate (Baytown, Beaumont, Baton Rouge,
   Galveston Bay, Deer Park, Corpus Christi... are not in OpenStreetMap as refineries). Texas
   6.13 million b/d. India: PPAC's installed capacity, 1 April 2026, 24 refineries, 267,116 kt a
   year (equal to PPAC's total), barrels a day converted at 7.33 a tonne and rounded to the
   thousand. Every country: EIA's API has no refining capacity (its international "capacity"
   is electricity only), so the Energy Institute Statistical Review (year-end distillation
   capacity, 72 countries, 1965-2025) is loaded as `ei_refining_capacity`, operator only (EI's
   terms: private use). EI's US end-2025 figure (18,172) agrees with EIA; its India figure
   (4,924 kb/d) is about 8% under PPAC's converted 5,360: kept as published, not reconciled.
   Map: a "Refining capacity" country layer; a refinery's Overview shows capacity and source.
   **Days of cover done 2026-10-07** (completion plan, phase A3): (crude closing stocks +
   products closing stocks) / (products demand / days in the month), all JODI in tonnes, so no
   barrel conversion enters (`oil_cover.py`). Products demand and stocks are new
   (`jodi_world_products`, JODI secondary file, 66 countries); India's crude stocks added. Two
   checks drop reporting gaps, keeping the latest month that passes: products stocks of zero
   (Kuwait, Iceland, Albania) and demand under half the prior 12-month median (Chile's July 2026,
   28 kt against ~1,400). Result: 56 countries; India 26 days (Mar 2026), US 57, Korea 74,
   France 95, Germany 128, Japan 135 (Jul 2026). Stocks against total use, not the IEA's days
   of net imports; whether government stocks are in a country's JODI figure differs (the US
   figure, about 670 million barrels, lies between EIA's commercial and commercial-plus-SPR
   stocks: unresolved). Exporters read long (Bahrain 252, Venezuela 324). Country layer "Days of
   oil cover"; the engine's use of it comes with the reserves lever (A4).
   **Strategic reserves as a lever done 2026-10-07** (completion plan, phase A4): the scenario
   takes `release` (US SPR, India's caverns); each is a step after spare capacity, releasing
   only what is still lost. US SPR: 0.8-1.3 million b/d, the fastest sustained draws EIA's
   weekly SPR stocks show (0.84 over 26 weeks to April 2022, 1.27 over 4 weeks to April 2026;
   derived, not fitted); no oil for the first 13 days (DOE); never more than the latest stock
   spread over the closure (284 million barrels on 19 Sep 2026); DOE's nominal 4.4 million b/d
   is cited as a ceiling never reached. India: ISPRL's 5.03-5.33 Mt (5.03 strategic per ISPRL,
   5.33 built per Wikipedia), assumed full and drawn evenly over the closure, an upper bound
   (no fill level or rate is published). Hormuz from Feb 2026, 3 months: SPR 0.7-1.1 and India
   0.4 million b/d; Brent +69-133% instead of +75-143%; one month: +48-102% instead of
   +54-112%. Replays ignore the lever (their observed loss already includes the 2026 release).
   Not sized: an IEA collective action (other members' stocks), stated as an assumption. The
   days-of-cover layer (A3) is not yet an engine input. Evidence: 79 of 79 quotes verified.
5. **JODI to every country it covers**; EIA international data for the countries JODI lacks
   (UAE, Iraq, Iran, Russia, Brazil and others). **Done 2026-10-06**: JODI 71 countries, 328
   series (scripts/generate_jodi_config.py; Brunei's exports left out for negative values);
   EIA monthly production for 38 more producers (eia_world_crude_production). The production
   change layer covers 80 countries. EIA shows the Hormuz closure: Iraq 4,461 kb/d (Feb 2026)
   to 1,320 (May); UAE 4,032 to 2,150 (Mar), back to 4,170 in June (Habshan-Fujairah bypass).

### B. Market data (free, personal use)
6. Yahoo futures: TTF, Brent, RBOB, heating oil; tanker and LNG shipowners as the freight proxy
   (Frontline, DHT, International Seaways, Teekay Tankers, Scorpio, FLEX LNG). **Done 2026-10-05**:
   12 series from 2016, plus Henry Hub futures; companies seeded from data/companies/companies.yaml.
   Observed: Dated Brent (EIA, physical) $119.97 vs Brent futures $105.28 on 28 Sep 2026, a physical
   shortage premium; the engine should use this spread as a stress signal.
7. Derived 3-2-1 crack spread (computed, with the formula shown). Moved to the engine (D15): it is
   computed from stored series at query time, not stored as a series.
8. GIE AGSI+/ALSI EU gas storage and LNG (needs a free key from the owner). **Done 2026-10-06**:
   daily storage (% full, TWh) for the EU and 13 countries and LNG terminals (tank stock,
   send-out) for the EU and 11 countries, from 2019 (personal use; key in the x-key header). EU
   storage 72.7% full on 4 Oct 2026 against 82.6% a year earlier; EU LNG send-out fell from about
   4,400 GWh a day (Feb-Mar) to 2,816 (Jul) as Qatar's LNG was stuck behind Hormuz. Map layer
   "Gas storage vs a year ago": Belgium -30 points, Germany -17.
9. Fujairah and Singapore weekly product stocks (terms check first).
10. World Bank Global Fuel Prices DB (retail prices, 2015-2025). **Done 2026-10-06 (diesel)**:
    134 countries monthly in US dollars a litre (ODbL); a "Diesel pass-through (2020-22)" map
    layer measures cents of pump diesel per cent of crude over Dec 2020 -> Jun 2022. India 0.32
    (the gate held), Saudi Arabia 0.06, Malaysia 0.02, China 1.10, US 1.82, Germany 1.77. These
    recalibrated the engine: India 0.3-1.2 (was 0.5-1.2), US 1.0-1.9 (was 1.0-1.5).

### C. Routing
11. `searoute` routing graph; route each origin-destination pair, record the chokepoints it uses,
    and recompute with a chokepoint closed (added nautical miles and days). **Done 2026-10-05**:
    atlas_core/routes/sea.py and GET /routes/sea. Vessel rules: a VLCC avoids Panama and (laden)
    Suez. Checks: Ras Tanura->Ningbo 5,844 nm via Hormuz then Malacca; Malacca closed +625 nm via
    Sunda; Ras Tanura->Kochi passes only Hormuz (no sea route if Hormuz closes); US Gulf->Ningbo
    by VLCC round the Cape, about 50 days. Explore has a "Sea route" tool (operator-only): pick
    two ports or an example voyage, close chokepoints, and see the normal path, the detour and
    its added distance and days, or "no sea route avoids it". GET /routes/chokepoints lists the
    closable ones.
    Known issue: the Ports layer mixes 789 PortWatch ports with 14 DEMO ports and still shows
    the DEMO badge; fix with A3's per-port volumes.
12. Flows: EIA company-level imports (US), PPAC (India), UN Comtrade (needs a free key) elsewhere.
    **Done 2026-10-06 with Comtrade**: monthly crude imports by origin for 29 importers (285 series,
    2019 to Aug 2026; key in the Ocp-Apim-Subscription-Key header). India's Iraqi crude fell from
    3.78 Mt (Feb 2026) to 0.15 Mt (Apr) while Russian rose to 11.5 Mt (Jul). `atlas routes
    exposure` routes every origin-importer flow between their busiest tanker ports (PortWatch 2025
    tonnage; ports now chosen by tonnage, which brings in Basrah Oil Terminal and Juaymah) and
    stores each importer's share by chokepoint for the 12 months before the closure: India 42% via
    Hormuz, Japan 68%, Philippines 74%. Map layers "Routes (crude imports via)" show it.

### D. Graph and engine
13. Typed edges (supplies, transits, stores, prices_into, gated_by, exposes, substitutes_for,
    grade_compatible) with parameters and ranges, extending `causal_edges`. **Done 2026-10-06**:
    migration 0014 (edge_type, params, node entity links and new node kinds); 12 slice edges with
    8 new evidence items (EIA Hormuz 2025, STEO Sep 2026 archive, EIA press 7 Jul 2026, Fed IFDP
    1173, IMF WP/16/254, IISD fisheries 2022, Kerala Migration Survey 2023, Halcyon); every quote
    re-read from its page: 49 of 49 found.
14. Gates: India's managed retail prices, taxes, export restrictions.
    **Taxes and export gate done 2026-10-06**: India's fuel export duty loaded from PPAC
    (`ppac_export_duty`, rupees a litre, fortnightly since 27 Mar 2026: diesel Rs 21.5, peak
    Rs 55.5 on 11 Apr, Rs 16 from 1 Oct). New gate node with two cited edges: world prices set
    the duty (reviewed fortnightly), and the duty holds products at home (CBIC chairman: "to
    prioritise domestic availability of diesel and aviation turbine fuel", via All India Radio;
    PIB itself refuses automated checks). Every scenario shows the duty in force beside India's
    diesel step. Taxes: the pump-price gate now cites Kerala's ad valorem sales tax (22.76% plus
    1% cess and Rs 3/L, PPAC), which makes a pre-tax rise about a quarter larger at the pump, and
    the March 2026 cut in domestic levies; not added to the number, because the pass-through range
    is measured at the pump and already includes taxes. 75 of 75 quotes verified.
15. Staged propagation (physical -> market -> exposure -> scoring) with Monte Carlo ranges.
    **Malacca and Suez added 2026-10-06** (transit closures): `atlas routes exposure` also
    re-routes every flow with each chokepoint closed (migration 0017, route_closures): Malacca
    588 Mt a year of the 28 importers' crude, all rerouted, +2 days; Suez +13 days; Bab
    el-Mandeb +15; Hormuz and the Bosporus 100% blocked. The engine treats a detour as oil held at
    sea once (Malacca 24 million barrels; Brent +2-4% over a month) plus any blocked flow; cited
    to EIA's Red Sea analysis. Routes are shortest-path, so Red Sea figures describe normal
    routing (many tankers avoid it since late 2023), stated in the result.
    **Done 2026-10-06 for Hormuz and Bab el-Mandeb** (atlas_core/causal/scenario.py, GET
    /impact/scenario, the Scenario panel on Impact). Malacca and other closures need their flows
    first (C12). **Buffers added**: the closure's duration draws inventories (40-50% of the loss,
    EIA 2Q-3Q26), and past about 400 million barrels (the 2026 level when the replay missed) the
    result warns that prices will be above the range. Strategic releases are not modelled.
    **US and Tennessee added 2026-10-06**: crude -> US diesel (pass-through 1.0-1.5), Tennessee
    trucking (fuel about 21% of cost, ATRI, national average as an estimate) and the Memphis air
    hub (FedEx 10-K: unhedged jet fuel, surcharge about two weeks behind). Calibration: in Feb-Apr
    2026 US diesel rose 1.35-1.46 cents per cent of Brent as refining margins widened, above the
    normal-times 1.0-1.2; the range was widened to 1.5 and a test holds it to the observed move.
16. Views: Place -> upstream, Event -> one place (paths), Event -> everywhere (ranked by layer).
    **Event -> everywhere done 2026-10-06**: every scenario result carries ranked lists from the
    routed Comtrade flows, both sides (migration 0019 adds the export side of route_exposure):
    importers cut off and delayed, who pays most (crude imports times the price range), exporters
    stranded and exporters who gain. Full Hormuz closure from $70.9: cut off China 33%, India 42%,
    Korea 60%, Japan 68%; stranded Saudi Arabia 81%, Iraq 100%, UAE 56%; gaining Canada, Russia,
    the US, Brazil, Norway. Shown in the Scenario panel as "Who is hit, who gains".
    **Place -> upstream done 2026-10-06**: a "Why" tab in the map's side panel (GET
    /impact/entities/{id}) lists what a place is exposed to (chains from chokepoints and events
    first, up to 6 links) and what it may affect. Kerala: Hormuz, Bab el-Mandeb and Gulf hurricanes
    through India's diesel to its fishing boats; Hormuz through Gulf exports to the world price.
    **Event -> one place done 2026-10-06**: the scenario takes `place` (any of 73 countries with
    routed flows, or a state the graph reaches) and answers in three parts kept apart: physical
    (its own crude and LNG imports and exports cut off or detoured; a state uses its country's
    routes and says so), price (Brent's range, in words when it barely moves) and every curated
    path from the closed chokepoint to the place's own factors, cut where it arrives. The verdict
    is a template over those numbers. Malacca -> Kerala: not cut off (1% of India's crude
    detours), seven paths ending at the fishing boats and rubber growers; Hormuz -> Kerala:
    physically cut off (42% of India's crude, 53% of its LNG) plus the remittance path, the
    proposal's own contrast (7.1). Shared exposure maths with Event -> everywhere
    (`causal/exposure_shares.py`), so the two cannot disagree.
    **LNG done 2026-10-06**: UN Comtrade LNG imports by origin (HS 271111, 31 importers, 161
    series; `comtrade_lng_imports`) routed for an LNG carrier, which may use Suez and Panama
    (migration 0020 adds `commodity` to route_exposure and route_closures). The scenario's `lng`
    view gives LNG trapped, importers cut off and delayed, and exporters stranded; flows under
    0.5 Mt a year are not listed. Full Hormuz closure: 60.2 of 338 Mt a year trapped; cut off
    Pakistan 99%, India 53%, Singapore 51%, Italy 34%, China 25%; Qatar 100% stranded. ATLAS does
    not model the gas price (no cited gas elasticity), so the panel shows what was observed beside
    it: TTF EUR 33 to 45/MWh (+38%) Feb to Apr 2026; EU storage 72.7% full on 4 Oct 2026 against
    82.8% a year earlier.

### E. Calibration and events
17. Replays: Abqaiq 2019, Suez 2021, Russia 2022, Red Sea 2023-24, Hormuz 2026. **Hormuz 2026
    started**: with EIA's estimated shut-ins as the loss and Feb 2026 Brent ($70.9) as the start,
    the predicted Brent range contains what happened for Mar-Jun (+46%), Jul (+18%) and Aug
    (+28%); September (+61%) falls outside: inventories had run down, which the engine does not
    model yet. Kept as tests (tests/unit/test_scenario.py), including the miss.
    **Replay table done 2026-10-06** (atlas_core/causal/replays.py, GET /impact/replays, a table
    on Impact): Abqaiq 2019 +11.7% inside (at the very bottom: a short, known outage); Hormuz
    Mar-Jun and Aug 2026 inside; Sep 2026 above (inventories); Red Sea 2023-24 below (Brent fell:
    spare capacity, soft demand, so the detour model overstates); Russia 2022 not replayed (a risk
    premium, not a physical loss). No EIA article covers the 2021 Suez blockage, so it is left
    out rather than cited weakly. Lessons for the engine: outage length, spare capacity.
    **Spare capacity added 2026-10-06**: EIA STEO monthly OPEC spare capacity, total and Middle
    East (history only; forecast months dropped). The engine subtracts the spare that can reach
    the market (not the part behind a closed Hormuz; EIA: a buffer "based on its level and
    perceived accessibility"). Replays now: Abqaiq inside (spare less the 1 million b/d the attack
    took out), Hormuz Mar-Jun and Aug inside, Sep above (depletion still unmodelled: no cited
    size), Red Sea inside within normal movement (spare covered the detour; Brent's normal move is
    the median over the prior two years). Scenarios start from a month's Brent and spare: a
    Malacca closure from Feb 2026 moves Brent 0%, today 2-4%, because today's spare is trapped
    behind Hormuz.
    **Stock effect added 2026-10-06** (the depletion gap): no source ATLAS found sizes "low
    stocks make the same loss move prices more", so it is fitted, and labelled as fitted, from
    EIA STEO data loaded as `eia_steo_oil_stocks`: Brent's six-month log change against the
    six-month change in OECD commercial stocks below their five-year normal, 2010-2025 only
    (`causal/stocks.py`; moving-block bootstrap for the 10th-90th range). Result: 14-19% per 100
    million barrels below normal (n 192, r -0.68; the same within 2010-2019 and 2015-2025); 29-36%
    of a world draw shows in OECD commercial stocks. Scenarios add it on top of the flow price,
    from the engine's own draw estimate (average over the months); replays are fed the draw that
    was observed. Replays now: Abqaiq, Hormuz Mar-Jun and Sep inside, Red Sea inside; Hormuz Aug
    below (was inside), Sep inside (was above). Brent priced the drawn stocks late and all at
    once (September), while the fit is linear and immediate; the fit is not tuned on 2026 to
    hide that. Out-of-sample score unchanged at four of five, with the misses now the other way.
18. Event detection: PortWatch transit anomalies, GDELT watches, operator confirmation.
    **Transit check done 2026-10-06**: a chokepoint is flagged when its 7-day tanker traffic is
    below half its normal (median 7-day mean over the prior year, frozen when the drop starts).
    It found Hormuz from 4 Mar 2026 (3% of normal) and Kerch from 28 Jun 2026 (0%).
    **GDELT watches and operator confirmation done 2026-10-06**: 12 watches
    (`data/events/watches.yaml`: six chokepoints and six oil-export places, each a point, a
    radius and the map entities it links to). `atlas news sync` reads GDELT 2.0's 15-minute event
    files (GDELT's search API throttles hard, so it is not used) and counts, per day, the news
    mentions of conflict events geocoded inside each radius (migration 0021). A spike is three
    days at 3x or more of the median share of all news over the 28 days before (frozen while it
    lasts), at least 20 mentions a day; it ends below 2x or under 20 a day. Spikes wait in Admin >
    News watches; the operator confirms one (it becomes an event, written by the worker, never by
    the API) or dismisses it. Checked on 2026-01-20 to 2026-10-05: Hormuz from 28 Feb 2026, 14x
    normal at the peak on 2 Mar, four days before the transit check saw tankers stop; Basra and
    Saudi Eastern Province the same week; the Houthis joining the war (Bab el-Mandeb, 30 Mar, 12x).
    56 spikes in 7.5 months across 12 watches, about 7 a month to review. GDELT misplaces some
    stories (St. Petersburg, Florida, in Russia; Panama City, Florida, at the canal), which is why
    a person confirms; the Baltic watch was cut to 50 km for that reason.

### F. Companies and consumers
19. GEM owners -> companies; SEC XBRL fuel expense; curated Indian/Asian names. **GEM owners done
    2026-10-06**: from the Global Energy Ownership Tracker, the owners of the loaded pipelines
    with at least 1% effective share (or an unknown share) become companies with headquarters and
    listed status: 575 companies, 5,863 `owns` links with share and chain (migration 0018,
    entity_links; `atlas seed owners`). The map's Connections tab shows "Owned by" for an asset
    and "Owns" for a company. GEM placeholders ("small shareholder(s)", "natural person(s)") are
    left out. **SEC fuel expense done 2026-10-06**: 23 transport companies that file us-gaap
    FuelCosts (generated list, SEC industry codes: airlines, parcel, rail, trucking, shipping),
    their calendar-year fuel bill and revenue (dataset sec_fuel_costs). Every scenario lists the
    biggest extra fuel bills: a month's bill x the Brent range x crude's share of the fuel's price
    (jet fuel 74-87%, diesel 71-84%: EIA Gulf Coast spot, monthly 2024-2025, derived). Hormuz from
    Feb 2026: United $377-922m a month (8-19% of a month's revenue), American, Delta, Southwest,
    UPS, FedEx, BNSF. Gross, before hedges and surcharges; marine fuel not sized (no free price).
    Curated Indian and Asian names are still to do.
20. US states (SEDS) and Indian states (PPAC); Kerala specials (fishing, remittances, rubber).
    **Every state's fuel users done 2026-10-07** (completion plan, phase B5): EIA SEDS petroleum
    use by sector for the 50 states and DC (transport split into gasoline, diesel and jet) and
    PPAC's petrol, diesel and all-products sales for India's 36 states and UTs. Event -> one
    place now accepts any of them (158 places, from countries plus two states) and adds "Who
    uses this state's fuel": each group's barrels a year and the crude cost the scenario adds a
    month (a month's barrels x starting Brent x the 10th and 90th percentile rise; Indian
    tonnes at 7.33 barrels of crude a tonne). Hormuz from Feb 2026: Tennessee $432-900 million a
    month (transport 89%), Kerala $169-351 million, Texas $5.4-11.2 billion (industry 65%,
    largely petrochemical feedstocks priced off gas: stated as an overstatement). It is the
    crude cost only, before margins, taxes, currency and India's pump-price gate.
    **Consumer template for every country done 2026-10-07** (phase B6): the proposal's endpoints
    from the UN Energy Statistics Database (UNdata SDMX; free to redistribute with citation):
    households (LPG, kerosene, heating oil), cars (road petrol), road freight and buses (road
    diesel), aviation (domestic and international bunkers), farming (agricultural diesel less
    fishing), fishing, power plants (diesel and fuel oil burned) and petrochemicals (naphtha,
    chemical LPG), for 221 countries, each with its crude cost added a month. Diesel a country
    does not split stays its own row (India 2023: 91% unspecified, so its road-freight row is
    small and says so); the year is the latest about as complete as the country's best (Japan's
    2024 release had totals without the split, so 2023 is used). Hormuz from Feb 2026: India
    $4.3-9.0bn a month, Japan $2.7-5.5bn (petrochemicals 20%), the US $15.9-33.2bn (cars 54%).
    Fertiliser is named but not sized (gas, item 12).

### Completion plan, phase C
- **C7a crude shocks done 2026-10-07**: the scenario takes a shock beside or instead of a
  closure. Production outage: any of 70 countries with production data, a share of its latest
  month (EIA rate, or JODI tonnes at 7.33). Pipeline outage: the 60 largest operating oil/NGL
  pipelines that start in a country producing 0.25 million b/d or more (so Rotterdam-Rhine,
  which carries imports, is out), flow 50-100% of GEM capacity (an assumption: GEM has no
  flow), all counted as lost (an upper bound). OPEC+ cut: 1-3 million b/d announced, delivered
  50-100% (EIA: members "don't always adhere"; no compliance rate cited), never offset by spare.
  Three new nodes and edges, cited (EIA oil prices, EIA OPEC); 81 of 81 quotes verified. From
  Feb 2026: a 2 million b/d cut moves Brent +3.6-8.9%; losing all of Libya (1.37) moves it 0%,
  because 2.2 of spare outside the Gulf replaces it within 30 days (the engine's spare rule; the
  Libya 2011 replay in phase F tests it). Without Hormuz closed, the loss step now cites the
  edges that produced it, not the Gulf edges.
- **C7b product shocks done 2026-10-07**: a refinery outage (145 refineries with a capacity:
  EIA's US and PPAC's Indian), a hurricane (every such refinery within 90 km of one of four
  Gulf Coast points: Houston/Galveston, Port Arthur/Lake Charles, Baton Rouge/New Orleans,
  Corpus Christi; 60 km for Corpus) and a fuel export ban (40 countries exporting 0.05 million
  b/d or more of products, JODI exports now loaded). Refinery runs = capacity x utilisation (US:
  EIA weekly, 92%; India: PPAC crude processed over installed capacity, capped at 100%). Three
  steps each: products off the market (sized; plus the country's product stocks in days of the
  loss, JODI, with the caveat that much is working minimum), product prices over crude (up,
  direction only: no cited product price response; the Harvey replay is to give one), and for
  refineries the crude not run, which stays on the market and eases crude through the same
  elasticities. Houston/Galveston: 10 refineries, 2.11 million b/d not run, Brent -5.6 to -12%,
  likely an overstatement (a Gulf outage strands crude locally, WTI more than Brent; stated).
  India's export ban: 1.08 million b/d of products kept home, no crude effect. Crude-priced
  fuel steps now carry an assumption that product prices move the other way, unsized.
- **C8 scoring done 2026-10-07**: one ranked list per scenario (`scoring.py`), at its 10th-90th
  percentile price: countries by the crude cost of their oil use (the UN template total), with
  their routed import cut-off beside it; every template consumer group; every US and Indian
  state's fuel bill; the SEC fuel-bill companies; exporters losing routed crude that cannot
  leave (valued at Brent at the scenario price: sales lost) and exporters gaining on exports
  that still sail. Each row: $ a month, burden as % of a month of GDP (World Bank
  NY.GDP.MKTP.CD, now loaded with WDI) or revenue (companies), channel, lag and confidence from
  the curated edges (world supply to crude; plus crude to jet fuel for companies). Rows under
  $1 million a month are dropped. Hormuz from Feb 2026, by size: the US $15.9-33.2bn a month
  (oil use), Saudi Arabia $15.9-21.9bn (81% of routed exports stranded), China, Iraq; by
  burden: Iraq 54-75% of a month's GDP, Kuwait 23-32%, Saudi Arabia 15-21%, then US airlines
  (Frontier 10-24% of revenue) and oil-heavy small economies (Lebanon 8-17% of GDP). States have
  no yardstick (state GDP not loaded) and rank by size only; there is no region filter (no region
  data on countries). Burden mixes GDP and revenue in one order: stated on the page.
- **C9 one place for companies and groups done 2026-10-07**: the place picker adds 55 companies
  (the SEC fuel users and the 40 largest GEM owners by owned oil pipeline capacity), and under a
  country a consumer-group picker (its template rows). A company shows its extra fuel bill (SEC)
  and the oil pipelines it owns in countries whose routed crude exports are stranded, with its
  effective share and the country's stranded share (the country's, not the pipeline's: stated);
  the bypass pipelines EIA names (East-West, Habshan-Fujairah for Hormuz; SUMED for Suez) are
  marked "bypass: in use", never stranded. Hormuz from Feb 2026: United $377-922m a month
  (8-19% of revenue); Saudi Aramco 35 exposed pipelines plus East-West in use; Kenya's road
  freight $40-83m a month. Phase C is done.
- **Overview and menu revised 2026-10-07** (owner's request: explain the product to clients,
  not push data). The Overview shows what ATLAS is; Today (top changes; the benchmark Hormuz
  closure from Feb 2026 prices: Brent +54 to +112%, 17.7-19.7 million b/d lost, hardest hit
  Iraq 54-75% of a month's GDP, Kuwait, Frontier); five numbered modules (what changed, where,
  why, what if, who pays) with live numbers from the same endpoints as their pages; Can you
  trust it? (4 of 5 replays inside); Tools; Coming next. The menu follows the flow: Overview,
  Changes, Map, Why, What if (new `/scenario`), Compare, Ask, Watchlists. Every remaining step
  is now in COMPLETION_PLAN.md > Remaining steps; phase D is next.
- **Phase D, D10a/D10b/D10d (EIA part) done 2026-10-10**: refiners and producers. XBRL has no
  throughput, margin or production tags, so each figure is copied from the company's 2025 10-K
  into a quote in the rule set (15 new evidence items) and `data/companies/energy_companies.yaml`
  names it; the loader refuses a figure that is not printed in its quote, and `atlas causal
  verify` re-read all 109 quotes from their URLs (109 found). Revenue from XBRL
  (`sec_energy_companies`, 14 companies, 2025: Marathon $132.7bn ... Par Pacific $7.5bn).
  Ownership: the company owns the map refineries whose EIA parent corporation it lists (67
  refineries, 10 companies; WRB to Phillips 66, which bought the other 50% in 2025; Delek US for
  EIA's "Delek Group Ltd", its 10-K names the four plants). New graph nodes us_refiners,
  us_oil_producers; edges refinery-outage-to-owner-margin (PBF: margin x throughput is gross
  margin), margins-to-us-refiners (Delek), crude-to-us-producers (ConocoPhillips, Devon).
  Houston hurricane from Feb 2026: Marathon loses $284-408m a month (2.6-3.7% of a month's
  revenue; 584 thousand b/d stopped at $16.01-23.00), Valero $129-149m; ExxonMobil (Baytown) and
  Chevron (Pasadena) listed, not sized (no margin per barrel filed); listed owners run 77% of the
  stopped runs; the rest (Pemex's Deer Park, Kinder Morgan Galena Park, Hartree, Texas
  International Terminals, Petromax) has no listed owner.
  Hormuz from Feb 2026: ExxonMobil +$2.3-4.9bn a month on crude, Chevron +$1.9-3.9bn, Devon
  +$394-840m (gross of hedges and its discount to Brent). Refiners under a crude shock: listed,
  not sized. Note: the hurricane alone moves Brent down 6-12% (refineries buying less crude),
  so producers lose in it; the C7 caveat (likely overstated, F16) applies.
- **Phase D, D10c done 2026-10-10**: IOC, BPCL and HPCL. Petrol and diesel sold at home in
  FY 2025-26 from each company's own publication (IOC 16.5 + 38.3 Mt, its investor deck's
  chart, whose ten products add to its 89.0 total; BPCL 11.35 + 21.77 Mt, annual report; HPCL
  31.06 Mt combined, results page), revenue in rupees crore converted at the World Bank's
  official rate (PA.NUS.FCRF, new in the WDI dataset for every country: Rs 87.16 per $ in
  2025). Loss a month = sales x 7.33 barrels a tonne x the Brent rise x the share held, 0-70%
  (1 minus the crude-to-india-diesel pass-through, 0.3-1.2), low paired with low. Edge
  india-gate-to-omcs (BPCL: its April-June 2026 loss came from high crude and suppressed
  marketing margins). Hormuz from Feb 2026: IOC $0-1.9bn a month (up to 22% of a month's
  revenue), BPCL $0-1.1bn, HPCL $0-1.1bn, $0-4.0bn together, a step beside the India gate.
  Not a test: BPCL's reported Q1 FY 2026-27 net loss (Rs 3,962 crore) is after refining gains,
  the March 2026 levy cut and any price moves, so it cannot be set against this gross figure.
  Not sized: their refining gain, LPG (priced off Saudi CP, compensated by the ministry), and
  the excise cuts. Their 14 refineries are linked by PPAC operator; an Indian refinery outage
  lists IOC, BPCL or HPCL as owner, not sized (no margin per barrel loaded; HPCL publishes a
  GRM, a later step).
- **Phase D, D10d done 2026-10-10**: GEM pipeline owners tied to the energy companies by a
  reviewed list of GEM owner ids (13 ids for 12 companies: ConocoPhillips appears twice in GEM;
  ExxonMobil Gas Marketing Deutschland and Chevron Global Energy are subsidiaries). Their
  holdings are copied with GEM's share and path (213 links: Chevron 53, ExxonMobil 43,
  ConocoPhillips 27, IOC 27, Marathon 19...), and the GEM duplicate is no longer offered as a
  place. Not merged: MPLX and Delek Logistics (separately listed affiliates) and Delek Group
  (Israel, a different company). ATLAS loads no LNG terminal owners, so there are none to tie.
  Under Hormuz neither ExxonMobil nor Chevron owns an oil pipeline in a stranded country.
- **Phase E, E12 gas price done 2026-10-11** (fertiliser, E12b, not yet). Lost LNG: the routed
  LNG a closure keeps in (60.2 Mt a year for Hormuz) up to that scaled to world trade (IGU:
  437 Mt in 2025, so 78 Mt), at 1.36 bcm a tonne (OAPEC): 82-106 bcm. Market: the gas use of
  Europe and of every country whose LNG is a tenth or more of its gas (EI 2025, 42 countries,
  1,359 bcm; chosen by the generator from the data, so membership moves with the workbook).
  Price change = lost share / demand elasticity, 0.05-0.38 (static short-run estimates the
  Bank of Italy reports; it finds Italy's use unresponsive in the first year), no supply response
  within months. Hormuz from Feb 2026: TTF and JKM +20% to +83% (middle +32%). Scored on TTF
  against February 2026 (EUR 33): March-June +47%, inside; September +132%, above, kept: Europe
  was refilling storage that stood well below a year earlier (73% full against 83% in October),
  which a one-month price-out does not model. Operator only (EI and Yahoo are private use).
  New: nodes lng_supply, lng_gas_price; edges hormuz-to-lng, lng-to-gas-price (params
  demand_elasticity, bcm_per_mt); metric gas_consumption_annual.
- **E12b fertiliser price done 2026-10-11**: a world step after the gas price, the nitrogen
  fertiliser price moving by gas's share of ammonia's cost (0.7-0.9: 2005 House testimony; GAO
  2003: up to 90%) times the gas draws. Hormuz from Feb 2026: +16% to +66%. Scored on the World
  Bank urea price against February 2026 ($472): March-June +49%, inside; September -14%, below,
  kept: urea fell back while Europe's gas stayed high, as most urea is made outside Europe on
  cheaper gas or coal. Not modelled: Gulf urea exports stranded by Hormuz; farmers' fertiliser
  bills (no fertiliser use by country loaded).
- **E13 freight pressure done 2026-10-11**: migration 0022 adds `route_closures.base_days`
  (tonne-weighted normal voyage days of what passes) and a `fleet` row (all routed crude: 1,678
  Mt a year, 17.0 days at sea). Tanker demand = (rerouted x added days - blocked x base days) /
  fleet tonne-days. Suez closed: +11.1% (246 Mt a year rerouted 13.2 days longer). Hormuz:
  -34.1% (580 Mt a year cannot sail). Checked by direction on the crude tanker owners' share
  prices (mean of daily closes, against the month before): the Red Sea diversion Dec 2023-Feb
  2024 +5%, the same direction; the Hormuz closure Mar-Jun 2026 +12%, the opposite, kept: buyers
  replaced Gulf crude with longer voyages from elsewhere and war risk was priced, neither of
  which ATLAS routes or prices. A pressure, never a rate; war-risk premiums are not priced.
- **E14 pump gates done 2026-10-11**: one measurement, shared by the map's diesel pass-through
  layer and the scenario (`country_measures.pass_through_values`): retail diesel December 2020
  to June 2022 over Brent's change a litre ($50 to $123). 123 countries; median 1.22; 36 below
  0.5 (held: Saudi Arabia 0.06, India 0.32 as the India edge says, Indonesia 0.46), 70 at 1 or
  more (Germany 1.77, Brazil 1.58). Event -> one place now says the pump move for the
  scenario (Hormuz from Feb 2026: Germany +42 to +88 US cents a litre, India +8 to +16, Saudi
  Arabia +1 to +3) and, where held, that the crude cost falls on the budget or state companies.
  Edge crude-to-retail-diesel (IMF, World Bank). In dollars (currency moves inside) and one
  episode (what the country did then). Not done: IMF subsidy amounts, export bans as events.
- **E15 substitutes done 2026-10-11, by direction only**: three cited edges and direction-only
  world steps (no value): gasoline -> ethanol blending (EIA: record 10.5% in summer 2022 when
  ethanol was cheaper), crude -> EV sales (CAUSAL_HYPOTHESIS: a bank's report of record 2026 EV
  sales after the fuel shortages, an association), LNG gas price -> coal for power (Bank of
  Italy: switching in acute spikes; already inside the gas elasticity, so never added). No
  cited short-run size exists for any, so ATLAS shows the direction and the reason, not a number.
  Phase E is done.
- **F16 replays done 2026-10-11**: Libya 2011 (loss measured from EIA international data,
  now backfilled from 2010: 1.67 to 0.25 million b/d, 1.42 lost) above: engine +7% to +10%,
  Brent +22%; spare capacity (4.0 million b/d) is counted as available within 30 days and of
  any quality, which this says is too generous (light sweet crude, slow barrels, Arab Spring
  fear). Harvey 2017 (new kind refinery_outage: 3.2 million b/d of Gulf Coast runs lost, EIA)
  above: engine -14% to -4% (refineries buy less crude, at world level), Brent +3.9%; the C7
  caveat confirmed: a regional outage is not a world crude shock. Products rose 11% (Gulf
  diesel) and 18% (NY Harbor gasoline): recorded, not fitted, one event. The 2022 SPR release
  is listed, not replayed (Russia sanctions in the same months). Now 4 of 7 replayed inside.
  Phase F is done.
- **D11 fields done 2026-10-11**: GEM's Global Oil and Gas Extraction Tracker (March 2026,
  CC BY 4.0). 7,055 located field units as `oil_gas_field` entities (a new map layer, off by
  default), each with status, operator, basin, onshore/offshore and its latest liquids (oil,
  condensate; NGLs left out) and gas output: 4,265 with liquids, about 62 million b/d over
  2020-2025 years. Owners from the units' Parent(s), linked only on an exact GEM name (All
  Entities, Name or Full Name): 5,152 links, 1,953 parent names unmatched and left as text. The
  17 energy companies take their fields through their GEM ids: equity liquids ExxonMobil 1.95
  (10-K crude 2.26), Chevron 0.97 (1.83), ConocoPhillips 0.88 (1.15), Occidental 0.82 (0.73
  oil sales): partial coverage, recorded, not corrected. A field-outage shock (the 100 largest
  operating fields; the production-outage path) with each listed owner's lost crude sales
  (edge field-outage-to-owners): Upper Zakum costs ExxonMobil $495m a month for its 28%. Phase D
  is done.
- **Farmers' fertiliser bills done 2026-10-11**: FAOSTAT's API needs a token, its bulk files
  do not: a FaostatBulkAdapter reads one item and element of a domain's zip (here nitrogen,
  agricultural use; 195 countries, 2024 latest). The bill: nitrogen a month priced as urea (28/60
  nitrogen by weight) at the World Bank urea price of the scenario's start month ($472 in Feb
  2026), times the fertiliser step. A consumer-group row per country in the ranking and a line
  in a country's place. Hormuz from Feb 2026: China $329m-1.4bn a month, India $295m-1.2bn,
  US $152-631m. An estimate: other nitrogen forms, local and subsidised prices (India
  administers urea) are not modelled. FAO's licence was confirmed the same day; the bills still
  show to the operator only, since they follow the gas price step (Energy Institute data).
- **LNG export terminal outage done 2026-10-11**: a shock for any operating export terminal
  (GEM capacity), lost at 87-100% of capacity: 87% is the world's average run, IGU's 437 Mt
  traded over GEM's 501 Mt a year of operating export capacity, derived, not assumed; 100% if it
  ran full. It feeds the gas price step (and so fertiliser); crude is run at a measured loss of
  zero, since a terminal moves none. QatarEnergy LNG (North, 40.8 Mt a year): TTF and JKM +11%
  to +46%, fertiliser +9% to +37%. The Overview's playbooks add the two largest terminals.
- **E14 export bans done 2026-10-11**: `data/events/export_bans.yaml` lists 4 reviewed fuel export
  bans, each citing evidence in `data/causal/rules.yaml`: Russia gasoline and diesel 21 Sep to
  21 Nov 2023 (most diesel restrictions lifted early October; Enerdata), Russia gasoline from
  1 Mar 2024 for six months to 31 Aug 2024 (Enerdata), China told its largest refiners to suspend
  diesel and gasoline exports from 5 Mar 2026, end not recorded (AFP via The Daily Star, citing
  Bloomberg), Russia producers' gasoline 2 Apr to end-July 2026 as announced (Newsquawk, citing
  Interfax). `atlas seed export_bans` (also in `seed all`, after `causal`) loads them as `events`
  rows of type `export_ban` on their country; a ban whose start year is in none of its quotes is
  refused, and an end date needs `ends_note` saying where it comes from, else it stays open. The
  file also carries cited yearly product exports where JODI has none: Russia 111 Mt in 2022
  (Enerdata, 2.23 million b/d at 7.33 barrels a tonne), so the export-ban shock now runs for
  Russia; its explanation ends "Past bans recorded: ...". Five evidence items, rule set
  2026-10-11.7.

## Keys the owner registers (free)
UN Comtrade, GIE (AGSI+/ALSI), aisstream.io (only if near-live positions are wanted later).
