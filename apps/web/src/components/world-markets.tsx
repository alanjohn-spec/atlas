// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ChevronDown } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { useResource } from "@/lib/use-resource";
import { useMe } from "./me-context";
import { ResourceView } from "./resource-view";

type Link = Schemas["MarketLink"];

/** World markets that have moved most and least with a series. Operator-only: the index data
 * is personal-use (migration 0013), so customers never get this panel or its endpoint. The
 * sentences come from the API's wording policy: statistical, never "impact". */
export function WorldMarkets({ seriesId }: { seriesId: string }) {
  const me = useMe();
  if (!me.user.is_operator) return null;
  return (
    <Panel title="World markets">
      <Loaded seriesId={seriesId} />
    </Panel>
  );
}

function Loaded({ seriesId }: { seriesId: string }) {
  const markets = useResource(() => api.GET("/api/v1/series/{series_id}/markets", { params: { path: { series_id: seriesId } } }));
  const [open, setOpen] = useState(false);
  return (
    <ResourceView resource={markets} rows={4}>
      {(e) => {
        const d = e.data;
        if (!d.compared) {
          return (
            <EmptyState title="Not enough overlapping history" className="border-0 py-6">
              No market shares enough {d.frequency === "monthly" ? "months" : "weeks"} with this series to compare.
            </EmptyState>
          );
        }
        const unit = d.frequency === "monthly" ? "month" : "week";
        return (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
              <Badge tone="warn">Personal use · visible only to you</Badge>
              <span className="inline-flex items-center gap-1.5">
                <span aria-hidden className="inline-block h-2 w-3 rounded-sm bg-up" /> moved the same way
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span aria-hidden className="inline-block h-2 w-3 rounded-sm bg-down" /> moved the opposite way
              </span>
              <span>Line: 95% interval</span>
            </div>
            <div className="grid min-w-0 gap-6 md:grid-cols-2">
              <Column title="Moved most with it" links={d.most} unit={unit} />
              <Column title="Moved least with it" links={d.least} unit={unit} />
            </div>
            {d.insufficient.length ? (
              <p className="text-xs text-faint">Not enough overlap to compare: {d.insufficient.join(", ")}.</p>
            ) : null}
            <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="inline-flex items-center gap-1 text-xs font-medium text-accent">
              <ChevronDown size={12} className={open ? "rotate-180" : ""} aria-hidden /> {open ? "Hide" : "Show"} the method
            </button>
            {open ? (
              <div className="space-y-1 rounded-control bg-surface-2 p-2.5 text-xs text-muted">
                <p className="text-text">
                  {d.compared} markets compared, {d.window_start} to {d.window_end}. {d.transformation}
                </p>
                <p>{d.caveat}</p>
                <p>
                  Method {d.method}. Index data from Yahoo Finance for personal analysis only; Gulf markets are represented by US-listed MSCI
                  country ETFs (in USD) because their exchange indices have no history on that source.
                </p>
              </div>
            ) : null}
          </div>
        );
      }}
    </ResourceView>
  );
}

function Column({ title, links, unit }: { title: string; links: Link[]; unit: string }) {
  return (
    <section aria-label={title} className="min-w-0">
      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-faint">{title}</h3>
      <ul className="space-y-2.5">
        {links.map((l) => (
          <Row key={l.series_id} l={l} unit={unit} />
        ))}
      </ul>
    </section>
  );
}

/** A diverging strip from −1 to +1: the bar is r from zero, the thin line its interval. */
function Row({ l, unit }: { l: Link; unit: string }) {
  const x = (v: number) => `${((Math.max(-1, Math.min(1, v)) + 1) / 2) * 100}%`;
  const left = Math.min(0, l.r_pearson);
  const width = Math.abs(l.r_pearson) / 2;
  const tone = l.direction === "same" ? "bg-up" : "bg-down";
  const tip = `${l.sentence} r = ${l.r_pearson.toFixed(2)} (95% interval ${l.ci_low.toFixed(2)} to ${l.ci_high.toFixed(2)}), Spearman ${l.r_spearman.toFixed(2)}, ${l.n} ${unit}s.`;
  return (
    <li title={tip}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="min-w-0 truncate text-sm text-text">{l.market}</span>
        <span className="num shrink-0 text-sm text-muted">
          {l.r_pearson >= 0 ? "+" : "−"}
          {Math.abs(l.r_pearson).toFixed(2)}
          {l.clear ? null : <span className="ml-1.5 text-xs text-faint">no clear link</span>}
        </span>
      </div>
      <div className="relative mt-1 h-3" aria-hidden>
        <div className="absolute inset-x-0 top-1/2 h-px bg-border" />
        <div className="absolute top-0 h-3 w-px bg-border-strong" style={{ left: "50%" }} />
        <div className="absolute top-1/2 h-px -translate-y-1/2 bg-muted" style={{ left: x(l.ci_low), width: `calc(${x(l.ci_high)} - ${x(l.ci_low)})` }} />
        <div
          className={`absolute top-0.5 h-2 rounded-sm ${tone}`}
          style={{ left: `${((left + 1) / 2) * 100}%`, width: `max(2px, ${width * 100}%)` }}
        />
      </div>
      <p className="sr-only">{tip}</p>
    </li>
  );
}
