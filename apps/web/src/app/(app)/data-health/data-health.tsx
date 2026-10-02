// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ChevronDown, Database } from "lucide-react";
import { useState } from "react";
import { ResourceView } from "@/components/resource-view";
import { StatusChip } from "@/components/status-chip";
import { DemoBadge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { api, type Schemas } from "@/lib/api";
import { formatCount, formatDate, formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

const CADENCE: Record<string, string> = { daily: "Daily", weekly: "Weekly", monthly: "Monthly", quarterly: "Quarterly", annual: "Annual" };

/** One row per dataset (Part 2): true cadence, last update, status, licence. */
export function DataHealth() {
  const datasets = useResource(() => api.GET("/api/v1/datasets"));
  return (
    <>
      <PageHeader
        question="Is the data current, and where does it come from?"
        subtitle="Public energy data is published daily, weekly or monthly. Nothing here is real-time; each row shows its true cadence and when it last updated."
      />
      <ResourceView resource={datasets} rows={4}>
        {(rows) =>
          rows.length === 0 ? (
            <EmptyState icon={<Database size={18} />} title="No datasets connected yet">
              Datasets appear here once they are loaded and their licence allows us to show them.
            </EmptyState>
          ) : (
            <div className="overflow-hidden rounded-panel border border-border bg-surface">
              <table className="w-full text-base">
                <thead className="bg-surface-2 text-left text-sm text-faint">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Dataset</th>
                    <th className="hidden px-4 py-2.5 font-medium md:table-cell">Coverage</th>
                    <th className="hidden px-4 py-2.5 font-medium sm:table-cell">Cadence</th>
                    <th className="px-4 py-2.5 font-medium">Last updated</th>
                    <th className="px-4 py-2.5 font-medium">Status</th>
                    <th className="w-10" aria-label="Details" />
                  </tr>
                </thead>
                <tbody>{rows.map((d) => <Row key={d.id} d={d} />)}</tbody>
              </table>
            </div>
          )
        }
      </ResourceView>
    </>
  );
}

function Row({ d }: { d: Schemas["DatasetHealth"] }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <tr className="border-t border-border align-top">
        <td className="px-4 py-3">
          <div className="flex flex-wrap items-center gap-2 font-medium text-text">{d.name}{d.is_demo ? <DemoBadge /> : null}</div>
          <div className="text-sm text-muted">{d.publisher} · {formatCount(d.series_count)} series</div>
        </td>
        <td className="hidden px-4 py-3 text-muted md:table-cell">
          {d.coverage_start && d.coverage_end ? `${formatDate(d.coverage_start)} – ${formatDate(d.coverage_end)}` : "—"}
        </td>
        <td className="hidden px-4 py-3 text-muted sm:table-cell">{CADENCE[d.cadence] ?? d.cadence}</td>
        <td className="px-4 py-3 text-muted">{d.last_updated ? formatDateTime(d.last_updated) : "Never"}</td>
        <td className="px-4 py-3"><StatusChip status={d.status} /></td>
        <td className="px-2 py-3">
          <button
            type="button"
            aria-expanded={open}
            aria-label={`${open ? "Hide" : "Show"} methodology and licence for ${d.name}`}
            onClick={() => setOpen((o) => !o)}
            className="rounded-control p-1 text-muted hover:bg-surface-2"
          >
            <ChevronDown size={16} className={open ? "rotate-180 transition-transform" : "transition-transform"} aria-hidden />
          </button>
        </td>
      </tr>
      {open ? (
        <tr className="border-t border-border bg-surface-2/50">
          <td colSpan={6} className="px-4 py-4">
            <div className="grid gap-6 text-base md:grid-cols-2">
              <div>
                <h3 className="mb-1 text-sm font-medium text-faint">Methodology</h3>
                <ul className="list-disc space-y-1 pl-5 text-muted">{d.methodology.map((m) => <li key={m}>{m}</li>)}</ul>
              </div>
              <div>
                <h3 className="mb-1 text-sm font-medium text-faint">Licence and attribution</h3>
                <p className="text-text">{d.licence.name}{d.licence.tier ? ` · tier ${d.licence.tier}` : ""}</p>
                {d.licence.attribution ? <p className="text-muted">Attribution: {d.licence.attribution}</p> : null}
                {d.licence.url && !d.is_demo ? (
                  <a className="text-accent underline underline-offset-2" href={d.licence.url} target="_blank" rel="noreferrer">Licence terms</a>
                ) : null}
                <p className="mt-2 text-sm text-faint">{formatCount(d.observation_count)} values · {d.source}</p>
              </div>
            </div>
          </td>
        </tr>
      ) : null}
    </>
  );
}
