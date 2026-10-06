// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMemo } from "react";
import { EgoGraph } from "@/components/charts/ego-graph";
import { ImpactChains } from "@/components/impact-chains";
import { ResourceView } from "@/components/resource-view";
import { ReplayTable } from "@/components/replay-table";
import { ScenarioPanel } from "@/components/scenario-panel";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, type Schemas } from "@/lib/api";
import { useResource } from "@/lib/use-resource";

const GROUPS: [string, (n: Schemas["NodeOut"]) => boolean][] = [
  ["United States", (n) => n.country === "US"],
  ["India", (n) => n.country === "IN"],
  ["Chokepoints and routes", (n) => n.kind === "place" || n.kind === "asset"],
  ["Global prices", (n) => n.country === null && n.kind === "price"],
  ["Events, flows and costs", (n) => n.country === null && !["price", "place", "asset"].includes(n.kind)],
];

/** "Why, and what does it affect?" — the curated causal graph, one factor at a time. */
export function ImpactView() {
  const graph = useResource(() => api.GET("/api/v1/impact/graph"));
  return <ResourceView resource={graph} rows={8}>{(g) => <Body g={g} />}</ResourceView>;
}

function Body({ g }: { g: Schemas["ImpactGraph"] }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const names = useMemo(() => Object.fromEntries(g.nodes.map((n) => [n.id, n.name])), [g]);
  const flagged = g.nodes.filter((n) => n.latest_signal).sort((a, b) => (b.latest_signal!.period_start > a.latest_signal!.period_start ? 1 : -1));
  const requested = params.get("node");
  const center = requested && names[requested] ? requested : flagged[0]?.id ?? "crude_benchmarks";
  const node = g.nodes.find((n) => n.id === center)!;
  const select = (id: string) => router.replace(`${pathname}?node=${id}`, { scroll: false });
  return (
    <>
      <PageHeader
        question="Why, and what does it affect?"
        subtitle={`${g.edges.length} curated links between ${g.nodes.length} factors, each with cited evidence (rules ${g.rules_version ?? "—"}). Statistical co-movement never appears here.`}
      />
      <div className="mb-5 space-y-5">
        <ScenarioPanel />
        <ReplayTable />
      </div>
      <div className="grid gap-5 lg:grid-cols-[260px_minmax(0,1fr)]">
        <nav aria-label="Factors" className="space-y-4">
          {GROUPS.map(([label, test]) => (
            <div key={label}>
              <h2 className="mb-1 text-xs font-semibold uppercase tracking-wider text-faint">{label}</h2>
              <ul>
                {g.nodes.filter(test).map((n) => (
                  <li key={n.id}>
                    <button
                      type="button"
                      onClick={() => select(n.id)}
                      aria-current={n.id === center ? "true" : undefined}
                      className={`flex w-full items-center justify-between gap-2 rounded-control px-2 py-1 text-left text-sm ${n.id === center ? "bg-accent-soft text-text" : "text-muted hover:bg-surface-2"}`}
                    >
                      <span className="truncate">{n.name}</span>
                      {n.latest_signal ? <span className="h-2 w-2 shrink-0 rounded-full bg-warn" title="Flagged in the last 90 days" /> : null}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
        <div className="space-y-5">
          <Panel title={node.name} aside={node.series_ids.length ? <span className="text-xs text-faint">{node.series_ids.length} series in ATLAS</span> : <Badge>No data yet</Badge>}>
            {node.description ? <p className="mb-2 text-sm text-muted">{node.description}</p> : null}
            {node.latest_signal ? (
              <p className="mb-2 text-sm">
                <span className="text-faint">Flagged: </span>
                <Link href={`/signals/${node.latest_signal.id}`} className="text-accent underline underline-offset-2">{node.latest_signal.headline}</Link>
              </p>
            ) : null}
            <EgoGraph graph={g} center={center} onSelect={select} />
            <p className="text-xs text-faint">Left: what may drive it. Right: what it may affect. Solid arrows are documented, dashed ones hypotheses; a ring marks a factor flagged in the last 90 days.</p>
          </Panel>
          <NodeChains key={center} center={center} names={names} />
        </div>
      </div>
    </>
  );
}

function NodeChains({ center, names }: { center: string; names: Record<string, string> }) {
  const down = useResource(() => api.GET("/api/v1/impact/nodes/{node_id}/chains", { params: { path: { node_id: center }, query: { direction: "downstream" } } }));
  const up = useResource(() => api.GET("/api/v1/impact/nodes/{node_id}/chains", { params: { path: { node_id: center }, query: { direction: "upstream", depth: 2 } } }));
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Panel title="What it may affect">
        <ResourceView resource={down} rows={3}>
          {(chains) => <ImpactChains chains={chains} names={names} empty="No curated link starts here." />}
        </ResourceView>
      </Panel>
      <Panel title="What may be driving it">
        <ResourceView resource={up} rows={3}>
          {(chains) => <ImpactChains chains={chains} names={names} empty="No curated link ends here." />}
        </ResourceView>
      </Panel>
    </div>
  );
}
