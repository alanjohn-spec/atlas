# ATLAS design brief (v2: "Analyst instrument")

One page, written before any screen and binding on all of them (Part 2).

## What it should feel like

**v2, chosen by the product owner on 2026-10-02 after v1 looked generic.**

A calm instrument: dark-first, dense and precise, built for an analyst who checks it
every day. Not a Bloomberg wall of numbers, and not an admin template. The reference
points are a good trading-desk monitor with the noise taken out, and a well-typeset
data table.

- **Figures are the interface.** Every number is set in a tabular monospace (IBM Plex
  Mono), right-aligned in its column, with its unit. Words are in Inter.
- **Scan, then dive.** The Changes feed (the Overview until 2026-10-07) is a table you can read in seconds: severity bar,
  market, last value, change (in σ or %), a trend sparkline, period, cadence. Each row
  opens its evidence.
- **Keyboard-first.** `j`/`k` move, `Enter` opens, `⌘K` searches, `g o` / `g n` / `g e` /
  `g i` / `g s` / `g c` / `g d` / `g w` jump between Overview, Changes, Map, Why, What if,
  Compare, Data health and Watchlists, and `?` shows every shortcut.
- **Density with air.** 13 px body text and 36 px rows in tables, but generous gutters
  between regions. One accent. Thin rules instead of boxes inside boxes.
- **Trust in the chrome.** The top bar shows how fresh each source is at a glance.
  DEMO, cadence and source sit on every row.

## Principles, applied

| Principle | Rule in practice |
|---|---|
| One question per screen | Every page title is the question it answers: "What changed?", "Where is it happening?", "Why, and what does it affect?", "What should I monitor?". |
| Answer first | The conclusion and its number come first. Controls are small, sit in the page header, and never sit above the answer in visual weight. |
| Progressive disclosure | Three levels: summary, detail, evidence. Expanding one never expands all of them. |
| No dead ends | Anything clickable leads somewhere real. Features that don't exist yet are labelled "Not yet available" and are not linked as if they work. |
| Trust is visible | Cadence, last update, source and the DEMO badge sit next to the data, in the same type size as the data's label. They are never in a footer. |
| Plain language | "Unusually high compared with the last 5 years", with the z-score behind a click. Sentence case. No exclamation marks. Numbers always carry a unit and a period. |
| Fast | Skeletons with fixed dimensions, never spinners. No layout shift when data arrives. |

## Tokens (`apps/web/src/app/tokens.css`)

All colour, type, spacing, radius and elevation values are CSS variables defined
once for light and dark. Components read tokens only, never raw hex values.

- **Neutrals:** a cool blue-grey ramp, dark by default (`#0a0d12` background,
  `#10141b` surface), with a light theme defined in full.
- **Accent (one):** periwinkle indigo, `--accent`, for interactive elements only.
- **Meaning colours** (never decoration, never the only signal):
  - `--up` (blue) and `--down` (orange) form the diverging pair for increase and
    decrease. Every use is paired with ▲ or ▼ and a signed number. There is no
    green or red, so the pair stays readable for colour-blind users and does not
    imply good or bad.
  - `--sev-1` to `--sev-3` is a single amber ramp for severity, always shown with
    the words "Low", "Notable" or "High".
  - `--demo` is a violet DEMO badge, distinct from every data colour.
  - Status chips use `--ok`, `--warn`, `--bad` and `--idle`, always with the
    words Fresh, Late, Stale or Failed.
- **Type:** Inter for words and IBM Plex Mono for figures (`.num`), both tabular.
  Six sizes: 11, 12, 13, 15, 18 and 24 px.
- **Spacing:** a 4 px base (4, 8, 12, 16, 24, 32, 48). Overview and Ask use the
  larger steps; Explore and tables use the smaller ones.
- **Radius:** 6 px for controls, 10 px for panels. No pill shapes except badges.
- **Elevation:** two levels: `--shadow-1` for menus and popovers, `--shadow-2` for
  dialogs. Panels are flat with a 1 px border. No card inside a card.
- **Contrast:** text pairs meet WCAG AA (4.5:1 for body, 3:1 for large text and
  UI boundaries) in both themes. The values were checked when the tokens were
  set.

## Components

These are shadcn-style primitives, owned in `src/components/ui`, built on Radix
where behaviour matters (menus, dialogs), and styled only through tokens.

| Component | Use |
|---|---|
| `Button` | primary (accent), secondary (outlined), quiet (text). One primary per view. |
| `Badge` | DEMO, cadence ("Weekly"), status chips |
| `PageHeader` | The question title, a one-line subtitle, and the controls slot on the right |
| `EmptyState` | Explains why it is empty and what to do next, with at most one action |
| `Skeleton` | Fixed size, matching the content it stands in for |
| `Segmented` | Region and time-range switchers (radio group semantics) |
| `Menu` | Account menu, organization switcher (Radix DropdownMenu) |

## Layout

- **App shell:** a slim top bar with the wordmark, the navigation items (eight since
  2026-10-07, in the order of the product's flow; six on the phone bar), a
  search trigger (⌘K, Slice 1), and the account menu. Content has a maximum width
  of 1200 px on Overview, Ask and Watchlists. Explore is full-bleed.
- **Overview (since 2026-10-07):** a product map for clients: what ATLAS is, Today (top
  changes, the benchmark scenario), five numbered modules with live numbers and links, Can
  you trust it?, Tools, Coming next (dashed, "Coming soon").
- **Changes:** the main column (signal cards) plus a 320 px right column (events,
  suggested questions, watchlist highlights). The right column stacks below on
  narrow screens.
- **Breakpoints:** phone below 640 px, where nav becomes a bottom tab bar;
  tablet from 640 px; laptop from 1024 px.

## States every screen designs

Loading (skeleton), empty (why, and what to do), error (plain words and Retry),
partial data (what is missing, labelled inline), and stale data (a Stale chip
beside the dataset with its last update).

## Accessibility

- The keyboard reaches everything, with a visible 2 px accent focus ring.
- Landmarks: header, nav, main.
- Every icon-only button has a label.
- `prefers-reduced-motion` disables transitions.
- Theme: Dark (default), Light or System, stored per viewer. Both themes meet AA, and
  chart marks are validated per theme.
