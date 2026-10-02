# Source and licence plan — US and India

Every row is a **candidate until verified**. "Verify" means a named person has
read the licence page, recorded its URL and the date in `licence_records`, and
answered: commercial use, display, derived use, redistribution, and the
attribution text. Until then the licence gate blocks the dataset from customers.
This is enforced by code, not by this document.

Status key: **Planned** (not yet checked), **Verified** (record complete),
**Blocked** (rights not available), **Deferred** (out of launch scope).

## Tier A — official and open (launch)

| Dataset | Source | Series (Gate B candidates in bold) | Cadence | Licence notes to verify | Status |
|---|---|---|---|---|---|
| EIA petroleum spot prices | EIA API v2 `petroleum/pri/spt` | **WTI Cushing spot**, **Brent spot**, NY Harbor gasoline, ULSD | Daily (business days) | EIA data is US government work in the public domain. EIA credits some spot-price series to Refinitiv/LSEG. **Confirm whether display of those series is unrestricted**; if not, show derived values only (changes, indexed). | Planned |
| EIA natural gas spot | EIA API v2 `natural-gas/pri/fut` | **Henry Hub spot** | Daily | Same third-party question as above | Planned |
| EIA weekly petroleum status | EIA API v2 `petroleum/stoc/wstk`, `petroleum/pnp/wiup`, `petroleum/move/wkly` | **US commercial crude stocks**, **refinery utilization**, **crude imports** | Weekly (Wednesday) | Public domain | Planned |
| EIA company-level imports | EIA files | Imports by company | Monthly | Public domain; used for validation | Planned |
| US Treasury par yield curve | home.treasury.gov per-year CSV | **10-year** and 2-year par yields | Daily (business days) | US government, public domain | **Live** (2026-10-02): 10,384 values, 2006–2026. Licence record drafted, awaiting product-owner confirmation. |
| Fed broad dollar index | FRED `DTWEXBGS` (source: Federal Reserve H.10) | **Nominal broad USD index** | Daily (published weekly) | Fed data is public. FRED's terms flag third-party-copyrighted series; this one is Fed-sourced. Configs can mark a series `copyright_restricted` and the pipeline filters it. **Used instead of ICE DXY, which is proprietary.** | **Live**: 5,198 values from 2006. FRED sometimes stalls connections, which the HTTP retries handle. |
| JODI Oil World Database | jodidata.org bulk CSV | **India crude imports**, India refinery intake, India crude production | Monthly, about a 2-month lag | Free with attribution ("Source: JODI Oil World Database"). Confirm the commercial-use wording. | Planned |
| World Bank commodity prices (Pink Sheet) | World Bank monthly XLSX | **Copper**, **coal (Australian)**, gold, wheat (US HRW) | Monthly | World Bank terms of use for datasets (CC BY 4.0). The file URL changes every release, so the adapter reads the one XLSX link from the official commodity-markets page. **Please confirm that this link discovery is acceptable.** | **Live**: 3,080 values from 1960 (September 2026 release, data through August 2026) |
| PPAC (India) | ppac.gov.in reports, data.gov.in mirrors | **India crude oil imports**, product imports and exports, refinery throughput, Indian basket price | Monthly (basket: daily) | Where a dataset is on data.gov.in it carries the Government Open Data License – India (GODL), which allows commercial use with attribution. ppac.gov.in's own terms are unclear. **Prefer GODL mirrors, and confirm terms before using the PPAC site directly.** Fallback is JODI's India series, and India may ship with fewer metrics (Part 9, Slice 3). | Planned |

## India rates context — deferred

| Dataset | Source | Notes | Status |
|---|---|---|---|
| G-sec yields and curve | FBIL, RBI | FBIL's terms on commercial redistribution are unconfirmed. RBI's Database on Indian Economy may cover the benchmark 10-year yield. Not needed for Gate B. | Deferred |

## Tier B and C — not in launch

| Candidate | Tier | Rule |
|---|---|---|
| Energy ETF or crypto price | B | Only with written confirmation of display and derived rights (Part 5). Not planned for Gate B. |
| Indian exchange end-of-day data, AIS ship positions | C | Not in the launch product. AIS belongs to the experiment track and needs a vendor licence. |

## Gate B series set (target ≥ 12 series from ≥ 4 sources)

| # | Series | Source |
|---|---|---|
| 1 | WTI spot | EIA |
| 2 | Brent spot | EIA |
| 3 | Henry Hub spot | EIA |
| 4 | NY Harbor conventional gasoline spot | EIA |
| 5 | US commercial crude stocks | EIA |
| 6 | US refinery utilization | EIA |
| 7 | US crude imports | EIA |
| 8 | US 10-year Treasury par yield | Treasury |
| 9 | Broad USD index | FRED / Federal Reserve |
| 10 | India crude imports | JODI |
| 11 | India refinery intake | JODI |
| 12 | India crude imports | PPAC (if terms confirmed) |
| 13 | Copper | World Bank |
| 14 | Coal, Australian | World Bank |

That is five sources even without PPAC.

## Scraping rule

No source is scraped unless its terms allow it. File downloads of officially
published files are not scraping. Parsing a portal's HTML pages is, and needs
explicit permission in the terms.
