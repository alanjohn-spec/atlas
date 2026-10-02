// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ResourceView } from "@/components/resource-view";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

export default function QuarantinePage() {
  const rows = useResource(() => api.GET("/api/v1/admin/quarantine"));
  return (
    <>
      <PageHeader question="What could not be loaded, and why?" subtitle="Rows a pipeline could not use are kept here with the reason, never silently dropped." />
      <ResourceView resource={rows} rows={3}>
        {(data) =>
          data.length === 0 ? (
            <EmptyState title="Nothing in quarantine">Every row from the latest runs was usable.</EmptyState>
          ) : (
            <div className="overflow-x-auto rounded-panel border border-border bg-surface">
              <table className="w-full text-base">
                <thead className="bg-surface-2 text-left text-sm text-faint">
                  <tr><th className="px-4 py-2.5 font-medium">When</th><th className="px-4 py-2.5 font-medium">Dataset</th><th className="px-4 py-2.5 font-medium">Reason</th><th className="px-4 py-2.5 font-medium">Record</th></tr>
                </thead>
                <tbody>
                  {data.map((q) => (
                    <tr key={q.id} className="border-t border-border align-top">
                      <td className="px-4 py-2.5 text-muted">{formatDateTime(q.created_at)}</td>
                      <td className="px-4 py-2.5"><code>{q.dataset_id}</code></td>
                      <td className="px-4 py-2.5 text-text">{q.reason}</td>
                      <td className="px-4 py-2.5"><code className="text-xs text-muted">{JSON.stringify(q.record).slice(0, 160)}</code></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </ResourceView>
    </>
  );
}
