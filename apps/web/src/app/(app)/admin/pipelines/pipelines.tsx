// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import Link from "next/link";
import { useState } from "react";
import { ResourceView } from "@/components/resource-view";
import { StatusChip } from "@/components/status-chip";
import { Alert } from "@/components/ui/alert";
import { Badge, DemoBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { api, messageOf, type Schemas } from "@/lib/api";
import { formatCount, formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

/** Per dataset: status, last run with counts, next run, and one-click refresh (Part 5). */
export function Pipelines() {
  const rows = useResource(() => api.GET("/api/v1/admin/pipelines"));
  const [notice, setNotice] = useState<{ tone: "success" | "error"; text: string } | null>(null);

  async function queue(id: string, dryRun: boolean, reload: () => void) {
    const { error } = await api.POST("/api/v1/admin/pipelines/{dataset_id}/runs", {
      params: { path: { dataset_id: id } },
      body: { mode: "incremental", dry_run: dryRun },
    });
    setNotice(error ? { tone: "error", text: messageOf(error) } : { tone: "success", text: `${dryRun ? "Dry run" : "Refresh"} queued for ${id}. The worker picks it up within seconds.` });
    reload();
  }

  return (
    <>
      <PageHeader question="Are the pipelines healthy?" subtitle="Runs are carried out by the worker; refreshing here queues a job." />
      {notice ? <div className="mb-4"><Alert tone={notice.tone}>{notice.text}</Alert></div> : null}
      <ResourceView resource={rows} rows={4}>
        {(data, reload) => (
          <div className="overflow-x-auto rounded-panel border border-border bg-surface">
            <table className="w-full min-w-[860px] text-base">
              <thead className="bg-surface-2 text-left text-sm text-faint">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Dataset</th>
                  <th className="px-4 py-2.5 font-medium">Status</th>
                  <th className="px-4 py-2.5 font-medium">Last run</th>
                  <th className="px-4 py-2.5 text-right font-medium">New · revised · same · rejected</th>
                  <th className="px-4 py-2.5 font-medium">Next run</th>
                  <th className="px-4 py-2.5" aria-label="Actions" />
                </tr>
              </thead>
              <tbody>
                {data.map((r: Schemas["PipelineAdminRow"]) => {
                  const c = r.last_run_counts;
                  return (
                    <tr key={r.health.id} className="border-t border-border align-top">
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center gap-2 font-medium text-text">
                          {r.health.name} {r.health.is_demo ? <DemoBadge /> : null}
                          {!r.visible_to_customers ? <Badge tone="warn">Hidden: licence incomplete</Badge> : null}
                        </div>
                        <div className="text-sm text-muted"><code>{r.health.id}</code> · {r.schedule} UTC</div>
                      </td>
                      <td className="px-4 py-3"><StatusChip status={r.health.status} /></td>
                      <td className="px-4 py-3">
                        {r.last_run_id ? (
                          <Link href={`/admin/runs/${r.last_run_id}`} className="text-accent underline underline-offset-2">
                            {r.last_run_status ? <StatusChip status={r.last_run_status} /> : null}
                          </Link>
                        ) : <span className="text-muted">Never run</span>}
                        {r.last_run_started ? <div className="text-sm text-muted">{formatDateTime(r.last_run_started)}</div> : null}
                      </td>
                      <td className="px-4 py-3 text-right text-muted">
                        {r.last_run_id ? [c.new ?? 0, c.revised ?? 0, c.unchanged ?? 0, c.quarantined ?? 0].map((n) => formatCount(n)).join(" · ") : "—"}
                      </td>
                      <td className="px-4 py-3 text-muted">{r.next_run ? formatDateTime(r.next_run) : "—"}</td>
                      <td className="px-4 py-3">
                        <div className="flex justify-end gap-2">
                          <Button size="sm" variant="quiet" onClick={() => queue(r.health.id, true, reload)} disabled={r.pending_job}>Dry run</Button>
                          <Button size="sm" variant="secondary" onClick={() => queue(r.health.id, false, reload)} disabled={r.pending_job}>
                            {r.pending_job ? "Queued" : "Refresh now"}
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </ResourceView>
    </>
  );
}
