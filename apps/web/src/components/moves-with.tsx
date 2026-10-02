// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ChevronDown } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Badge, DemoBadge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { api, type Schemas } from "@/lib/api";
import { useResource } from "@/lib/use-resource";
import { ResourceView } from "./resource-view";

/** "Moves with" (Part 6): historically related series, in the wording-policy sentences the API
 * returns. Nothing here is causal; the caveat sits under every entry. */
export function MovesWith({ seriesId }: { seriesId: string }) {
  const related = useResource(() =>
    api.GET("/api/v1/series/{series_id}/related", { params: { path: { series_id: seriesId }, query: { limit: 6 } } }),
  );
  return (
    <ResourceView resource={related} rows={3}>
      {(e) =>
        e.data.length ? (
          <ul className="divide-y divide-border">
            {e.data.map((r) => (
              <Entry key={r.relationship_id} r={r} />
            ))}
          </ul>
        ) : (
          <EmptyState title="No historical relationship passed the tests" className="border-0 py-6">
            ATLAS compares this series&apos; changes with every other series, allowing for lags, and keeps only links that survive
            false-discovery control and a rank check. None did for this series.
          </EmptyState>
        )
      }
    </ResourceView>
  );
}

function Entry({ r }: { r: Schemas["RelatedSeries"] }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-2">
        <Link href={`/series/${r.series.id}`} className="font-medium text-text underline-offset-2 hover:underline">
          {r.series.name}
        </Link>
        <Badge tone={r.strength === "strong" ? "accent" : "neutral"}>
          {r.strength} · {r.direction === "same" ? "same direction" : "opposite direction"}
        </Badge>
        {r.series.is_demo ? <DemoBadge /> : null}
      </div>
      <p className="mt-1 text-sm text-muted">{r.sentence} {r.timing}</p>
      {r.latest_signal ? (
        <p className="mt-1 text-sm">
          <span className="text-faint">Also flagged: </span>
          <Link href={`/signals/${r.latest_signal.id}`} className="text-accent underline underline-offset-2">
            {r.latest_signal.headline}
          </Link>
        </p>
      ) : null}
      <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-accent">
        <ChevronDown size={12} className={open ? "rotate-180" : ""} aria-hidden /> {open ? "Hide" : "Show"} the evidence
      </button>
      {open ? (
        <div className="mt-2 space-y-1 rounded-control bg-surface-2 p-2.5 text-xs text-muted">
          <p className="text-text">{r.detail}</p>
          <p>{r.caveat}</p>
        </div>
      ) : null}
    </li>
  );
}
