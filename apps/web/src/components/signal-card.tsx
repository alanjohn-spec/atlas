// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import { ArrowDownRight, ArrowRight, ArrowUpRight } from "lucide-react";
import Link from "next/link";
import type { Schemas } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { CADENCE } from "@/lib/values";
import { Sparkline } from "./charts/sparkline";
import { Badge, DemoBadge } from "./ui/badge";

const SEVERITY = { high: "High", notable: "Notable" } as const;

/** One ranked signal (Part 2): entity, metric, the change in plain words, a sparkline,
 * severity, cadence and last update, and DEMO where relevant. The whole card opens it. */
export function SignalCard({ s, compact = false }: { s: Schemas["SignalCard"]; compact?: boolean }) {
  const Arrow = s.direction === "up" ? ArrowUpRight : s.direction === "down" ? ArrowDownRight : ArrowRight;
  return (
    <Link
      href={`/signals/${s.id}`}
      className="group block rounded-panel border border-border bg-surface p-4 transition-colors hover:border-border-strong focus-visible:border-accent"
    >
      <div className="flex items-start gap-4">
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex flex-wrap items-center gap-2 text-sm text-muted">
            <Badge tone={s.severity === "high" ? "warn" : "neutral"}>{SEVERITY[s.severity as keyof typeof SEVERITY] ?? s.severity}</Badge>
            <span>{s.entity_name}</span>
            <span aria-hidden>·</span>
            <span>{s.metric_name}</span>
            {s.is_demo ? <DemoBadge /> : null}
          </div>
          <h3 className="flex items-start gap-1.5 text-md font-semibold leading-snug text-text group-hover:text-accent">
            <Arrow size={18} aria-label={s.direction === "up" ? "Up" : s.direction === "down" ? "Down" : "Flat"} className={s.direction === "down" ? "mt-0.5 shrink-0 text-down" : "mt-0.5 shrink-0 text-up"} />
            {s.headline}
          </h3>
          {!compact ? <p className="mt-1 text-base text-muted">{s.explanation}</p> : null}
          <p className="mt-2 text-sm text-faint">
            {CADENCE[s.frequency] ?? s.frequency} data · last updated {formatDate(s.last_updated)}
            {s.data_revised ? " · revised by the source" : ""}
          </p>
        </div>
        <Sparkline values={s.sparkline} direction={s.direction} label={`${s.series_name}, last ${s.sparkline.length} values`} />
      </div>
    </Link>
  );
}
