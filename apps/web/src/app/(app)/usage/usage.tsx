// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ResourceView } from "@/components/resource-view";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { formatCount, formatDate } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

const LABELS: Record<Schemas["UsageKind"], string> = {
  ai_question: "AI questions",
  alert_delivery: "Alert emails",
  export: "Exports",
  api_call: "API calls",
  mcp_call: "MCP calls",
};

export function Usage() {
  const usage = useResource(() => api.GET("/api/v1/usage"));
  return (
    <>
      <PageHeader question="How much of the plan are we using?" />
      <ResourceView resource={usage} rows={4}>
        {(u) => {
          const e = u.plan.entitlements;
          return (
            <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
              <Panel title={`This month, since ${formatDate(u.period_start)}`}>
                <table className="w-full text-base">
                  <thead>
                    <tr className="text-left text-sm text-faint">
                      <th className="pb-2 font-medium">What</th>
                      <th className="pb-2 text-right font-medium">Used</th>
                      <th className="pb-2 text-right font-medium">Included</th>
                    </tr>
                  </thead>
                  <tbody>
                    {u.lines.map((l) => (
                      <tr key={l.kind} className="border-t border-border">
                        <td className="py-2.5">{LABELS[l.kind]}</td>
                        <td className="py-2.5 text-right">{formatCount(l.used)}</td>
                        <td className="py-2.5 text-right text-muted">{l.limit === null || l.limit === undefined ? "No limit" : formatCount(l.limit)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Panel>
              <Panel title={`${u.plan.plan_name} plan`}>
                <dl className="space-y-2 text-base">
                  <Row label="Seats" value={`${u.seats_used} of ${e.seats ?? "unlimited"}`} />
                  <Row label="History" value={e.history_years ? `${e.history_years} years` : "Full"} />
                  <Row label="Exports" value={e.exports ? "Included" : "Not included"} />
                  <Row label="API access" value={e.api_access ? "Included" : "Not included"} />
                  <Row label="MCP access" value={e.mcp_access ? "Included" : "Not included"} />
                </dl>
                <p className="mt-4 text-sm text-faint">Billing is not live during the beta. Plan changes are made by the ATLAS team.</p>
              </Panel>
            </div>
          );
        }}
      </ResourceView>
    </>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-muted">{label}</dt>
      <dd className="text-text">{value}</dd>
    </div>
  );
}
