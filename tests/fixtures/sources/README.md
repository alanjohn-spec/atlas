Recorded source responses for offline adapter tests (ADR-0005: no network in tests).

| File | Source | Recorded | Notes |
|---|---|---|---|
| treasury_2026_head.csv | home.treasury.gov daily par yield curve, 2026 | 2026-10-02 | First 39 data rows, unmodified |
| fred_dtwexbgs_sample.csv | FRED fredgraph.csv?id=DTWEXBGS | 2026-10-02 | Header, first 19 and last 10 rows, plus one "." row to exercise FRED's missing-value marker |

The World Bank Pink Sheet fixture is built in the test with openpyxl in the official layout
(title rows, header on row 5, units on row 6, "…" for unpublished months), because the real
file is 0.6 MB.
| jodi_2025_sample.csv | jodidata.org annual-csv/primary/2025.csv | 2026-10-02 | India and UAE crude rows for Jan–Feb 2025, unmodified, plus two synthetic rows exercising "x" (confidential) and "-" (not applicable) |
| eia_wcestus1_page.json | api.eia.gov/v2/seriesid/PET.WCESTUS1.W?length=3 | 2026-10-02 | First 3 rows; the `request` block (which echoes the API key) removed |
| ppac_icb_2026-2027.json | ppac.gov.in AjaxController/getInternationalPricesCrudeOil (FY 2026-2027, $/bbl) | 2026-10-03 | Unmodified |
| ppac_trade_2025-2026.json | ppac.gov.in AjaxController/getImportExports (FY 2025-2026, '000 t) | 2026-10-03 | Unmodified; titles repeat across the import and export sections |
| ppac_gas_2026-2027.json | ppac.gov.in AjaxController/getGasConsumption (FY 2026-2027, MMSCM) | 2026-10-03 | Unmodified; bold rows wrap titles and values in `<b>` |
| yahoo_nsei_2026-09-29.json | query1.finance.yahoo.com/v8/finance/chart/^NSEI (28 Sep – 2 Oct 2026, daily) | 2026-10-04 | Unmodified; 2 Oct (Gandhi Jayanti, NSE closed) comes back as a bar with a null close. Personal-use source (migration 0013) |
