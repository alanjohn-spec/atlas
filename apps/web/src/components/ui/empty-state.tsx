// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/** Says why it is empty and what to do next, with at most one action. */
export function EmptyState({ icon, title, children, action, className }: {
  icon?: ReactNode; title: string; children: ReactNode; action?: ReactNode; className?: string;
}) {
  return (
    <div className={cn("rounded-panel border border-border bg-surface px-6 py-10 text-center", className)}>
      {icon ? <div className="mx-auto mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-surface-2 text-muted" aria-hidden>{icon}</div> : null}
      <h2 className="text-md font-semibold text-text">{title}</h2>
      <div className="mx-auto mt-2 max-w-md text-base text-muted">{children}</div>
      {action ? <div className="mt-5 flex justify-center">{action}</div> : null}
    </div>
  );
}
