// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

type Tone = "neutral" | "demo" | "ok" | "warn" | "bad" | "idle" | "accent";

const tones: Record<Tone, string> = {
  neutral: "bg-surface-2 text-muted",
  demo: "bg-demo-bg text-demo-fg font-semibold tracking-wide",
  ok: "bg-surface-2 text-ok",
  warn: "bg-surface-2 text-warn",
  bad: "bg-surface-2 text-bad",
  idle: "bg-surface-2 text-idle",
  accent: "bg-accent-soft text-accent",
};

export function Badge({ tone = "neutral", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex items-center rounded-full px-2 py-0.5 text-xs leading-4", tones[tone], className)}>
      {children}
    </span>
  );
}

/** Shown beside any figure that comes from the labelled demo dataset (non-negotiable 1). */
export function DemoBadge() {
  return (
    <Badge tone="demo">
      <span aria-label="Demo data">DEMO</span>
    </Badge>
  );
}
