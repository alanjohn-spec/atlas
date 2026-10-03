// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Eye } from "lucide-react";
import Link from "next/link";
import { useRef } from "react";
import type { Schemas } from "@/lib/api";
import { cn } from "@/lib/cn";
import { CADENCE, formatValue } from "@/lib/values";
import { Sparkline } from "./charts/sparkline";
import { useRowNavigation } from "./row-nav";

type Card = Schemas["SignalCard"];
type Cluster = Schemas["Cluster"];

const GRID = "grid grid-cols-[44px_minmax(0,1.6fr)_minmax(110px,0.8fr)_86px_128px_minmax(84px,0.6fr)] items-center gap-x-4";

/** The Overview's instrument table (BRIEF v2): severity, market, last value, change, trend,
 * period. Related moves sit under one story heading. Rows open their evidence. */
export function SignalTable({ clusters }: { clusters: Cluster[] }) {
  const ref = useRef<HTMLDivElement>(null);
  useRowNavigation(ref);
  return (
    <div ref={ref} role="table" aria-label="Signals" className="overflow-x-auto rounded-panel border border-border bg-surface">
      <div role="row" className={cn(GRID, "min-w-[760px] border-b border-border px-3 py-2 text-xs font-medium uppercase tracking-wider text-faint")}>
        <span role="columnheader">Sev</span>
        <span role="columnheader">Market</span>
        <span role="columnheader" className="text-right">Last</span>
        <span role="columnheader" className="text-right">Change</span>
        <span role="columnheader">Trend</span>
        <span role="columnheader">Period</span>
      </div>
      {clusters.map((c) =>
        c.signals.length > 1 ? (
          // The rail marks which rows belong to the story; a row after it stands alone.
          <div key={c.id ?? c.headline} role="rowgroup" aria-label={c.headline} className="border-b border-l-2 border-b-border border-l-accent/60 last:border-b-0">
            <div role="row" className="flex min-w-[760px] items-baseline gap-3 bg-surface-2/60 px-3 py-1.5">
              <span role="cell" aria-colspan={6} className="flex items-baseline gap-3">
                <span className="text-sm font-semibold text-text">{c.headline}</span>
                {c.rationale ? <span className="text-xs text-faint">grouped: {c.rationale}</span> : null}
              </span>
            </div>
            {c.signals.map((s) => <Row key={s.id} s={s} nested />)}
          </div>
        ) : (
          <Row key={c.signals[0].id} s={c.signals[0]} />
        ),
      )}
    </div>
  );
}

function Row({ s, nested = false }: { s: Card; nested?: boolean }) {
  const up = s.direction === "up";
  const flat = s.direction === "flat";
  const arrow = flat ? "■" : up ? "▲" : "▼";
  const change =
    s.robust_score != null
      ? `${s.robust_score > 0 ? "+" : ""}${s.robust_score.toFixed(1)}σ`
      : s.pct_change != null
        ? `${s.pct_change > 0 ? "+" : ""}${s.pct_change.toFixed(1)}%`
        : "—";
  return (
    <Link
      href={`/signals/${s.id}`}
      data-row
      role="row"
      aria-label={s.headline}
      className={cn(
        GRID,
        "min-w-[760px] border-b border-border px-3 py-2 last:border-b-0 hover:bg-surface-2 focus-visible:bg-surface-2 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-accent",
        nested && "pl-6",
      )}
    >
      <span role="cell"><Severity level={s.severity} /></span>
      <span role="cell" className="min-w-0">
        <span className="flex items-center gap-2">
          <span className="truncate text-base font-medium text-text">{s.series_name}</span>
          {s.watched ? <Eye size={12} className="shrink-0 text-accent" aria-label="On your watchlist" /> : null}
          {s.is_demo ? <span className="shrink-0 rounded-sm bg-demo-bg px-1 text-[10px] font-semibold tracking-wider text-demo-fg">DEMO</span> : null}
          {s.data_revised ? <span className="shrink-0 text-[10px] uppercase tracking-wider text-warn">revised</span> : null}
        </span>
        <span className="block truncate text-sm text-muted">{s.headline}</span>
      </span>
      <span role="cell" className="num text-right text-base text-text">{formatValue(s.current_value, s.unit_symbol)}</span>
      <span role="cell" className={cn("num text-right text-base", flat ? "text-muted" : up ? "text-up" : "text-down")}>
        <span aria-hidden className="mr-1 text-[10px]">{arrow}</span>
        <span className="sr-only">{up ? "up" : flat ? "flat" : "down"} </span>
        {change}
      </span>
      <span role="cell"><Sparkline values={s.sparkline} direction={s.direction} label={`${s.series_name}, last ${s.sparkline.length} values`} /></span>
      <span role="cell" className="min-w-0 text-sm text-muted">
        <span className="num block">{s.period_start}</span>
        <span className="block text-faint">{CADENCE[s.frequency] ?? s.frequency}</span>
      </span>
    </Link>
  );
}

function Severity({ level }: { level: string }) {
  const filled = level === "high" ? 3 : level === "notable" ? 2 : 1;
  return (
    <span className="flex items-end gap-0.5" title={level === "high" ? "High" : "Notable"}>
      <span className="sr-only">{level === "high" ? "High" : "Notable"}</span>
      {[1, 2, 3].map((i) => (
        <span key={i} aria-hidden className={cn("w-1.5 rounded-sm", i <= filled ? "bg-warn" : "bg-border-strong")} style={{ height: 6 + i * 4 }} />
      ))}
    </span>
  );
}
