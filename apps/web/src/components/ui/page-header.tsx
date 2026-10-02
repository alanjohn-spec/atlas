// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { ReactNode } from "react";

/** The page title is the question the screen answers (BRIEF.md). */
export function PageHeader({ question, subtitle, controls }: { question: string; subtitle?: ReactNode; controls?: ReactNode }) {
  return (
    <header className="flex flex-col gap-3 pb-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight text-text">{question}</h1>
        {subtitle ? <p className="mt-0.5 text-base text-muted">{subtitle}</p> : null}
      </div>
      {controls ? <div className="flex flex-wrap items-center gap-2">{controls}</div> : null}
    </header>
  );
}
