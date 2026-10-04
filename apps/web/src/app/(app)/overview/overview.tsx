// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Activity, CalendarClock, Eye } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";
import { CsvButton } from "@/components/csv-button";
import { GetStarted } from "@/components/get-started";
import { ResourceView } from "@/components/resource-view";
import { SignalTable } from "@/components/signal-table";
import { DemoBadge } from "@/components/ui/badge";
import { Button, buttonStyles } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { Segmented } from "@/components/ui/segmented";
import { api, type Schemas } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

const REGIONS = [
  { value: "both", label: "All countries" },
  { value: "us", label: "US" },
  { value: "in", label: "India" },
] as const;
const COMMODITIES = [
  { value: "all", label: "All" },
  { value: "crude", label: "Crude" },
  { value: "products", label: "Products" },
  { value: "gas", label: "Gas" },
  { value: "metals", label: "Metals" },
  { value: "agriculture", label: "Agriculture" },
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

const DEFAULTS_KEY = "atlas-overview-defaults";

function readDefaults(): string | null {
  try {
    return localStorage.getItem(DEFAULTS_KEY);
  } catch {
    return null;
  }
}

function subscribeDefaults(onChange: () => void): () => void {
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

/** First run: what to show, in one step, then straight to a populated Overview. */
function FirstRun({ onDone }: { onDone: (region: string, commodity: string) => void }) {
  const [region, setRegion] = useState<string>("both");
  const [commodity, setCommodity] = useState<string>("all");
  return (
    <div className="mx-auto max-w-xl py-10">
      <h1 className="text-2xl font-semibold tracking-tight text-text">What would you like to follow?</h1>
      <p className="mt-2 text-md text-muted">ATLAS shows what changed, why, and what it may affect. You can change this any time with the filters.</p>
      <div className="mt-6 space-y-4">
        <div>
          <div className="mb-1.5 text-sm font-medium text-text">Region</div>
          <Segmented label="Region" options={[...REGIONS]} value={region} onChange={setRegion} />
        </div>
        <div>
          <div className="mb-1.5 text-sm font-medium text-text">Commodities</div>
          <Segmented label="Commodities" options={[...COMMODITIES]} value={commodity} onChange={setCommodity} />
        </div>
      </div>
      <Button className="mt-6" onClick={() => onDone(region, commodity)}>Show what changed</Button>
    </div>
  );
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
  const bare = !params.get("region") && !params.get("commodity");
  const saved = useSyncExternalStore(subscribeDefaults, readDefaults, () => undefined);
  const [picked, setPicked] = useState(false);
  useEffect(() => {
    // First run (PRODUCT.md): the viewer's own defaults, remembered per browser.
    if (saved && bare) router.replace(`${pathname}?${saved}`, { scroll: false });
  }, [saved, bare, pathname, router]);
  const chosen = saved === undefined ? null : Boolean(saved) || picked;
  if (chosen === false && bare) {
    return (
      <FirstRun
        onDone={(r, c) => {
          const next = new URLSearchParams({ region: r, commodity: c });
          try {
            localStorage.setItem(DEFAULTS_KEY, next.toString());
          } catch {
            /* storage unavailable: the choice applies to this visit */
          }
          setPicked(true);
          router.replace(`${pathname}?${next.toString()}`, { scroll: false });
        }}
      />
    );
  }
  return <Feed key={key} query={query} onChange={(k, v) => {
    const next = new URLSearchParams(params);
    next.set(k, v);
    try {
      const defaults = new URLSearchParams({ region: next.get("region") ?? "both", commodity: next.get("commodity") ?? "all" });
      localStorage.setItem(DEFAULTS_KEY, defaults.toString());
    } catch {
      /* not remembered */
    }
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
    query.commodity === "all" ? "energy, metals, agriculture and context" : COMMODITIES.find((c) => c.value === query.commodity)?.label.toLowerCase(),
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
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_300px]">
        <section aria-label="Signals" className="space-y-3">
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
                <>
                  <GetStarted firstSignal={envelope.data[0]?.signals[0]?.id ?? null} />
                  <Summary clusters={envelope.data} range={query.range} />
                  <SignalTable clusters={envelope.data} />
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <p className="text-xs text-faint">
                      <kbd>j</kbd> <kbd>k</kbd> to move, <kbd>Enter</kbd> to open, <kbd>?</kbd> for all shortcuts.
                      Changes are robust scores (σ) where history allows, otherwise percent.
                    </p>
                    <CsvButton
                      size="sm"
                      label="Export these signals"
                      fallbackName="atlas-signals.csv"
                      fetch={() => api.GET("/api/v1/signals/export", { params: { query }, parseAs: "blob" })}
                    />
                  </div>
                </>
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
          <WatchlistHighlights />
        </aside>
      </div>
    </>
  );
}

function Summary({ clusters, range }: { clusters: Schemas["Cluster"][]; range: string }) {
  const signals = clusters.flatMap((c) => c.signals);
  const high = signals.filter((s) => s.severity === "high").length;
  const stories = clusters.filter((c) => c.signals.length > 1).length;
  const stats: [string, string][] = [
    ["High", String(high)],
    ["Notable", String(signals.length - high)],
    ["Stories", String(stories)],
    ["Window", range],
  ];
  return (
    <dl className="grid grid-cols-4 overflow-hidden rounded-panel border border-border bg-surface">
      {stats.map(([k, v]) => (
        <div key={k} className="border-r border-border px-3 py-2 last:border-r-0">
          <dt className="text-xs font-medium uppercase tracking-wider text-faint">{k}</dt>
          <dd className="num text-lg text-text">{v}</dd>
        </div>
      ))}
    </dl>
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

/** The right column's watchlist panel: unread alerts first, else how to start watching. */
function WatchlistHighlights() {
  const alerts = useResource(() => api.GET("/api/v1/notifications", { params: { query: { unread: true, limit: 5 } } }));
  const lists = useResource(() => api.GET("/api/v1/watchlists"));
  return (
    <Panel title="Watchlist highlights" aside={<Link href="/watchlists" className="text-xs text-accent underline underline-offset-2">Open</Link>}>
      <ResourceView resource={alerts} rows={2}>
        {(items) =>
          items.length ? (
            <ul className="space-y-2">
              {items.map((n) => (
                <li key={n.id} className="text-sm">
                  <Link href={n.link ?? "/watchlists"} className="text-text underline-offset-2 hover:underline">{n.title}</Link>
                  <div className="text-xs text-faint">{n.rule_name}</div>
                </li>
              ))}
            </ul>
          ) : lists.state === "ready" && lists.data.some((l) => l.items.length) ? (
            <SideEmpty icon={<Eye size={16} />}>No new alerts on what you watch. Watched markets are marked with an eye in the table.</SideEmpty>
          ) : (
            <SideEmpty icon={<Eye size={16} />}>You are not watching anything yet. Use Watch on any signal, series or place.</SideEmpty>
          )
        }
      </ResourceView>
    </Panel>
  );
}
