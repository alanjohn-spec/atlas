// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import { Badge } from "./ui/badge";

const LABELS = {
  fresh: { label: "Fresh", tone: "ok" },
  late: { label: "Late", tone: "warn" },
  stale: { label: "Stale", tone: "warn" },
  failed: { label: "Failed", tone: "bad" },
  never_loaded: { label: "Not loaded yet", tone: "idle" },
  succeeded: { label: "Succeeded", tone: "ok" },
  no_change: { label: "No change", tone: "idle" },
  dry_run: { label: "Dry run", tone: "accent" },
  running: { label: "Running", tone: "accent" },
  skipped: { label: "Skipped", tone: "idle" },
} as const;

/** Status always as words, never colour alone (Part 2). */
export function StatusChip({ status }: { status: string }) {
  const known = LABELS[status as keyof typeof LABELS];
  return <Badge tone={known?.tone ?? "neutral"}>{known?.label ?? status}</Badge>;
}
