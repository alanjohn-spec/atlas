// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ChevronDown } from "lucide-react";
import Link from "next/link";
import { useMemo, useState, type ReactNode } from "react";
import { TimeChart, type Band } from "@/components/charts/time-chart";
import { MovesWith } from "@/components/moves-with";
import { ResourceView } from "@/components/resource-view";
import { SeriesImpact } from "@/components/series-impact";
import { WorldMarkets } from "@/components/world-markets";
import { WatchButton } from "@/components/watch-button";
import { SourceTrailProvider, TracedValue, useSourceTrail } from "@/components/source-trail";
import { Badge, DemoBadge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";
import { CADENCE, formatValue } from "@/lib/values";

/** Signal detail in the spec's fixed order (Part 2): (1) headline and number, (2) chart with
 * the normal range and the flagged period, (3) why it is flagged, with the calculation one click
 * away, (4) what it has historically moved with, (5) where it comes from. Every observed number
 * opens its source trail; derived numbers open the calculation; (6) impact through curated,
 * evidenced links only. */
export function SignalDetail({ id }: { id: string }) {
  const detail = useResource(() => api.GET("/api/v1/signals/{signal_id}", { params: { path: { signal_id: id } } }));
  return (
    <SourceTrailProvider>
      <ResourceView resource={detail} rows={6}>{(e) => <Body d={e.data} meta={e.meta} />}</ResourceView>
    </SourceTrailProvider>
  );
}

/** The period the baseline value was read from, when it is an observation (the previous period
 * for a move, the same period a year earlier for a year-on-year change). */
function baselinePeriod(basis: string, period: string, history: { period: string }[]): string | null {
  const at = history.findIndex((h) => h.period === period);
  if (basis === "move") return at > 0 ? history[at - 1].period : null;
  if (basis !== "year_on_year") return null;
  const target = new Date(period);
  target.setFullYear(target.getFullYear() - 1);
  let best: string | null = null;
  let gap = Infinity;
  for (const h of history) {
    const g = Math.abs(new Date(h.period).getTime() - target.getTime());
    if (g < gap) {
      gap = g;
      best = h.period;
    }
  }
  return gap <= 4 * 86_400_000 ? best : null;
}

const BASELINE_LABEL: Record<string, string> = { level: "Usual level", year_on_year: "A year earlier", move: "Previous" };

function Body({ d, meta }: { d: Schemas["SignalDetail"]; meta: Schemas["DataMeta"] }) {
  const [open, setOpen] = useState(false);
  const trail = useSourceTrail();
  const c = d.card;
  const before = baselinePeriod(c.basis, String(c.period_start), d.history);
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
        controls={<WatchButton seriesId={c.series_id} label={c.series_name} />}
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
        <Stat label="Last" tone={c.direction}>
          <TracedValue seriesId={c.series_id} period={String(c.period_start)} label={c.series_name}>{format(c.current_value)}</TracedValue>
        </Stat>
        <Stat label={BASELINE_LABEL[c.basis] ?? "Previous"}>
          {d.baseline_value == null ? "—" : before ? (
            <TracedValue seriesId={c.series_id} period={before} label={c.series_name}>{format(d.baseline_value)}</TracedValue>
          ) : (
            <button type="button" className="num underline decoration-dotted underline-offset-4" title="Derived: open the calculation" onClick={() => setOpen(true)}>
              {format(d.baseline_value)}
            </button>
          )}
        </Stat>
        <Stat label="Robust score" tone={c.direction}>
          {d.robust_score != null ? (
            <button type="button" className="num underline decoration-dotted underline-offset-4" title="Derived: open the calculation" onClick={() => setOpen(true)}>
              {`${d.robust_score > 0 ? "+" : ""}${d.robust_score.toFixed(1)}σ`}
            </button>
          ) : "—"}
        </Stat>
        <Stat label="Classic score">{d.score != null ? `${d.score > 0 ? "+" : ""}${d.score.toFixed(1)}σ` : "—"}</Stat>
        <Stat label="Compared with">{`${d.sample_size} values`}</Stat>
        <Stat label="Period">{String(c.period_start)}</Stat>
      </dl>
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="space-y-6">
          <Panel title={c.series_name}>
            <TimeChart
              points={points}
              highlight={highlight}
              band={band}
              unit={unit}
              label={c.series_name}
              format={format}
              onPick={(period) => trail({ seriesId: c.series_id, period, label: c.series_name })}
            />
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
          <Panel title="Moves with" aside={<Link href={`/series/${c.series_id}`} className="text-xs text-accent underline underline-offset-2">Open the series</Link>}>
            <MovesWith seriesId={c.series_id} />
          </Panel>
          <Panel title="Impact">
            <SeriesImpact seriesId={c.series_id} />
          </Panel>
          <WorldMarkets seriesId={c.series_id} />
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
            {CADENCE[c.frequency] ?? c.frequency} data, last updated {formatDateTime(c.last_updated)}. Click a value or a point on the chart for its full trail: raw file, run, conversion and revisions.
          </p>
        </Panel>
      </div>
    </>
  );
}

function Stat({ label, tone, children }: { label: string; tone?: string | null; children: ReactNode }) {
  return (
    <div className="border-b border-r border-border px-3 py-2">
      <dt className="text-xs font-medium uppercase tracking-wider text-faint">{label}</dt>
      <dd className={`num text-lg ${tone === "up" ? "text-up" : tone === "down" ? "text-down" : "text-text"}`}>{children}</dd>
    </div>
  );
}
