// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Activity, CalendarClock, Eye } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { buttonStyles } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { Segmented } from "@/components/ui/segmented";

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

/** "What changed?" — the ranked signal feed (Part 2). Filters live in the URL so views are shareable. */
export function Overview() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const region = pick(REGIONS, params.get("region"), "both");
  const commodity = pick(COMMODITIES, params.get("commodity"), "all");
  const range = pick(RANGES, params.get("range"), "7d");

  function set(key: string, value: string) {
    const next = new URLSearchParams(params);
    next.set(key, value);
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  }

  const scope = [
    REGIONS.find((r) => r.value === region)?.label,
    commodity === "all" ? "crude, products and gas" : COMMODITIES.find((c) => c.value === commodity)?.label.toLowerCase(),
    `last ${range}`,
  ].join(" · ");

  return (
    <>
      <PageHeader
        question="What changed?"
        subtitle={scope}
        controls={
          <>
            <Segmented label="Region" options={REGIONS} value={region} onChange={(v) => set("region", v)} />
            <Segmented label="Commodity" options={COMMODITIES} value={commodity} onChange={(v) => set("commodity", v)} />
            <Segmented label="Time range" options={RANGES} value={range} onChange={(v) => set("range", v)} />
          </>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <section aria-label="Signals">
          <EmptyState
            icon={<Activity size={18} />}
            title="No signals yet"
            action={
              <Link href="/data-health" className={buttonStyles({ variant: "secondary" })}>
                See what data is loaded
              </Link>
            }
          >
            Signals appear here once data sources are connected and refreshed. Each one will show what moved, by how
            much, against what baseline, and where the number came from.
          </EmptyState>
        </section>
        <aside className="space-y-4" aria-label="Context">
          <Panel title="Events">
            <SideEmpty icon={<CalendarClock size={16} />}>No events recorded for this period.</SideEmpty>
          </Panel>
          <Panel title="Watchlist highlights">
            <SideEmpty icon={<Eye size={16} />}>
              You are not watching anything yet. Watchlists arrive in a later release of the beta.
            </SideEmpty>
          </Panel>
        </aside>
      </div>
    </>
  );
}

function SideEmpty({ icon, children }: { icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <p className="flex items-start gap-2 text-base text-muted">
      <span className="mt-0.5 text-faint" aria-hidden>
        {icon}
      </span>
      <span>{children}</span>
    </p>
  );
}
