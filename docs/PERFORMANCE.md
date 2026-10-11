# Performance (Slice 9)

Budgets from PRODUCT.md ("States and quality bar"), measured on 2026-10-03 on the development
machine (Next.js dev server, API without `--reload`, PostGIS in Docker, live data: 99 real series,
~143,000 observations, ~800 current signals). Production builds are faster; these are the conservative
numbers. Method: system Chrome via Playwright, signed in; API calls through the web proxy as the
browser makes them, 30 calls each.

| Budget | Measured | Result |
|---|---|---|
| Signal API p95 < 500 ms | `GET /signals` (the feed, now on Changes) p95 193 ms; `GET /signals/{id}` p95 30 ms | Met |
| Overview interactive < 2.5 s on broadband | measured on the old Overview (now Changes): first signal row interactive, median 970 ms (5 loads). The new Overview (2026-10-07) is not measured; its benchmark scenario card takes about 4 s to fill, the rest loads first | Met for Changes; new Overview not measured |
| Map at 60 fps with the demo dataset | 61 fps while panning (live layers) | Met |
| Map smooth with 10,000 features | 61 fps while panning with 10,000 extra points added to the live map | Met |
| (no budget) Scenario, Hormuz from Feb 2026 | 2026-10-11: 0.66-0.82 s (3 calls, operator, all stages: crude, gas, fertiliser, freight, energy companies, ranking of 1,274 rows); was 5.4 s, of which 4.7 s was the place picker's company list (see below) | — |
| (no budget) Data health | `GET /datasets` p95 109 ms | — |
| (no budget) Impact graph, map layers | p95 71 ms, 12 ms | — |

Two regressions were found and fixed while measuring:

- Signal detail built the whole one-year feed (a sparkline query for each of ~800 signals) to
  find one card: p95 850 ms. It now builds the one card through the same code: p95 30 ms.
- (2026-10-11) The scenario's place picker excluded GEM owners merged into ATLAS's companies with
  a NOT EXISTS that scanned every entity's metadata for each owner: 4.7 s of a 5.4 s scenario.
  The merged ids are now read once (17 companies) and excluded by array: 0.06 s, scenario 0.7 s.
  That is what made four Overview playbooks affordable.
- Data health ran five aggregate subqueries per dataset over all observations: p95 1,200 ms.
  One grouped pass: p95 109 ms.

The measurement script lives outside the repository (it drives a signed-in browser); the map hook
it uses (`window.__atlasMap`) exists in development builds only.
