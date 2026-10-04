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
| EIA petroleum spot prices | EIA API v2 `seriesid` route | **WTI Cushing**, **Brent**, NY Harbor and Gulf Coast conventional gasoline, NY Harbor and Gulf Coast ULSD diesel, Gulf Coast jet fuel, Mont Belvieu propane | Daily (business days) | EIA's reuse policy: public domain except third-party-licensed material. No third-party source note was found on the spot-price pages; **confirmed by the product owner (2026-10-02)**. | **Verified, live**: WTI and Brent from 1986; the products added 2026-10-02 carry their last 5,000 trading days |
| EIA natural gas spot | EIA API v2 `seriesid` NG.RNGWHHD.D | **Henry Hub spot** | Daily | Same as above | **Live**: from 1997 |
| EIA weekly petroleum status | EIA API v2 `seriesid` | **US commercial crude stocks (excl. SPR)**, **refinery utilization**, **crude imports**, SPR, gasoline / distillate / jet stocks, crude production, exports and refinery input, product supplied (total, gasoline, distillate) | Weekly (Wednesday; weeks end Friday) | Public domain | **Verified, live**: from 1982–2004 by series |
| EIA weekly natural gas storage | EIA API v2 `seriesid` NG.NW2_EPG0_SWO_R48_BCF.W | Lower 48 working gas in storage | Weekly (Thursday) | Public domain | **Verified, live**: from 2010 |
| EIA company-level imports | EIA files | Imports by company | Monthly | Public domain; used for validation | Planned |
| US Treasury par yield curve | home.treasury.gov per-year CSV | **10-year** and 2-year par yields | Daily (business days) | US government, public domain | **Verified, live**: 10,384 values, 2006–2026 |
| Fed broad dollar index | FRED `DTWEXBGS` (source: Federal Reserve H.10) | **Nominal broad USD index** | Daily (published weekly) | Fed data is public. FRED's terms flag third-party-copyrighted series; this one is Fed-sourced. Configs can mark a series `copyright_restricted` and the pipeline filters it. **Used instead of ICE DXY, which is proprietary.** | **Live**: 5,198 values from 2006. FRED sometimes stalls connections, which the HTTP retries handle. |
| JODI Oil World Database | jodidata.org per-year CSV (world, primary products) | **India crude imports**, refinery intake, crude production (kt) | Monthly, data through March to July 2026 by flow | The site says the data "can be downloaded, for free" and is "© Copyright JODI"; no explicit commercial-use terms were found. **The product owner accepted display and derived use on 2026-10-02 without written confirmation from JODI**; redistribution (raw-value exports) stays off. | **Verified (owner-accepted), live**: 405 India values, 2015–2026 |
| JODI Oil World Database, 27 more countries | Same per-year CSV, read once for all countries (`jodi_world_oil`) | Crude production, imports, exports, refinery intake and closing stocks (thousand tonnes) for Saudi Arabia, Kuwait, Bahrain, Norway, UK, Canada, Mexico, Venezuela, Nigeria, Algeria, Egypt, Kazakhstan, Azerbaijan, China, Japan, South Korea, Singapore, Malaysia, Thailand, Indonesia, Australia, Germany, France, Italy, Spain, Netherlands, Turkey (only the flows each reported in 2025) | Monthly | Same licence (`jodi-owner-accepted`). The UAE, Iraq, Qatar, Oman, Iran, Russia, Brazil, Angola, Libya and Colombia report no crude quantities to JODI (only the barrels-per-tonne factor, CONVBBL), so they are absent. | **Live** (2026-10-04): 128 series, 17,117 values, 2015 to July 2026; spot-checked against the source file |
| World Bank commodity prices (Pink Sheet) | World Bank monthly XLSX | **Copper**, **coal (Australian)**, gold, wheat (US HRW) | Monthly | World Bank terms of use for datasets (CC BY 4.0). The file URL changes every release, so the adapter reads the one XLSX link from the official commodity-markets page. Link discovery **accepted by the product owner (2026-10-02)**. | **Verified, live**: 3,080 values from 1960 (September 2026 release, data through August 2026) |
| PPAC (India) | ppac.gov.in public table endpoints (`AjaxController/…`, one form POST per financial year) | **Indian basket** (monthly average); consumption (total, diesel, petrol, jet, LPG); **crude imports**, product imports and exports, LPG imports, net imports; natural gas net production, LNG imports, consumption; crude processed (all refineries) | Monthly | ppac.gov.in terms: material "may be reproduced free of charge", accurately, not misleadingly, with the source prominently acknowledged; third-party copyright excluded. **Accepted by the product owner (2026-10-02)**, including the Indian basket (PPAC's own average of Brent Dated and Oman/Dubai). No robots.txt. Historical files that need a PPAC login are not used. | **Verified (owner-accepted), live** from April 2020 (gas from April 2022). The Indian basket has no FY 2022-23 (PPAC serves the wrong year's row; quarantined). |

## Personal use only — never shown to customers

| Dataset | Source | Series | Cadence | Licence | Status |
|---|---|---|---|---|---|
| World equity indices | Yahoo Finance chart endpoint (`query1.finance.yahoo.com/v8/finance/chart`), identified ATLAS user agent | 67 series. **Americas:** S&P 500, NYSE, Nasdaq, Dow, Russell 2000, US energy stocks (XLE), TSX, Ibovespa, IPC; Argentina, Chile, Peru, Colombia via US-listed country ETFs. **India:** Nifty 50, Sensex, Nifty Bank, Nifty 500, Midcap 50, IT, Pharma. **Europe:** FTSE 100, DAX, CAC 40, AEX, IBEX, FTSE MIB, SMI, OMX Stockholm/Copenhagen/Helsinki, Oslo, ATX, BEL 20, PSI, ISEQ, Athens, BIST 100, Poland (ETF), Euro STOXX 50, STOXX 600, Euronext 100. **Middle East and Africa:** Saudi Arabia, UAE (incl. Dubai), Qatar, Kuwait (ETFs; Kuwait from 2020), TA-125, JSE. **Asia-Pacific:** Nikkei, Hang Seng, HSCEI, Shanghai, Shenzhen, KOSPI, TAIEX, ASX 200, NZX 50, STI, IDX, KLCI; Thailand, Philippines, Vietnam (ETFs). **World:** ACWI, MSCI World, MSCI EM (ETFs). **Volatility:** VIX, India VIX (own metric, not ranked as markets). No history on this source for TASI, DFMGI, ADX, EGX 30, WIG20, CSI 300, SET, PSEi, KSE 100 or most Nifty sector indices (incl. Energy, Oil & Gas) | Daily, from 2016 | `yahoo-personal-use`: display, commercial use, derived use and redistribution all **false**; `personal_use` true. **The product owner's own analysis only (2026-10-04)**; replace with a licensed feed before anyone else sees it (QUESTIONS.md Q8). Visible only in an operator's own browser session (migration 0013); never to customers, API keys or MCP; kept out of the relationship scan and the signal engine. Stooq was tried first and refused automated clients; it was not worked around. | **Live**: 178,108 closes; S&P 500, Nikkei, Dow and VIX match FRED exactly on spot-checked days. The latest session can arrive twice (seen for NZX 50); the adapter keeps one close per day |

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
| 12 | India crude imports | PPAC |
| 13 | Copper | World Bank |
| 14 | Coal, Australian | World Bank |

Six sources are live, including PPAC.

## Scraping rule

No source is scraped unless its terms allow it. File downloads of officially
published files are not scraping. Parsing a portal's HTML pages is, and needs
explicit permission in the terms.

PPAC is the one portal read through the requests its own public pages make (JSON,
not HTML). Its terms permit free reproduction with acknowledgement, the product owner
accepted that use on 2026-10-02, requests are paced and carry an identifying user
agent, and nothing behind its login is touched. If PPAC objects or publishes a
documented feed, switch to that.
