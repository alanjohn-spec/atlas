// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Check, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

const KEY = "atlas-get-started-dismissed";

/** First run (Slice 9): three steps through the five-minute path. Dismissible; each step ticks
 * itself off from what the organization has actually done. */
export function GetStarted({ firstSignal }: { firstSignal: string | null }) {
  const [hidden, setHidden] = useState(true);
  const [watched, setWatched] = useState(false);
  const [asked, setAsked] = useState(false);
  useEffect(() => {
    let dismissed = false;
    try {
      dismissed = localStorage.getItem(KEY) === "1";
    } catch {
      dismissed = false;
    }
    if (dismissed) return;
    Promise.all([api.GET("/api/v1/watchlists"), api.GET("/api/v1/investigations", { params: { query: { limit: 1 } } })]).then(([w, i]) => {
      const hasWatch = Boolean(w.data?.some((l) => l.items.length));
      const hasAsked = Boolean(i.data?.length);
      setWatched(hasWatch);
      setAsked(hasAsked);
      setHidden(hasWatch && hasAsked);
    });
  }, []);
  if (hidden) return null;
  const dismiss = () => {
    try {
      localStorage.setItem(KEY, "1");
    } catch {
      /* storage unavailable: hide for this visit only */
    }
    setHidden(true);
  };
  const steps: [string, string | null, boolean][] = [
    ["Open a signal to see why it was flagged and where its numbers come from", firstSignal ? `/signals/${firstSignal}` : null, false],
    ["Watch a market so ATLAS can alert you when it moves unusually", "/watchlists", watched],
    ["Ask a question in plain words", "/ask", asked],
  ];
  return (
    <section aria-label="Get started" className="relative rounded-panel border border-accent/40 bg-accent-soft/40 p-4">
      <button type="button" onClick={dismiss} aria-label="Dismiss" className="absolute right-3 top-3 text-faint hover:text-text">
        <X size={14} aria-hidden />
      </button>
      <h2 className="mb-2 text-sm font-semibold text-text">Get started</h2>
      <ol className="space-y-1.5 text-sm">
        {steps.map(([label, href, done], i) => (
          <li key={label} className="flex items-center gap-2">
            <span className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[10px] ${done ? "border-accent bg-accent text-surface" : "border-border-strong text-faint"}`}>
              {done ? <Check size={11} aria-label="done" /> : i + 1}
            </span>
            {href ? <Link href={href} className={done ? "text-muted line-through" : "text-text underline-offset-2 hover:underline"}>{label}</Link> : <span>{label}</span>}
          </li>
        ))}
      </ol>
    </section>
  );
}
