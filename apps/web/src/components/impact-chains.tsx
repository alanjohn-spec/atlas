// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ArrowRight, ChevronDown, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import type { Schemas } from "@/lib/api";
import { formatDate } from "@/lib/format";

type Chain = Schemas["Chain"];
type Edge = Schemas["EdgeOut"];

const CLASS_LABEL: Record<string, string> = { DOCUMENTED_CAUSAL: "Documented", CAUSAL_HYPOTHESIS: "Hypothesis" };

/** Ordered impact chains. Each step shows its wording-policy sentence, direction, timing,
 * class and evidence (with the date its quotes were last verified at the source). */
export function ImpactChains({ chains, names, empty, show = 5 }: { chains: Chain[]; names: Record<string, string>; empty: string; show?: number }) {
  const [all, setAll] = useState(false);
  if (!chains.length) return <p className="text-sm text-muted">{empty}</p>;
  const visible = all ? chains : chains.slice(0, show);
  return (
    <>
      <ol className="divide-y divide-border">
        {visible.map((c) => (
          <ChainItem key={c.edge_ids.join(">")} c={c} names={names} />
        ))}
      </ol>
      {chains.length > show ? (
        <button type="button" onClick={() => setAll((a) => !a)} className="mt-2 text-xs font-medium text-accent">
          {all ? "Show fewer" : `Show all ${chains.length} chains`}
        </button>
      ) : null}
    </>
  );
}

function ChainItem({ c, names }: { c: Chain; names: Record<string, string> }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="py-2.5 first:pt-0">
      <div className="flex flex-wrap items-center gap-1.5 text-sm font-medium text-text">
        {c.node_ids.map((id, i) => (
          <span key={id} className="inline-flex items-center gap-1.5">
            {i ? <ArrowRight size={13} className="text-faint" aria-label="then" /> : null}
            <Link href={`/impact?node=${id}`} className="underline-offset-2 hover:underline">{names[id] ?? id}</Link>
          </span>
        ))}
      </div>
      <div className="mt-0.5 flex flex-wrap items-center gap-x-3 text-xs text-faint">
        <span>
          Weakest link: {c.weakest_confidence} confidence · {c.lag_days_max === 0 ? "at the same time" : `about ${c.lag_days_min}–${c.lag_days_max} days end to end`}
          {c.steps.some((s) => s.relationship_class === "CAUSAL_HYPOTHESIS") ? " · includes a hypothesis" : ""}
        </span>
        <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="inline-flex items-center gap-1 font-medium text-accent">
          <ChevronDown size={12} className={open ? "rotate-180" : ""} aria-hidden /> {open ? "Hide" : "Show"} the reasoning
        </button>
      </div>
      {open ? (
        <ul className="mt-2 space-y-2">
          {c.steps.map((e) => (
            <Step key={e.id} e={e} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

function Step({ e }: { e: Edge }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="border-l-2 border-border pl-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-text">{e.sentence}</span>
        <Badge tone={e.relationship_class === "DOCUMENTED_CAUSAL" ? "accent" : "neutral"}>{CLASS_LABEL[e.relationship_class]}</Badge>
      </div>
      <p className="text-muted">
        {e.direction_text[0].toUpperCase() + e.direction_text.slice(1)}; {e.timing_text}. {e.methodology}
      </p>
      <button type="button" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="mt-0.5 inline-flex items-center gap-1 text-xs font-medium text-accent">
        <ChevronDown size={12} className={open ? "rotate-180" : ""} aria-hidden /> {open ? "Hide" : "Show"} the evidence ({e.evidence.length})
      </button>
      {open ? (
        <div className="mt-2 space-y-2">
          {e.evidence.map((v) => (
            <div key={v.id} className="rounded-control bg-surface-2 p-2.5 text-xs text-muted">
              <a href={v.url} target="_blank" rel="noreferrer" className="font-medium text-accent underline underline-offset-2">
                {v.title} <ExternalLink size={10} className="inline" aria-hidden />
              </a>
              <div>{v.publisher} · read {formatDate(v.accessed_on)}{v.last_checked_at ? ` · quote ${v.last_check_ok ? "verified" : "NOT found"} ${formatDate(v.last_checked_at)}` : ""}</div>
              <ul className="mt-1 space-y-1">
                {v.quotes.map((q) => (
                  <li key={q} className="italic text-text">“{q}”</li>
                ))}
              </ul>
            </div>
          ))}
          <p className="text-xs text-faint">{e.caveat} Scope: {e.scope}.</p>
        </div>
      ) : null}
    </li>
  );
}
