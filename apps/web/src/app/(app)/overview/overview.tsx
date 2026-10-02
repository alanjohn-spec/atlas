// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Activity, CalendarClock, Eye } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ResourceView } from "@/components/resource-view";
import { SignalCard } from "@/components/signal-card";
import { DemoBadge } from "@/components/ui/badge";
import { buttonStyles } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { Segmented } from "@/components/ui/segmented";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

const REGIONS = [
  { value: "both", label: "US + India" },
  { value: "us", label: "US" },
  { value: "in", label: "India" },
] as const;
const COMMODITIES = [
  { value: "all", label: "All" },
  { value: "crude", label: "Crude" },
  { value: "products", label: "Products" },
  { value: "gas", label: "Gas" },
] as const;
const RANGES = [
  { value: "7d", label: "7d" },
  { value: "30d", label: "30d" },
  { value: "90d", label: "90d" },
  { value: "1y", label: "1y" },
] as const;

type Option<T extends readonly { value: string }[]> = T[number]["value"];

function pick<T extends readonly { value: string }[]>(options: T, raw: string | null, fallback: Option<T>): Option<T> {
  return (options.find((o) => o.value === raw)?.value ?? fallback) as Option<T>;
}

/** "What changed?" — ranked signals, related moves told as one story (Part 2). */
export function Overview() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const region = pick(REGIONS, params.get("region"), "both");
  const commodity = pick(COMMODITIES, params.get("commodity"), "all");
  const range = pick(RANGES, params.get("range"), "30d");
  const query = { region, commodity, range };
  const key = JSON.stringify(query);
  return <Feed key={key} query={query} onChange={(k, v) => {
    const next = new URLSearchParams(params);
    next.set(k, v);
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  }} />;
}

function Feed({ query, onChange }: {
  query: { region: Option<typeof REGIONS>; commodity: Option<typeof COMMODITIES>; range: Option<typeof RANGES> };
  onChange: (key: string, value: string) => void;
}) {
  const feed = useResource(() => api.GET("/api/v1/signals", { params: { query: { ...query, limit: 10 } } }));
  const events = useResource(() => api.GET("/api/v1/events", { params: { query: { region: query.region, range: query.range } } }));
  const scope = [
    REGIONS.find((r) => r.value === query.region)?.label,
    query.commodity === "all" ? "oil, gas, products and context" : COMMODITIES.find((c) => c.value === query.commodity)?.label.toLowerCase(),
    `last ${query.range}`,
  ].join(" · ");

  return (
    <>
      <PageHeader
        question="What changed?"
        subtitle={scope}
        controls={
          <>
            <Segmented label="Region" options={REGIONS} value={query.region} onChange={(v) => onChange("region", v)} />
            <Segmented label="Commodity" options={COMMODITIES} value={query.commodity} onChange={(v) => onChange("commodity", v)} />
            <Segmented label="Time range" options={RANGES} value={query.range} onChange={(v) => onChange("range", v)} />
          </>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <section aria-label="Signals" className="space-y-4">
          <ResourceView resource={feed} rows={4}>
            {(envelope) =>
              envelope.data.length === 0 ? (
                <EmptyState
                  icon={<Activity size={18} />}
                  title="Nothing unusual in this view"
                  action={<Link href="/data-health" className={buttonStyles({ variant: "secondary" })}>See what data is loaded</Link>}
                >
                  No Notable or High signals for these filters. Try a longer time range, or check Data health for what is loaded and how fresh it is.
                </EmptyState>
              ) : (
                envelope.data.map((cluster) =>
                  cluster.signals.length > 1 ? (
                    <div key={cluster.id ?? cluster.headline} className="rounded-panel border border-border bg-surface-2/60 p-3">
                      <div className="mb-2 px-1">
                        <h2 className="text-md font-semibold text-text">{cluster.headline}</h2>
                        {cluster.rationale ? <p className="text-sm text-muted">Grouped because: {cluster.rationale}</p> : null}
                      </div>
                      <div className="space-y-2">{cluster.signals.map((s) => <SignalCard key={s.id} s={s} compact />)}</div>
                    </div>
                  ) : (
                    <SignalCard key={cluster.signals[0].id} s={cluster.signals[0]} />
                  ),
                )
              )
            }
          </ResourceView>
        </section>
        <aside className="space-y-4" aria-label="Context">
          <Panel title="Events">
            <ResourceView resource={events} rows={2}>
              {(envelope) =>
                envelope.data.length === 0 ? (
                  <SideEmpty icon={<CalendarClock size={16} />}>No events recorded for this period.</SideEmpty>
                ) : (
                  <ul className="space-y-3">
                    {envelope.data.map((e) => (
                      <li key={e.id} className="text-base">
                        <div className="flex flex-wrap items-center gap-2 font-medium text-text">{e.title} {e.is_demo ? <DemoBadge /> : null}</div>
                        <div className="text-sm text-muted">{formatDate(e.starts_on)}{e.ends_on ? ` – ${formatDate(e.ends_on)}` : ""}{e.entity_names.length ? ` · ${e.entity_names.slice(0, 3).join(", ")}` : ""}</div>
                      </li>
                    ))}
                  </ul>
                )
              }
            </ResourceView>
          </Panel>
          <Panel title="Watchlist highlights">
            <SideEmpty icon={<Eye size={16} />}>You are not watching anything yet. Watchlists arrive in a later release of the beta.</SideEmpty>
          </Panel>
        </aside>
      </div>
    </>
  );
}

function SideEmpty({ icon, children }: { icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <p className="flex items-start gap-2 text-base text-muted">
      <span className="mt-0.5 text-faint" aria-hidden>{icon}</span>
      <span>{children}</span>
    </p>
  );
}
