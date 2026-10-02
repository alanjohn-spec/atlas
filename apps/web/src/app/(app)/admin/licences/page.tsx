// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ResourceView } from "@/components/resource-view";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { api } from "@/lib/api";
import { useResource } from "@/lib/use-resource";

/** Part 5: a dataset is shown to customers only with a complete licence record. */
export default function LicencesPage() {
  const rows = useResource(() => api.GET("/api/v1/admin/licences"));
  return (
    <>
      <PageHeader question="Which licences are complete?" subtitle="A record reviewed by “engineering draft” still needs the product owner to confirm it." />
      <ResourceView resource={rows} rows={3}>
        {(data) => (
          <div className="space-y-3">
            {data.map((l) => (
              <div key={l.id} className="rounded-panel border border-border bg-surface p-4 text-base">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-text">{l.name}</span>
                  {l.complete ? <Badge tone="ok">Complete</Badge> : <Badge tone="bad">Incomplete: blocks customers</Badge>}
                  {l.tier ? <Badge>Tier {l.tier}</Badge> : null}
                </div>
                <div className="mt-1 text-sm text-muted">
                  <code>{l.id}</code> · used by {l.datasets.length ? l.datasets.join(", ") : "no datasets"} · reviewed {l.reviewed_on ?? "never"} by {l.reviewer ?? "nobody"}
                </div>
                {l.missing.length ? <p className="mt-1 text-sm text-bad">Missing: {l.missing.join(", ")}</p> : null}
                {l.notes ? <p className="mt-1 text-sm text-faint">{l.notes}</p> : null}
              </div>
            ))}
          </div>
        )}
      </ResourceView>
    </>
  );
}
