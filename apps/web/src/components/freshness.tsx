// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import Link from "next/link";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useResource } from "@/lib/use-resource";

const RANK: Record<string, number> = { fresh: 0, late: 1, stale: 2, never_loaded: 2, failed: 3 };
const WORD: Record<string, string> = { fresh: "fresh", late: "late", stale: "stale", never_loaded: "not loaded", failed: "failed" };

/** Trust in the chrome (BRIEF v2): how fresh the data is, always visible, one click to detail. */
export function Freshness() {
  const data = useResource(() => api.GET("/api/v1/datasets"));
  if (data.state !== "ready" || data.data.length === 0) return null;
  const sets = data.data;
  const worst = sets.reduce((w, d) => (RANK[d.status] > RANK[w] ? d.status : w), "fresh");
  const behind = sets.filter((d) => d.status !== "fresh").length;
  const label = behind === 0 ? `${sets.length} datasets fresh` : `${behind} of ${sets.length} ${WORD[worst]}`;
  return (
    <Link
      href="/data-health"
      title={sets.map((d) => `${d.name}: ${WORD[d.status]}`).join("\n")}
      className="hidden h-7 items-center gap-2 whitespace-nowrap rounded-control border border-border px-2 text-sm text-muted hover:border-border-strong hover:text-text xl:flex"
    >
      <span className="hidden gap-0.5 2xl:flex" aria-hidden>
        {sets.map((d) => (
          <span key={d.id} className={cn("h-2 w-1 rounded-sm", d.status === "fresh" ? "bg-ok" : d.status === "late" ? "bg-warn" : d.status === "failed" ? "bg-bad" : "bg-idle")} />
        ))}
      </span>
      <span className="num">{label}</span>
    </Link>
  );
}
