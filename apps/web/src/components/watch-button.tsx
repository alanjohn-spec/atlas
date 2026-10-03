// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import * as Menu from "@radix-ui/react-dropdown-menu";
import { Check, Eye, Plus } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { api, messageOf, type Schemas } from "@/lib/api";
import { useResource } from "@/lib/use-resource";

/** Watch a series or a place: add it to an existing watchlist, or start one, in two clicks. */
export function WatchButton({ seriesId, entityId, label }: { seriesId?: string; entityId?: string; label: string }) {
  const lists = useResource(() => api.GET("/api/v1/watchlists"));
  const [message, setMessage] = useState<string | null>(null);
  const contains = (w: Schemas["WatchlistOut"]) => w.items.some((i) => i.target_id === (seriesId ?? entityId));
  const add = async (watchlistId: string) => {
    const { error } = await api.POST("/api/v1/watchlists/{watchlist_id}/items", {
      params: { path: { watchlist_id: watchlistId } },
      body: seriesId ? { series_id: seriesId } : { entity_id: entityId },
    });
    setMessage(error ? messageOf(error) : `Added ${label}.`);
    if (lists.state === "ready") lists.reload();
  };
  const create = async () => {
    const { data, error } = await api.POST("/api/v1/watchlists", { body: { name: "My watchlist" } });
    if (error || !data) {
      setMessage(messageOf(error));
      return;
    }
    await add(data.id);
  };
  const watched = lists.state === "ready" && lists.data.some(contains);
  return (
    <div className="relative">
      <Menu.Root>
        <Menu.Trigger asChild>
          <Button variant="secondary" aria-label={watched ? `Watching ${label}` : `Watch ${label}`}>
            <Eye size={14} aria-hidden /> {watched ? "Watching" : "Watch"}
          </Button>
        </Menu.Trigger>
        <Menu.Portal>
          <Menu.Content align="end" sideOffset={6} className="z-50 w-64 rounded-panel border border-border bg-surface p-1.5 shadow-[var(--shadow-1)]">
            {lists.state === "ready"
              ? lists.data.map((w) => (
                  <Menu.Item key={w.id} disabled={contains(w)} onSelect={() => void add(w.id)}
                    className="flex cursor-pointer items-center justify-between rounded-control px-2 py-1.5 text-sm text-text outline-none data-[disabled]:cursor-default data-[disabled]:text-faint data-[highlighted]:bg-surface-2">
                    {w.name} {contains(w) ? <Check size={13} aria-label="already watched" /> : null}
                  </Menu.Item>
                ))
              : null}
            <Menu.Item onSelect={() => void create()}
              className="flex cursor-pointer items-center gap-1.5 rounded-control px-2 py-1.5 text-sm text-accent outline-none data-[highlighted]:bg-surface-2">
              <Plus size={13} aria-hidden /> New watchlist
            </Menu.Item>
          </Menu.Content>
        </Menu.Portal>
      </Menu.Root>
      {message ? <p role="status" className="absolute right-0 top-full mt-1 whitespace-nowrap text-xs text-muted">{message}</p> : null}
    </div>
  );
}
