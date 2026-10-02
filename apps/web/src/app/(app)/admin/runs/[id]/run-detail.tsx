// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import Link from "next/link";
import { ResourceView } from "@/components/resource-view";
import { StatusChip } from "@/components/status-chip";
import { Alert } from "@/components/ui/alert";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

const ms = (a: string, b: string) => Math.max(0, new Date(b).getTime() - new Date(a).getTime());

export function RunDetail({ id }: { id: string }) {
  const run = useResource(() => api.GET("/api/v1/admin/runs/{run_id}", { params: { path: { run_id: id } } }));
  return (
    <ResourceView resource={run} rows={6}>
      {(r) => (
        <>
          <PageHeader
            question={`Run of ${r.dataset_id}`}
            subtitle={<span className="inline-flex flex-wrap items-center gap-2"><StatusChip status={r.status} /> {r.mode}{r.dry_run ? " · dry run" : ""} · {formatDateTime(r.started_at)} · by {r.requested_by} · {r.code_version}</span>}
            controls={<Link href="/admin/pipelines" className="text-accent underline underline-offset-2">All pipelines</Link>}
          />
          {r.error ? <div className="mb-4"><Alert tone="error">{r.error}</Alert></div> : null}
          <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
            <Panel title="Stages">
              <ol className="space-y-3">
                {r.steps.map((s) => (
                  <li key={s.step} className="flex items-start gap-3 text-base">
                    <span className="w-24 shrink-0 font-medium capitalize text-text">{s.step}</span>
                    <span className="shrink-0"><StatusChip status={s.status} /></span>
                    <span className="min-w-0 flex-1 text-muted">
                      {s.detail}
                      {Object.keys(s.counts).length ? <span className="block text-sm text-faint">{Object.entries(s.counts).map(([k, v]) => `${k} ${v}`).join(" · ")}</span> : null}
                    </span>
                    <span className="shrink-0 text-sm text-faint">{ms(s.started_at, s.finished_at)} ms</span>
                  </li>
                ))}
              </ol>
            </Panel>
            <div className="space-y-6">
              <Panel title="Quality checks">
                {r.quality.length ? (
                  <ul className="space-y-2 text-base">
                    {r.quality.map((q) => (
                      <li key={q.name}>
                        <span className="font-medium text-text">{q.name.replace("_", " ")}</span>{" "}
                        <span className={q.passed ? "text-ok" : q.severity === "fail" ? "text-bad" : "text-warn"}>
                          {q.passed ? "passed" : q.severity === "fail" ? "failed" : "warning"}
                        </span>
                        <div className="text-sm text-muted">{q.detail}</div>
                      </li>
                    ))}
                  </ul>
                ) : <p className="text-base text-muted">No checks ran in this run.</p>}
              </Panel>
              <Panel title="Raw artifacts">
                <ul className="space-y-2 text-sm">
                  {r.artifacts.map((a) => (
                    <li key={String(a.id)} className="text-muted">
                      <span className="text-text">{String(a.label)}</span> · {String(a.size_bytes)} bytes
                      <div className="truncate font-mono text-xs text-faint">{String(a.sha256)}</div>
                    </li>
                  ))}
                  {!r.artifacts.length ? <li className="text-muted">None stored (dry run or failed fetch).</li> : null}
                </ul>
                {r.quarantined ? <p className="mt-3 text-sm text-warn">{r.quarantined} records quarantined. See Quarantine.</p> : null}
              </Panel>
            </div>
          </div>
        </>
      )}
    </ResourceView>
  );
}
