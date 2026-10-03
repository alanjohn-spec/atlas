// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import Link from "next/link";
import type { ReactNode } from "react";
import { Wordmark } from "./wordmark";

/** Terms and Privacy are placeholders until counsel writes them (launch checklist). They say so
 * plainly and state only what ATLAS actually does today. */
export function LegalPlaceholder({ title, children }: { title: string; children: ReactNode }) {
  return (
    <main className="mx-auto max-w-2xl px-4 py-12">
      <Link href="/"><Wordmark className="text-lg text-text" /></Link>
      <h1 className="mt-8 text-2xl font-semibold tracking-tight text-text">{title}</h1>
      <p className="mt-3 rounded-control border border-warn/40 bg-surface-2 p-3 text-sm text-text">
        Placeholder for the private beta. This page has not been written or reviewed by a lawyer and is not a
        contract. The final version will replace it before general availability.
      </p>
      <div className="mt-6 space-y-4 text-md text-muted">{children}</div>
    </main>
  );
}
