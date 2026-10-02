// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useState } from "react";
import { ResourceView } from "@/components/resource-view";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { api, messageOf, type Schemas } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

const STATUS: Record<string, { label: string; tone: "neutral" | "ok" | "idle" }> = {
  pending: { label: "Pending review", tone: "neutral" },
  accepted_for_curation: { label: "Accepted for curation", tone: "ok" },
  rejected: { label: "Rejected", tone: "idle" },
};

/** Part 6: the correlation engine may suggest causal links; a curator decides, and an accepted
 * candidate still needs an evidenced rule written in data/causal/rules.yaml. */
export default function CandidatesPage() {
  const rows = useResource(() => api.GET("/api/v1/admin/relationship-candidates"));
  return (
    <>
      <PageHeader
        question="Which statistical links deserve a curated rule?"
        subtitle="Strong, stable co-movements between factors that have no curated link. Accepting never publishes anything: it marks the pair for someone to write an evidenced rule."
      />
      <ResourceView resource={rows} rows={4}>
        {(data, reload) =>
          data.length ? (
            <div className="space-y-3">
              {data.map((c) => (
                <Candidate key={c.id} c={c} onDone={reload} />
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted">No candidates. They are suggested after each daily relationship scan.</p>
          )
        }
      </ResourceView>
    </>
  );
}

function Candidate({ c, onDone }: { c: Schemas["CandidateOut"]; onDone: () => void }) {
  const [note, setNote] = useState(c.note ?? "");
  const [problem, setProblem] = useState<string | null>(null);
  const decide = async (decision: "accepted_for_curation" | "rejected") => {
    const { error } = await api.POST("/api/v1/admin/relationship-candidates/{candidate_id}/decision", {
      params: { path: { candidate_id: c.id } },
      body: { decision, note: note || null },
    });
    if (error) setProblem(messageOf(error));
    else onDone();
  };
  const status = STATUS[c.status];
  return (
    <div className="rounded-panel border border-border bg-surface p-4 text-base">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-text">{c.from_name} → {c.to_name}</span>
        <Badge tone={status.tone}>{status.label}</Badge>
      </div>
      <p className="mt-1 text-sm text-muted">
        {c.statistical_sentence} r {c.r_pearson.toFixed(2)}, lag {c.lag} ({c.frequency}), {c.n} periods. Suggested {formatDate(c.suggested_at)}.
      </p>
      {c.status === "pending" ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input
            aria-label="Curator note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Why (for example: common cause, crude drives both)"
            className="h-8 min-w-[280px] flex-1 rounded-control border border-border-control bg-surface px-2 text-sm"
          />
          <Button size="sm" onClick={() => decide("accepted_for_curation")}>Accept for curation</Button>
          <Button size="sm" variant="secondary" onClick={() => decide("rejected")}>Reject</Button>
        </div>
      ) : c.note ? (
        <p className="mt-1 text-sm text-faint">Note: {c.note}</p>
      ) : null}
      {problem ? <div className="mt-2"><Alert tone="error">{problem}</Alert></div> : null}
    </div>
  );
}
