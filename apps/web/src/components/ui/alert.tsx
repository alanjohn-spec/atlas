// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/** Inline, plain-language status. role=alert only for errors. */
export function Alert({ tone = "info", children, action }: { tone?: "info" | "error" | "success"; children: ReactNode; action?: ReactNode }) {
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={cn(
        "flex items-start justify-between gap-3 rounded-control border px-3 py-2 text-base",
        tone === "error" && "border-bad/40 text-bad",
        tone === "success" && "border-ok/40 text-ok",
        tone === "info" && "border-border text-muted",
      )}
    >
      <div>{children}</div>
      {action}
    </div>
  );
}
