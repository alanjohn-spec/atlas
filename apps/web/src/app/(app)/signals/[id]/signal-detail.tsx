// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ChevronDown } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";
import { TimeChart, type Band } from "@/components/charts/time-chart";
import { ResourceView } from "@/components/resource-view";
import { Badge, DemoBadge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";
import { CADENCE, formatValue } from "@/lib/values";

/** Signal detail in the spec's fixed order (Part 2). Built so far: (1) headline and number,
 * (2) chart with the normal range and the flagged period, (3) why it is flagged, with the
 * calculation one click away. "Moves with", evidence and impact join in Slices 6–7. */
export function SignalDetail({ id }: { id: string }) {
  const detail = useResource(() => api.GET("/api/v1/signals/{signal_id}", { params: { path: { signal_id: id } } }));
  return <ResourceView resource={detail} rows={6}>{(e) => <Body d={e.data} meta={e.meta} />}</ResourceView>;
}

const BASELINE_LABEL: Record<string, string> = { level: "Usual level", year_on_year: "A year earlier", move: "Previous" };

function Body({ d, meta }: { d: Schemas["SignalDetail"]; meta: Schemas["DataMeta"] }) {
  const [open, setOpen] = useState(false);
  const c = d.card;
  const unit = c.unit_symbol;
  const format = useMemo(() => (v: number) => formatValue(v, unit), [unit]);
  const points = useMemo(() => d.history.map((h) => [h.period, h.value] as [string, number]), [d.history]);
  const band: Band | null = useMemo(() => {
    // The baseline is the robust centre (the same-period median), so the spread comes from the
    // robust score too.
    if (c.basis !== "level" || d.baseline_value == null || d.robust_score == null || d.robust_score === 0) return null;
    const spread = Math.abs((c.current_value - d.baseline_value) / d.robust_score);
    return { low: d.baseline_value - 2 * spread, high: d.baseline_value + 2 * spread, label: "usual range (median ± 2 robust SD)" };
  }, [c, d.baseline_value, d.robust_score]);
  const highlight = useMemo(() => ({ date: String(c.period_start), direction: c.direction, text: format(c.current_value) }), [c, format]);
  return (
    <>
      <PageHeader
        question={c.headline}
        subtitle={
          <span className="inline-flex flex-wrap items-center gap-2">
            <Badge tone={c.severity === "high" ? "warn" : "neutral"}>{c.severity === "high" ? "High" : "Notable"}</Badge>
            <span>confidence {c.confidence}</span>
            <span aria-hidden>·</span>
            <Link className="text-accent underline underline-offset-2" href={`/entities/${c.entity_id}`}>{c.entity_name}</Link>
            <span>· {c.metric_name} · {CADENCE[c.frequency] ?? c.frequency}</span>
            {c.is_demo ? <DemoBadge /> : null}
          </span>
        }
      />
      <dl className="mb-5 grid grid-cols-2 overflow-hidden rounded-panel border border-border bg-surface sm:grid-cols-3 lg:grid-cols-6">
        {[
          ["Last", format(c.current_value), c.direction],
          [BASELINE_LABEL[c.basis] ?? "Previous", d.baseline_value != null ? format(d.baseline_value) : "—", null],
          ["Robust score", d.robust_score != null ? `${d.robust_score > 0 ? "+" : ""}${d.robust_score.toFixed(1)}σ` : "—", c.direction],
          ["Classic score", d.score != null ? `${d.score > 0 ? "+" : ""}${d.score.toFixed(1)}σ` : "—", null],
          ["Compared with", `${d.sample_size} values`, null],
          ["Period", String(c.period_start), null],
        ].map(([k, v, dir]) => (
          <div key={String(k)} className="border-b border-r border-border px-3 py-2">
            <dt className="text-xs font-medium uppercase tracking-wider text-faint">{k}</dt>
            <dd className={`num text-lg ${dir === "up" ? "text-up" : dir === "down" ? "text-down" : "text-text"}`}>{v}</dd>
          </div>
        ))}
      </dl>
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="space-y-6">
          <Panel title={c.series_name}>
            <TimeChart points={points} highlight={highlight} band={band} unit={unit} label={c.series_name} format={format} />
          </Panel>
          <Panel title="Why this is flagged">
            <p className="text-md text-text">{c.explanation}</p>
            {c.revision_note ? <p className={`mt-2 text-sm ${c.data_revised ? "text-warn" : "text-faint"}`}>{c.revision_note}</p> : null}
            <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="mt-4 inline-flex items-center gap-1 text-sm font-medium text-accent">
              <ChevronDown size={14} className={open ? "rotate-180" : ""} aria-hidden /> {open ? "Hide" : "Show"} the calculation
            </button>
            {open ? (
              <div className="mt-3 space-y-2 rounded-control bg-surface-2 p-3 text-sm text-muted">
                <p className="text-text">{d.calculation}</p>
                <p>Baseline: {d.baseline_definition}. Window {d.window_start ?? "—"} to {d.window_end ?? "—"}; {d.sample_size} values compared.</p>
                <p>Method {d.method} ({d.code_version}); thresholds: notable at a robust score of {String(d.params.notable)}, high at {String(d.params.high)}. Computed {formatDateTime(d.computed_at)}.</p>
              </div>
            ) : null}
          </Panel>
        </div>
        <Panel title="Where this comes from">
          <ul className="space-y-3 text-base">
            {meta.sources.map((s) => (
              <li key={s.id}>
                <div className="flex items-center gap-2 font-medium text-text">{s.name} {s.is_demo ? <DemoBadge /> : null}</div>
                <div className="text-muted">Attribution: {s.attribution}</div>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-sm text-faint">
            {CADENCE[c.frequency] ?? c.frequency} data, last updated {formatDateTime(c.last_updated)}. Each value&apos;s full trail (raw file, run, transformation) opens from the series page in the next release.
          </p>
        </Panel>
      </div>
    </>
  );
}
