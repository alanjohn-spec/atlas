// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export function Panel({ title, aside, children, className }: { title?: string; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-panel border border-border bg-surface", className)} aria-label={title}>
      {title ? (
        <div className="flex items-center justify-between border-b border-border px-4 py-3">
          <h2 className="text-sm font-semibold text-text">{title}</h2>
          {aside}
        </div>
      ) : null}
      <div className="p-4">{children}</div>
    </section>
  );
}
