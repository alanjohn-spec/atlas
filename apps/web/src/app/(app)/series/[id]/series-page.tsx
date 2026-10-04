// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import Link from "next/link";
import { buttonStyles } from "@/components/ui/button";
import { useMemo } from "react";
import { TimeChart } from "@/components/charts/time-chart";
import { CsvButton } from "@/components/csv-button";
import { WatchButton } from "@/components/watch-button";
import { WorldMarkets } from "@/components/world-markets";
import { MovesWith } from "@/components/moves-with";
import { ResourceView } from "@/components/resource-view";
import { SignalTable } from "@/components/signal-table";
import { SourceTrailProvider, TracedValue, useSourceTrail } from "@/components/source-trail";
import { DemoBadge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";
import { CADENCE } from "@/lib/values";

/** One series: its history, where every value comes from, what it has moved with, and what
 * ATLAS has flagged on it. */
export function SeriesPage({ id }: { id: string }) {
  const series = useResource(() => api.GET("/api/v1/series/{series_id}", { params: { path: { series_id: id } } }));
  return (
    <SourceTrailProvider>
      <ResourceView resource={series} rows={6}>{(e) => <Body s={e.data} meta={e.meta} />}</ResourceView>
    </SourceTrailProvider>
  );
}

function n(v: number): string {
  return v.toLocaleString("en-US", { maximumFractionDigits: 3 });
}

function Body({ s, meta }: { s: Schemas["SeriesSummary"]; meta: Schemas["DataMeta"] }) {
  const data = useResource(() => api.GET("/api/v1/series/{series_id}/observations", { params: { path: { series_id: s.id } } }));
  const signals = useResource(() => api.GET("/api/v1/signals", { params: { query: { range: "1y", limit: 50, entity_id: s.entity_id } } }));
  const source = meta.sources[0];
  return (
    <>
      <PageHeader
        question={s.name}
        subtitle={
          <span className="inline-flex flex-wrap items-center gap-2">
            <Link className="text-accent underline underline-offset-2" href={`/entities/${s.entity_id}`}>{s.entity_name}</Link>
            <span>· {s.metric_name} · {CADENCE[s.frequency] ?? s.frequency} · {s.unit}</span>
            {s.venue_or_benchmark ? <span>· {s.venue_or_benchmark}</span> : null}
            {s.is_demo ? <DemoBadge /> : null}
          </span>
        }
        controls={
          <div className="flex items-start gap-2">
            <WatchButton seriesId={s.id} label={s.name} />
            <Link href={`/compare?ids=${s.id}~1&range=5y`} className={buttonStyles({ size: "sm" })}>
              Compare
            </Link>
            <ExportButton seriesId={s.id} />
          </div>
        }
      />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-6">
          <ResourceView resource={data} rows={6}>
            {(e) => <History s={s} points={e.data.points} />}
          </ResourceView>
          <Panel title="Moves with">
            <MovesWith seriesId={s.id} />
          </Panel>
          <WorldMarkets seriesId={s.id} />
          <section aria-label="Flagged on this series" className="space-y-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-faint">Most recent flag (last 12 months)</h2>
            <ResourceView resource={signals} rows={3}>
              {(e) => {
                const mine = e.data
                  .map((c) => ({ ...c, signals: c.signals.filter((x) => x.series_id === s.id) }))
                  .filter((c) => c.signals.length)
                  .map((c) => ({ ...c, id: null, headline: c.signals[0].headline, rationale: null }));
                return mine.length ? <SignalTable clusters={mine} /> : <p className="text-sm text-muted">Nothing unusual was flagged on this series in the last year.</p>;
              }}
            </ResourceView>
          </section>
        </div>
        <Panel title="Where this comes from">
          {source ? (
            <div className="space-y-1 text-base">
              <div className="font-medium text-text">{source.name}</div>
              <div className="text-muted">Published by {source.publisher}</div>
              <div className="text-muted">Attribution: {source.attribution}</div>
              {source.licence_url ? (
                <a className="text-sm text-accent underline underline-offset-2" href={source.licence_url} target="_blank" rel="noreferrer">Licence terms</a>
              ) : null}
            </div>
          ) : null}
          <p className="mt-3 text-sm text-faint">
            {CADENCE[s.frequency] ?? s.frequency} data{meta.as_of ? `, last updated ${formatDateTime(meta.as_of)}` : ""}. Click any value, or any point on the chart,
            to see the raw file, the run that loaded it and every revision.
          </p>
        </Panel>
      </div>
    </>
  );
}

function History({ s, points }: { s: Schemas["SeriesSummary"]; points: Schemas["Point"][] }) {
  const open = useSourceTrail();
  const line = useMemo(() => points.filter((p) => p.value != null).map((p) => [p.period_start, p.value as number] as [string, number]), [points]);
  const format = useMemo(() => (v: number) => `${n(v)} ${s.unit}`, [s.unit]);
  const recent = points.slice(-12).reverse();
  return (
    <>
      <Panel title={`${points.length.toLocaleString("en-US")} values`}>
        <TimeChart points={line} highlight={null} band={null} unit={s.unit} label={s.name} format={format} onPick={(period) => open({ seriesId: s.id, period, label: s.name })} />
      </Panel>
      <Panel title="Latest values">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wider text-faint">
              <th className="pb-1 font-medium">Period</th>
              <th className="pb-1 text-right font-medium">Value</th>
              <th className="pb-1 text-right font-medium">Revision</th>
            </tr>
          </thead>
          <tbody>
            {recent.map((p) => (
              <tr key={p.period_start} className="border-t border-border">
                <td className="num py-1.5 text-muted">{p.period_start}</td>
                <td className="py-1.5 text-right text-text">
                  {p.value != null ? (
                    <TracedValue seriesId={s.id} period={p.period_start} label={s.name}>{n(p.value)} {s.unit}</TracedValue>
                  ) : "—"}
                </td>
                <td className="num py-1.5 text-right text-faint">{p.revision}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </>
  );
}

function ExportButton({ seriesId }: { seriesId: string }) {
  return (
    <CsvButton
      fallbackName="atlas-series.csv"
      fetch={() => api.GET("/api/v1/series/{series_id}/export", { params: { path: { series_id: seriesId } }, parseAs: "blob" })}
    />
  );
}
