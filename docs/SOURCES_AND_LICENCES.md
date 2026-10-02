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
| EIA petroleum spot prices | EIA API v2 `seriesid` route | **WTI Cushing**, **Brent**, NY Harbor conventional gasoline | Daily (business days) | EIA's reuse policy: public domain except third-party-licensed material. No third-party source note was found on EIA's spot-price pages (2026-10-02). **Product owner to confirm** these are not vendor-licensed. | **Live**: 30,000+ values from 1986 |
| EIA natural gas spot | EIA API v2 `seriesid` NG.RNGWHHD.D | **Henry Hub spot** | Daily | Same as above | **Live**: from 1997 |
| EIA weekly petroleum status | EIA API v2 `seriesid` (WCESTUS1, WPULEUS3, WCRIMUS2) | **US commercial crude stocks (excl. SPR)**, **refinery utilization**, **crude imports** | Weekly (Wednesday; weeks end Friday) | Public domain | **Live**: from 1982–1990 |
| EIA company-level imports | EIA files | Imports by company | Monthly | Public domain; used for validation | Planned |
| US Treasury par yield curve | home.treasury.gov per-year CSV | **10-year** and 2-year par yields | Daily (business days) | US government, public domain | **Live** (2026-10-02): 10,384 values, 2006–2026. Licence record drafted, awaiting product-owner confirmation. |
| Fed broad dollar index | FRED `DTWEXBGS` (source: Federal Reserve H.10) | **Nominal broad USD index** | Daily (published weekly) | Fed data is public. FRED's terms flag third-party-copyrighted series; this one is Fed-sourced. Configs can mark a series `copyright_restricted` and the pipeline filters it. **Used instead of ICE DXY, which is proprietary.** | **Live**: 5,198 values from 2006. FRED sometimes stalls connections, which the HTTP retries handle. |
| JODI Oil World Database | jodidata.org per-year CSV (world, primary products) | **India crude imports**, refinery intake, crude production (kt) | Monthly, data through March to July 2026 by flow | The site says the data "can be downloaded, for free" and is "© Copyright JODI". **No explicit commercial-use, display or redistribution terms were found.** | **Live but gated**: 405 India values (2015–2026) loaded; hidden from customers by the licence gate until JODI confirms the terms in writing |
| World Bank commodity prices (Pink Sheet) | World Bank monthly XLSX | **Copper**, **coal (Australian)**, gold, wheat (US HRW) | Monthly | World Bank terms of use for datasets (CC BY 4.0). The file URL changes every release, so the adapter reads the one XLSX link from the official commodity-markets page. **Please confirm that this link discovery is acceptable.** | **Live**: 3,080 values from 1960 (September 2026 release, data through August 2026) |
| PPAC (India) | ppac.gov.in | **India crude oil imports**, product imports and exports, refinery throughput, Indian basket price | Monthly (basket: daily) | ppac.gov.in terms: "Material featured on this website may be reproduced free of charge", accurately, not misleadingly, with the source prominently acknowledged. Commercial use is not addressed explicitly, so **product-owner confirmation is needed**. | **Deferred** (2026-10-02). There is no stable machine-readable file: the import/export table is filled in by JavaScript from an undocumented request, and the only XLSX is a 2022 upload with a broken header (`#REF!`) and no year label. Reverse-engineering the portal would be scraping. Per Part 9 ("ship India with fewer metrics"), India comes from JODI for now. Next path: parse the official monthly **Flash Report PDF** (an official published file; needs a PDF-table parser). |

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
