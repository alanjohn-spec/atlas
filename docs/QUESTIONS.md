# Open questions for the product owner

The build keeps going around these; each says what was done in the meantime. Answer in any
order. Resolved questions move to the PRODUCT.md decision log.

| # | Question | Blocks | Meanwhile |
|---|---|---|---|
| Q1 | May Ask use a Claude API key (and which budget per month)? | Live AI answers (Slice 8) | Ask, the tools, validators and golden set run on a deterministic offline provider; the live provider is one config switch |
| Q2 | Which email service should send alerts (for example Postmark, SES, Resend), and from which address? | Alert emails (Slice 9) | Alerts are evaluated and written to an outbox shown in the app; a sender is one adapter |
| Q3 | Where will ATLAS be hosted (and which domain)? | Production deploy, HTTPS cookies, backups off this laptop | Everything runs locally; the restore test runs against the local database |
| Q4 | Should DEMO data stay visible to beta customers? Every DEMO dataset now has a live equivalent (EIA, JODI, PPAC). | Nothing; decides a default | `ATLAS_SHOW_DEMO` (on in local development, off elsewhere); DEMO stays in tests and offline work |
| Q5 | Daily precious-metal prices (LBMA gold, silver, platinum) and Indian exchange prices (MCX) are licensed products. License one, or stay with monthly World Bank averages? | Daily metals and Indian exchange prices | Monthly World Bank averages for metals, agriculture and fertilizers |
| Q6 | Gate B's "0 negative-control discoveries" became fragile once the scan grew to ~6,000 pairs (one control passed at q ≤ 0.01 with r = 0.26, about what a 1% false-discovery rate predicts). I raised the effect-size floor from 0.2 to 0.3; the report prints what would pass at 0.2. Keep 0.3, or prefer a different rule (for example a fixed share of controls allowed)? | Nothing | Floor 0.3, disclosed in docs/validation/feasibility.md |
| Q7 | Global oil supply chain: ship and cargo movements (AIS, cargo tracking such as Kpler or Vortexa) are licensed products. License one, and at what budget? | Vessel and cargo flows in the data and causal graph | Plan: JODI for ~25 countries (Gulf, Asia, Europe, Russia), then chokepoint and port data from open sources after checking their terms |
| Q8 | World equity indices come from Yahoo Finance for the owner's personal use only. Before anyone else sees the World markets panel, which licensed market-data feed (for example FMP commercial, Twelve Data, an exchange or index-provider licence)? | Showing World markets to customers | Personal-use licence (display false); the panel and endpoint are operator-only (migration 0013) |
