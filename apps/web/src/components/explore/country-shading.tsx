// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import type { Schemas } from "@/lib/api";

export type CountryLayer = Schemas["CountryMeasure"]["measure"];
export const SPANS = [1, 3, 5, 10, 20, 40] as const;
export type Span = (typeof SPANS)[number];

/** Country data layers in the Layers panel, grouped. Adding a layer is one line here plus its
 * measure in atlas_core/country_measures.py. */
export const COUNTRY_LAYERS: { group: string; items: { value: CountryLayer; label: string; usesSpan: boolean }[] }[] = [
  {
    group: "Oil",
    items: [
      { value: "crude_production_change", label: "Crude production change", usesSpan: true },
      { value: "crude_imports_change", label: "Crude imports change", usesSpan: true },
      { value: "crude_exports_change", label: "Crude exports change", usesSpan: true },
      { value: "refinery_intake_change", label: "Refinery intake change", usesSpan: true },
      { value: "refining_capacity", label: "Refining capacity", usesSpan: false },
      { value: "days_of_cover", label: "Days of oil cover", usesSpan: false },
    ],
  },
  {
    group: "People",
    items: [
      { value: "population", label: "Population", usesSpan: false },
      { value: "population_change", label: "Population change", usesSpan: true },
      { value: "population_growth", label: "Population growth (% a year)", usesSpan: true },
      { value: "net_migration_rate", label: "Net migration (per 1,000)", usesSpan: true },
    ],
  },
  {
    group: "Routes (crude imports via)",
    items: [
      { value: "via_hormuz", label: "Strait of Hormuz", usesSpan: false },
      { value: "via_malacca", label: "Malacca Strait", usesSpan: false },
      { value: "via_bab_el_mandeb", label: "Bab el-Mandeb", usesSpan: false },
      { value: "via_suez", label: "Suez Canal", usesSpan: false },
      { value: "via_cape", label: "Cape of Good Hope", usesSpan: false },
    ],
  },
  { group: "Gas", items: [{ value: "gas_storage_vs_last_year", label: "Gas storage vs a year ago", usesSpan: false }] },
  { group: "Prices", items: [{ value: "diesel_pass_through", label: "Diesel pass-through (2020-22)", usesSpan: false }] },
  { group: "Coverage", items: [{ value: "data_series", label: "Data in ATLAS", usesSpan: false }] },
];
export const LAYER_LABEL = Object.fromEntries(COUNTRY_LAYERS.flatMap((g) => g.items.map((i) => [i.value, i.label]))) as Record<
  CountryLayer,
  string
>;

// Diverging: orange below zero, blue above, a neutral grey around zero (never green/red). Its
// own steps per theme: on dark land the strongest step is the lightest, on light land the darkest.
const RAMPS = {
  light: {
    neutral: "#dedcd6",
    up: ["#cde2fb", "#86b6ef", "#3987e5", "#184f95"],
    down: ["#fbd9c4", "#f4a476", "#e0662b", "#9c3a10"],
  },
  dark: {
    neutral: "#3a404c",
    up: ["#1e3a5f", "#245ea3", "#3987e5", "#9ec5f4"],
    down: ["#5a2a14", "#9c4219", "#e0662b", "#f6b48a"],
  },
};

export type LegendStep = { colour: string; label: string };
export type Shading = { colours: Record<string, string>; legend: LegendStep[] };

const compact = (v: number) =>
  Math.abs(v) >= 1e9
    ? `${(v / 1e9).toFixed(2)}B`
    : Math.abs(v) >= 1e6
      ? `${(v / 1e6).toFixed(1)}M`
      : Math.abs(v) >= 1e3
        ? `${(v / 1e3).toFixed(0)}K`
        : v.toFixed(0);
const signed = (v: number, unit: string) =>
  `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(Math.abs(v) >= 10 ? 0 : 1)}${unit}`;

function quantile(sorted: number[], q: number): number {
  if (!sorted.length) return 0;
  const i = (sorted.length - 1) * q;
  const lo = Math.floor(i);
  return sorted[lo] + (sorted[Math.min(lo + 1, sorted.length - 1)] - sorted[lo]) * (i - lo);
}

/** Colour every country with a value. Sequential measures (counts, population) use quantile
 * classes on the blue ramp (they are heavy-tailed). Diverging measures put zero at grey and scale
 * each side to its own 95th percentile, so a +700% outlier on one side cannot flatten a -28%
 * range on the other, and the legend never shows a band nothing can reach. */
export function shade(m: Schemas["CountryMeasure"], dark: boolean): Shading {
  const ramp = dark ? RAMPS.dark : RAMPS.light;
  const colours: Record<string, string> = {};
  if (!m.values.length) return { colours, legend: [] };
  if (m.scale === "sequential") {
    const vals = m.values.map((v) => v.value).sort((a, b) => a - b);
    const edges = [...new Set([vals[0], ...[0.2, 0.4, 0.6, 0.8].map((q) => quantile(vals, q)), vals[vals.length - 1]])];
    const steps = [ramp.neutral, ...ramp.up].slice(0, Math.max(edges.length - 1, 1));
    for (const v of m.values) {
      const i = edges.slice(1, -1).filter((c) => v.value > c).length;
      colours[v.entity_id] = steps[Math.min(i, steps.length - 1)];
    }
    const legend = steps.map((colour, i) => ({
      colour,
      label: (edges.length > 1 ? `${compact(edges[i])} to ${compact(edges[i + 1])}` : compact(edges[0])) + (m.unit === "%" ? "%" : ""),
    }));
    return { colours, legend };
  }
  const unit = m.unit === "per 1,000" ? "" : m.unit === "%" ? "%" : "";
  const c = m.center ?? 0; // values are shaded as distance from the midpoint
  const neg = m.values.filter((v) => v.value < c).map((v) => c - v.value).sort((a, b) => a - b);
  const pos = m.values.filter((v) => v.value > c).map((v) => v.value - c).sort((a, b) => a - b);
  const side = (vals: number[]) => {
    const top = Math.max(quantile(vals, 0.95), 1e-9);
    return { near: 0.1 * top, cuts: [0.25, 0.5, 0.75].map((q) => q * top) };
  };
  const down = side(neg);
  const up = side(pos);
  for (const v of m.values) {
    const s = v.value < c ? down : up;
    const a = Math.abs(v.value - c);
    colours[v.entity_id] = a <= s.near ? ramp.neutral : (v.value < c ? ramp.down : ramp.up)[s.cuts.filter((k) => a > k).length];
  }
  const f = (x: number) => (c ? (x + c).toFixed(2) : signed(x, unit));
  const legend: LegendStep[] = [];
  if (neg.length) {
    legend.push(
      { colour: ramp.down[3], label: `below ${f(-down.cuts[2])}` },
      { colour: ramp.down[2], label: `${f(-down.cuts[2])} to ${f(-down.cuts[1])}` },
      { colour: ramp.down[1], label: `${f(-down.cuts[1])} to ${f(-down.cuts[0])}` },
      { colour: ramp.down[0], label: `${f(-down.cuts[0])} to ${f(-down.near)}` },
    );
  }
  legend.push({ colour: ramp.neutral, label: c ? `about ${c}` : "about no change" });
  if (pos.length) {
    legend.push(
      { colour: ramp.up[0], label: `${f(up.near)} to ${f(up.cuts[0])}` },
      { colour: ramp.up[1], label: `${f(up.cuts[0])} to ${f(up.cuts[1])}` },
      { colour: ramp.up[2], label: `${f(up.cuts[1])} to ${f(up.cuts[2])}` },
      { colour: ramp.up[3], label: `above ${f(up.cuts[2])}` },
    );
  }
  return { colours, legend };
}

const years = (v: Schemas["CountryValue"]) => (v.from_year && v.from_year !== v.year ? `${v.from_year}–${v.year}` : `${v.year}`);

/** One country's value under a layer, for the hover readout. */
export function describe(m: Schemas["CountryMeasure"], v: Schemas["CountryValue"] | undefined): string {
  if (!v) return "no data";
  if (m.measure === "data_series") return `${v.value} series`;
  if (m.measure === "gas_storage_vs_last_year")
    return `${signed(v.value, "")} points · ${(v.from_value ?? 0).toFixed(1)}% full a year ago → ${(v.to_value ?? 0).toFixed(1)}% (${v.year})`;
  if (m.measure.startsWith("via_"))
    return `${v.value.toFixed(0)}% of crude imports · ${Math.round(v.to_value ?? 0).toLocaleString()} kt (${v.from_year}–${v.year})`;
  if (m.measure === "diesel_pass_through")
    return `${v.value.toFixed(2)} · diesel $${(v.from_value ?? 0).toFixed(2)}/L (Dec ${v.from_year}) → $${(v.to_value ?? 0).toFixed(2)}/L (Jun ${v.year})`;
  if (m.measure === "population") return `${compact(v.value)} (${v.year})`;
  if (m.measure === "days_of_cover") {
    const month = v.month ? new Date(v.month + "T00:00:00Z").toLocaleDateString("en-GB", { month: "short", year: "numeric", timeZone: "UTC" }) : `${v.year}`;
    return `${Math.round(v.value)} days · ${compact((v.from_value ?? 0) * 1000)} t in stock ÷ ${compact((v.to_value ?? 0) * 1000)} t used a day (${month}, JODI)`;
  }
  if (m.measure === "refining_capacity") return `${Math.round(v.value).toLocaleString()} kb/d at the end of ${v.year} (EI)`;
  if (m.measure === "net_migration_rate") {
    const people = v.to_value ?? 0;
    return `${signed(v.value, "")} per 1,000 · ${people >= 0 ? "+" : "−"}${compact(Math.abs(people))} people (${years(v)})`;
  }
  if (m.measure === "population_growth") return `${signed(v.value, "%")} a year${v.from_year !== v.year ? " on average" : ""} (${years(v)})`;
  if (v.unit === "kbbl_d") {
    const rate = (x: number | null | undefined) => `${Math.round(x ?? 0).toLocaleString()} kb/d`;
    return `${signed(v.value, "%")} · ${rate(v.from_value)} (${v.from_year}) → ${rate(v.to_value)} (${v.year}), EIA`;
  }
  const unit = v.unit === "persons" ? "" : ` ${v.unit ?? ""}`;
  return `${signed(v.value, "%")} · ${compact(v.from_value ?? 0)}${unit} (${v.from_year}) → ${compact(v.to_value ?? 0)}${unit} (${v.year})`;
}
