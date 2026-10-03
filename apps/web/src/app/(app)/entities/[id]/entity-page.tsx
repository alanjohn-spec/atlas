// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import Link from "next/link";
import { Overview, Sources } from "@/components/explore/entity-panel";
import { ResourceView } from "@/components/resource-view";
import { SignalTable } from "@/components/signal-table";
import { WatchButton } from "@/components/watch-button";
import { DemoBadge } from "@/components/ui/badge";
import { buttonStyles } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { useResource } from "@/lib/use-resource";
import { CADENCE } from "@/lib/values";

/** One template for every entity type (Part 2): overview, what changed here, the data about it,
 * commodity facts, and sources. Sections render only when they have content; Impact (causal
 * links) joins in Slice 7. */
export function EntityPage({ id }: { id: string }) {
  const detail = useResource(() => api.GET("/api/v1/entities/{entity_id}", { params: { path: { entity_id: id } } }));
  return (
    <ResourceView resource={detail} rows={6}>
      {(envelope) => <Content detail={envelope.data} meta={envelope.meta} />}
    </ResourceView>
  );
}

function Content({ detail, meta }: { detail: Schemas["EntityDetail"]; meta: Schemas["DataMeta"] }) {
  const context = detail.ancestors.map((a) => a.name).join(" › ");
  const onMap = detail.geometry_kind !== "none";
  return (
    <>
      <PageHeader
        question={detail.name}
        subtitle={
          <span className="inline-flex flex-wrap items-center gap-2">
            {detail.type_name}
            {context ? <span>· {context}</span> : null}
            {detail.is_demo ? <DemoBadge /> : null}
          </span>
        }
        controls={
          <div className="flex items-start gap-2">
            <WatchButton entityId={detail.id} label={detail.name} />
            {onMap ? <Link href={`/explore?entity=${detail.id}`} className={buttonStyles({ variant: "secondary" })}>Show on map</Link> : null}
          </div>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-6">
          <Panel title="Overview">
            <Overview detail={detail} />
          </Panel>
          <Changed id={detail.id} />
          <DataAbout id={detail.id} />
          {detail.commodity ? (
            <Panel title="Commodity">
              <dl className="grid grid-cols-[160px_1fr] gap-y-2 text-base">
                <dt className="text-muted">Class</dt>
                <dd>{detail.commodity.commodity_class.replace("_", " ")}</dd>
                <dt className="text-muted">Canonical unit</dt>
                <dd>{detail.commodity.canonical_unit}</dd>
                {detail.commodity.parent ? (
                  <>
                    <dt className="text-muted">Part of</dt>
                    <dd><Link className="text-accent underline underline-offset-2" href={`/entities/${detail.commodity.parent.id}`}>{detail.commodity.parent.name}</Link></dd>
                  </>
                ) : null}
                {detail.commodity.variants.length ? (
                  <>
                    <dt className="text-muted">Grades and products</dt>
                    <dd className="flex flex-wrap gap-x-3">
                      {detail.commodity.variants.map((v) => (
                        <Link key={v.id} className="text-accent underline underline-offset-2" href={`/entities/${v.id}`}>{v.name}</Link>
                      ))}
                    </dd>
                  </>
                ) : null}
              </dl>
            </Panel>
          ) : null}
        </div>
        <Panel title="Where this comes from">
          <Sources meta={meta} detail={detail} />
        </Panel>
      </div>
    </>
  );
}

/** Signals on this entity or anything inside it (a state includes its refineries). */
function Changed({ id }: { id: string }) {
  const feed = useResource(() => api.GET("/api/v1/signals", { params: { query: { range: "90d", limit: 20, entity_id: id } } }));
  if (feed.state === "ready" && !feed.data.data.length) return null;
  return (
    <section aria-label="What changed here" className="space-y-2">
      <h2 className="text-xs font-semibold uppercase tracking-wider text-faint">What changed here (last 90 days)</h2>
      <ResourceView resource={feed} rows={3}>{(e) => <SignalTable clusters={e.data} />}</ResourceView>
    </section>
  );
}

function DataAbout({ id }: { id: string }) {
  const series = useResource(() => api.GET("/api/v1/series", { params: { query: { entity_id: id } } }));
  if (series.state === "ready" && !series.data.data.length) return null;
  return (
    <Panel title="Data about it">
      <ResourceView resource={series} rows={4}>
        {(e) => (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wider text-faint">
                <th className="pb-1 font-medium">Series</th>
                <th className="pb-1 text-right font-medium">Latest</th>
                <th className="pb-1 pl-3 font-medium">Period</th>
              </tr>
            </thead>
            <tbody>
              {e.data.map((s) => (
                <tr key={s.id} className="border-t border-border">
                  <td className="py-1.5 pr-3">
                    <Link href={`/series/${s.id}`} className="text-text underline-offset-2 hover:underline">{s.name}</Link>{" "}
                    {s.is_demo ? <DemoBadge /> : null}
                  </td>
                  <td className="num py-1.5 text-right text-text">
                    {s.latest_value != null ? `${s.latest_value.toLocaleString("en-US", { maximumFractionDigits: 2 })} ${s.unit}` : "—"}
                  </td>
                  <td className="num py-1.5 pl-3 text-muted">
                    {s.latest_period ?? "—"} <span className="text-faint">{CADENCE[s.frequency] ?? s.frequency}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ResourceView>
    </Panel>
  );
}
