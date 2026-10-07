// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

const JUMPS: Record<string, { href: string; label: string }> = {
  o: { href: "/overview", label: "Overview" },
  n: { href: "/changes", label: "Changes" },
  e: { href: "/explore", label: "Map" },
  i: { href: "/impact", label: "Why" },
  s: { href: "/scenario", label: "What if" },
  c: { href: "/compare", label: "Compare" },
  d: { href: "/data-health", label: "Data health" },
  w: { href: "/watchlists", label: "Watchlists" },
};

export const SHORTCUTS: [string, string][] = [
  ["⌘K / Ctrl K", "Search places, facilities and commodities"],
  ["j / k", "Next / previous row"],
  ["Enter", "Open the selected row"],
  ...Object.entries(JUMPS).map(([k, v]) => [`g ${k}`, `Go to ${v.label}`] as [string, string]),
  ["?", "Show this list"],
  ["Esc", "Close"],
];

export function isTyping(e: KeyboardEvent): boolean {
  const el = e.target as HTMLElement | null;
  return !!el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName));
}

/** Global keyboard layer (BRIEF v2: keyboard-first). Ignored while typing in a field. */
export function Shortcuts() {
  const router = useRouter();
  const [help, setHelp] = useState(false);
  useEffect(() => {
    let pendingG = 0;
    function onKey(e: KeyboardEvent) {
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e)) return;
      if (e.key === "?") {
        e.preventDefault();
        setHelp((h) => !h);
      } else if (e.key === "Escape") {
        setHelp(false);
      } else if (e.key === "g") {
        pendingG = Date.now();
      } else if (Date.now() - pendingG < 1200 && JUMPS[e.key]) {
        e.preventDefault();
        pendingG = 0;
        router.push(JUMPS[e.key].href);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router]);
  if (!help) return null;
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/40 pt-[14vh]" onClick={() => setHelp(false)}>
      <div role="dialog" aria-modal="true" aria-label="Keyboard shortcuts" className="w-[min(440px,calc(100vw-2rem))] rounded-panel border border-border bg-surface p-4 shadow-[var(--shadow-2)]" onClick={(e) => e.stopPropagation()}>
        <h2 className="mb-3 text-md font-semibold text-text">Keyboard shortcuts</h2>
        <dl className="grid grid-cols-[120px_1fr] gap-y-2 text-base">
          {SHORTCUTS.map(([k, v]) => (
            <div key={k} className="contents">
              <dt><kbd>{k}</kbd></dt>
              <dd className="text-muted">{v}</dd>
            </div>
          ))}
        </dl>
      </div>
    </div>,
    document.body,
  );
}
