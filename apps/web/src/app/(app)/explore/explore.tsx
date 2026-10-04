// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Layers } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { AtlasMap, FRAMES, type Bounds, type MapFeature, type Selection } from "@/components/explore/atlas-map";
import { EntityPanel } from "@/components/explore/entity-panel";
import { readPalette } from "@/components/explore/palette";
import { DemoBadge } from "@/components/ui/badge";
import { Segmented } from "@/components/ui/segmented";
import { api, type Schemas } from "@/lib/api";
import { useResource } from "@/lib/use-resource";

const REGIONS = [
  { value: "world", label: "World" },
  { value: "both", label: "US + India" },
  { value: "us", label: "US" },
  { value: "in", label: "India" },
] as const;

/** "Where is it happening?" — the map (Part 2). Selection lives in the URL (?entity=) so a
 * view can be shared and the command palette can deep-link into it. */
export function Explore() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const selectedId = params.get("entity");
  const layers = useResource(() => api.GET("/api/v1/map/layers"));
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [showStates, setShowStates] = useState(true);
  const [panelOpen, setPanelOpen] = useState(false);
  const [region, setRegion] = useState<"world" | "both" | "us" | "in">("world");
  const [frame, setFrame] = useState<Bounds | null>(null);
  const [hover, setHover] = useState<(MapFeature & { x: number; y: number }) | null>(null);
  const [selection, setSelection] = useState<Selection>(null);

  const layerList = useMemo<Schemas["MapLayer"][]>(
    () => (layers.state === "ready" ? layers.data.data : []),
    [layers],
  );
  const visible = useMemo(() => {
    const v: Record<string, boolean> = { "state-border": showStates };
    for (const l of layerList) v[l.id] = !hidden.has(l.id);
    return v;
  }, [layerList, hidden, showStates]);

  function select(id: string | null) {
    const next = new URLSearchParams(params);
    if (id) next.set("entity", id);
    else next.delete("entity");
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  }

  useEffect(() => {
    let live = true;
    if (!selectedId) {
      Promise.resolve().then(() => live && setSelection(null));
      return () => {
        live = false;
      };
    }
    api.GET("/api/v1/entities/{entity_id}", { params: { path: { entity_id: selectedId } } }).then(({ data }) => {
      if (!live || !data) return;
      const d = data.data;
      setSelection({ id: d.id, location: d.geometry_kind === "point" ? (d.location as [number, number]) : null });
      if (d.bbox && d.geometry_kind !== "polygon") {
        const [x, y] = d.location ?? [d.bbox[0], d.bbox[1]];
        const pad = d.geometry_kind === "point" ? 1.5 : 0.5;
        setFrame(d.geometry_kind === "point" ? [x - pad, y - pad, x + pad, y + pad] : (d.bbox as Bounds));
      } else if (d.bbox && d.type === "state") {
        setFrame(d.bbox as Bounds);
      }
    });
    return () => {
      live = false;
    };
  }, [selectedId]);

  const palette = typeof window === "undefined" ? null : readPalette();

  return (
    <div className="relative h-[calc(100dvh-2.75rem-3.5rem)] overflow-hidden sm:h-[calc(100dvh-2.75rem)]">
      <AtlasMap visible={visible} selection={selection} frame={frame} onSelect={(f) => select(f?.id ?? null)} onHover={setHover} />

      <div className="pointer-events-none absolute left-4 top-4 flex max-w-[calc(100%-2rem)] flex-col items-start gap-2">
        <div className="pointer-events-auto rounded-panel border border-border bg-surface/95 px-3 py-2 shadow-[var(--shadow-1)] backdrop-blur">
          <h1 className="text-md font-semibold text-text">Where is it happening?</h1>
          <p className="text-sm text-muted">Ports, refineries, storage hubs and pipelines. Click anything for details.</p>
        </div>
        <div className="pointer-events-auto flex flex-wrap gap-2">
          <Segmented
            label="Region"
            options={REGIONS}
            value={region}
            onChange={(v) => {
              setRegion(v);
              setFrame([...FRAMES[v]] as Bounds);
            }}
          />
          <button
            type="button"
            aria-expanded={panelOpen}
            aria-controls="layers-panel"
            onClick={() => setPanelOpen((o) => !o)}
            className="inline-flex h-8 items-center gap-1.5 rounded-control border border-border-control bg-surface px-2.5 text-sm text-text hover:bg-surface-2"
          >
            <Layers size={14} aria-hidden /> Layers
          </button>
        </div>
        {panelOpen ? (
          <fieldset id="layers-panel" className="pointer-events-auto w-60 rounded-panel border border-border bg-surface p-3 shadow-[var(--shadow-1)]">
            <legend className="sr-only">Map layers</legend>
            <ul className="space-y-2">
              {layerList.map((l) => (
                <li key={l.id}>
                  <label className="flex items-center gap-2 text-base">
                    <input
                      type="checkbox"
                      checked={!hidden.has(l.id)}
                      onChange={(e) =>
                        setHidden((h) => {
                          const next = new Set(h);
                          if (e.target.checked) next.delete(l.id);
                          else next.add(l.id);
                          return next;
                        })
                      }
                    />
                    <span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: palette?.types[l.id] }} />
                    <span className="flex-1">{l.name}</span>
                    <span className="text-sm text-faint">{l.count}</span>
                    {l.is_demo ? <DemoBadge /> : null}
                  </label>
                </li>
              ))}
              <li>
                <label className="flex items-center gap-2 text-base">
                  <input type="checkbox" checked={showStates} onChange={(e) => setShowStates(e.target.checked)} />
                  <span className="flex-1">State boundaries</span>
                </label>
              </li>
            </ul>
            {layerList.some((l) => l.is_demo) ? (
              <p className="mt-3 text-sm text-faint">DEMO layers use approximate locations for trying the product. They are not for analysis.</p>
            ) : null}
          </fieldset>
        ) : null}
      </div>

      {hover && hover.id !== selectedId ? (
        <div
          role="tooltip"
          className="pointer-events-none absolute z-10 rounded-control border border-border bg-surface px-2 py-1 text-sm shadow-[var(--shadow-1)]"
          style={{ left: hover.x + 12, top: hover.y + 12 }}
        >
          <span className="font-medium text-text">{hover.name}</span>
          {hover.is_demo ? <span className="ml-1 text-faint">· demo</span> : null}
        </div>
      ) : null}

      {selectedId ? <EntityPanel key={selectedId} id={selectedId} onClose={() => select(null)} onPick={select} /> : null}
    </div>
  );
}
