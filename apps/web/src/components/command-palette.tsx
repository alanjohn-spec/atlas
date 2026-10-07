// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Command } from "cmdk";
import { MapPin, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Schemas } from "@/lib/api";

const PAGES = [
  { label: "Overview — what ATLAS does", href: "/overview" },
  { label: "Changes — what changed?", href: "/changes" },
  { label: "Map — where is it happening?", href: "/explore" },
  { label: "Why — what does it affect?", href: "/impact" },
  { label: "What if — run a scenario", href: "/scenario" },
  { label: "Data health", href: "/data-health" },
  { label: "Team", href: "/team" },
];

/** ⌘K / Ctrl+K: search places, facilities and commodities; jump to pages (Part 2). */
export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Schemas["EntityHit"][]>([]);
  const [status, setStatus] = useState<"idle" | "loading" | "error">("idle");

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        onOpenChange(!open);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onOpenChange]);

  useEffect(() => {
    const term = query.trim();
    let live = true;
    const timer = window.setTimeout(async () => {
      if (term.length < 2) {
        if (live) setHits([]);
        return;
      }
      setStatus("loading");
      const { data, error } = await api.GET("/api/v1/search", { params: { query: { q: term, limit: 8 } } });
      if (!live) return;
      setStatus(error ? "error" : "idle");
      setHits(data?.data ?? []);
    }, 150);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [query]);

  function go(href: string) {
    onOpenChange(false);
    setQuery("");
    router.push(href);
  }

  return (
    <Command.Dialog
      open={open}
      onOpenChange={onOpenChange}
      label="Search ATLAS"
      shouldFilter={false}
      overlayClassName="fixed inset-0 z-40 bg-black/30"
      contentClassName="fixed left-1/2 top-[12vh] z-50 w-[min(640px,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-panel border border-border bg-surface shadow-[var(--shadow-2)]"
    >
      <div className="flex items-center gap-2 border-b border-border px-3">
        <Search size={16} className="text-faint" aria-hidden />
        <Command.Input
          value={query}
          onValueChange={setQuery}
          placeholder="Search ports, refineries, states, commodities…"
          className="h-12 w-full bg-transparent text-md text-text outline-none placeholder:text-faint focus-visible:outline-none"
        />
      </div>
      <Command.List className="max-h-[50vh] overflow-y-auto p-1.5">
        {status === "error" ? <p className="px-3 py-6 text-center text-base text-bad">Search is unavailable. Please try again.</p> : null}
        <Command.Empty className="px-3 py-6 text-center text-base text-muted">
          {query.trim().length < 2 ? "Type at least two characters." : status === "loading" ? "Searching…" : "No matches."}
        </Command.Empty>
        {hits.length ? (
          <Command.Group heading="Places and facilities" className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-faint">
            {hits.map((h) => (
              <Command.Item
                key={h.id}
                value={h.id}
                onSelect={() => go(h.type === "commodity" ? `/entities/${h.id}` : `/explore?entity=${h.id}`)}
                className="flex cursor-default items-center gap-3 rounded-control px-2 py-2 text-base data-[selected=true]:bg-surface-2"
              >
                <MapPin size={15} className="shrink-0 text-faint" aria-hidden />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-text">{h.name}</span>
                  <span className="block truncate text-sm text-muted">
                    {h.type_name}
                    {h.context ? ` · ${h.context}` : ""}
                    {h.matched_alias ? ` · also “${h.matched_alias}”` : ""}
                  </span>
                </span>
                {h.is_demo ? <span className="rounded-full bg-demo-bg px-2 text-xs font-semibold text-demo-fg">DEMO</span> : null}
              </Command.Item>
            ))}
          </Command.Group>
        ) : null}
        {query.trim().length < 2 ? (
          <Command.Group heading="Go to" className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-xs [&_[cmdk-group-heading]]:text-faint">
            {PAGES.map((p) => (
              <Command.Item key={p.href} value={p.href} onSelect={() => go(p.href)} className="rounded-control px-2 py-2 text-base text-text data-[selected=true]:bg-surface-2">
                {p.label}
              </Command.Item>
            ))}
          </Command.Group>
        ) : null}
      </Command.List>
    </Command.Dialog>
  );
}
