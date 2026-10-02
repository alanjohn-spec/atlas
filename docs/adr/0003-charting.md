# ADR-0003: Charting library — Apache ECharts

- Status: Accepted, 2026-10-02

## Context
Part 2 asks for one chart library (ECharts or visx) with a shared theme. We need:
time series with baseline bands and highlighted anomalies, sparklines, dense
small multiples, PNG export with embedded source/as-of text, good performance on
multi-year daily series, and light/dark themes.

## Decision
**ECharts** (via `echarts` core with tree-shaken imports, wrapped in one
`<Chart>` React component that applies the ATLAS theme from CSS tokens).

## Why not visx
visx is lower-level: excellent control, but bands, zoom, tooltips, large-data
sampling (`sampling: 'lttb'`) and PNG export (`getDataURL`) would all be ours to
build and test. ECharts gives them out of the box, and its canvas renderer stays
fast on 10k+ points.

## Consequences
- One theme object generated from tokens; light/dark switch re-registers the theme.
- Colour rule: increase/decrease use the diverging blue↔orange token pair, never
  green/red, and are always paired with a sign or arrow (Part 2: colour is never
  the only signal).
- Bundle cost is controlled by importing only the chart types and components used.
