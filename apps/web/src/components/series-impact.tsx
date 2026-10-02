// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import Link from "next/link";
import { useMemo } from "react";
import { api } from "@/lib/api";
import { useResource } from "@/lib/use-resource";
import { ImpactChains } from "./impact-chains";
import { ResourceView } from "./resource-view";

/** Signal detail, section 5 (Part 2): where this series sits in the curated causal graph. */
export function SeriesImpact({ seriesId }: { seriesId: string }) {
  const impact = useResource(() => api.GET("/api/v1/series/{series_id}/impact", { params: { path: { series_id: seriesId } } }));
  const graph = useResource(() => api.GET("/api/v1/impact/graph"));
  const names = useMemo(
    () => (graph.state === "ready" ? Object.fromEntries(graph.data.nodes.map((n) => [n.id, n.name])) : {}),
    [graph],
  );
  return (
    <ResourceView resource={impact} rows={3}>
      {(i) =>
        i.nodes.length ? (
          <div className="space-y-4">
            <p className="text-sm text-muted">
              This series is part of{" "}
              {i.nodes.map((n, k) => (
                <span key={n.id}>
                  {k ? ", " : ""}
                  <Link className="text-accent underline underline-offset-2" href={`/impact?node=${n.id}`}>{n.name}</Link>
                </span>
              ))}{" "}
              in the impact graph.
            </p>
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-faint">What this may affect</h3>
              <ImpactChains chains={i.downstream.slice(0, 3)} names={names} empty="No curated link starts here." />
            </div>
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-faint">What may be driving it</h3>
              <ImpactChains chains={i.upstream.slice(0, 3)} names={names} empty="No curated link ends here." />
            </div>
          </div>
        ) : (
          <p className="text-sm text-muted">This series is not yet part of the curated impact graph.</p>
        )
      }
    </ResourceView>
  );
}
