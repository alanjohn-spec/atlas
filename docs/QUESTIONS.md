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

