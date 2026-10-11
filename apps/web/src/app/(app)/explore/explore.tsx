// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Layers, Route } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { AtlasMap, FRAMES, type Bounds, type MapFeature, type RouteDrawing, type Selection } from "@/components/explore/atlas-map";
import { RoutePanel } from "@/components/explore/route-panel";
import { COUNTRY_LAYERS, LAYER_LABEL, SPANS, describe, shade, type CountryLayer, type Span } from "@/components/explore/country-shading";
import { EntityPanel } from "@/components/explore/entity-panel";
import { useTheme } from "@/components/theme";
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
  // Oil and gas fields start hidden: about 7,000 points would cover the other layers.
  const [hidden, setHidden] = useState<Set<string>>(new Set(["oil_gas_field"]));
  const [showStates, setShowStates] = useState(true);
  const [panelOpen, setPanelOpen] = useState(true);
  // The sea-route tool (operator-only data: shown when the chokepoint layer is visible to you).
  const [routeOpen, setRouteOpen] = useState(false);
  const [routeDrawing, setRouteDrawing] = useState<RouteDrawing>(null);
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
  useTheme(); // re-render on a theme change so the shading takes that theme's steps
  // Country data layers (Layers panel): several can be on; one colours the map, every one
  // shows in the hover readout. Changes are over `span` years ending at `year` (latest if null).
  const [checked, setChecked] = useState<CountryLayer[]>(["population_change", "crude_production_change"]);
  const [colourBy, setColourBy] = useState<CountryLayer>("population_change");
  const [span, setSpan] = useState<Span>(5);
  const [year, setYear] = useState<number | null>(null);
  const [layerData, setLayerData] = useState<Partial<Record<CountryLayer, Schemas["CountryMeasure"]>>>({});
  const [layerSources, setLayerSources] = useState<Partial<Record<CountryLayer, string[]>>>({});
  const query = JSON.stringify([checked, span, year]);
  useEffect(() => {
    let live = true;
    const [layers, years, end] = JSON.parse(query) as [CountryLayer[], number, number | null];
    Promise.all(
      layers.map((measure) =>
        api
          .GET("/api/v1/map/countries", { params: { query: { measure, years, ...(end ? { year: end } : {}) } } })
          .then(({ data }) => [measure, data?.data, data?.meta.sources.map((x) => x.name) ?? []] as const),
      ),
    ).then((pairs) => {
      if (!live) return;
      const next: Partial<Record<CountryLayer, Schemas["CountryMeasure"]>> = {};
      const named: Partial<Record<CountryLayer, string[]>> = {};
      for (const [m, d, src] of pairs) {
        if (d) next[m] = d;
        named[m] = src;
      }
      setLayerData(next);
      setLayerSources(named);
    });
    return () => {
      live = false;
    };
  }, [query]);
  const active = checked.includes(colourBy) ? colourBy : checked[0];
  const shadeData = active ? layerData[active] : undefined;
  const dark = typeof window !== "undefined" && getComputedStyle(document.documentElement).colorScheme === "dark";
  const shading = useMemo(() => (shadeData ? shade(shadeData, dark) : null), [shadeData, dark]);
  const values = useMemo(() => {
    const out: Partial<Record<CountryLayer, Record<string, Schemas["CountryValue"]>>> = {};
    for (const [m, d] of Object.entries(layerData)) {
      if (d) out[m as CountryLayer] = Object.fromEntries(d.values.map((v) => [v.entity_id, v]));
    }
    return out;
  }, [layerData]);
  const spanLayers = new Set(COUNTRY_LAYERS.flatMap((g) => g.items.filter((i) => i.usesSpan).map((i) => i.value)));
  const usesSpan = checked.some((m) => spanLayers.has(m));
  const loaded = checked.map((m) => layerData[m]).filter((d): d is Schemas["CountryMeasure"] => Boolean(d));
  const yMin = Math.min(...loaded.map((d) => d.year_min ?? 9999));
  const yMax = Math.max(...loaded.map((d) => d.year_max ?? 0));
  const toggle = (m: CountryLayer, on: boolean) => {
    setChecked((c) => (on ? [...c.filter((x) => x !== m), m] : c.filter((x) => x !== m)));
    if (on) setColourBy(m);
  };

  return (
    <div className="relative h-[calc(100dvh-2.75rem-3.5rem)] overflow-hidden sm:h-[calc(100dvh-2.75rem)]">
      <AtlasMap
        visible={visible}
        selection={selection}
        frame={frame}
        onSelect={(f) => select(f?.id ?? null)}
        onHover={setHover}
        shade={shading?.colours ?? null}
        route={routeOpen ? routeDrawing : null}
      />

      <div className="pointer-events-none absolute left-4 top-4 flex max-w-[calc(100%-2rem)] flex-col items-start gap-2">
        <div className="pointer-events-auto rounded-panel border border-border bg-surface/95 px-3 py-2 shadow-[var(--shadow-1)] backdrop-blur">
          <h1 className="text-md font-semibold text-text">Where is it happening?</h1>
          <p className="text-sm text-muted">Countries, chokepoints, ports, LNG terminals, refineries, storage hubs, pipelines and oil and gas fields. Click anything for details.</p>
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
            onClick={() => {
              setPanelOpen((o) => !o);
              setRouteOpen(false);
            }}
            className="inline-flex h-8 items-center gap-1.5 rounded-control border border-border-control bg-surface px-2.5 text-sm text-text hover:bg-surface-2"
          >
            <Layers size={14} aria-hidden /> Layers
          </button>
          {layerList.some((l) => l.id === "chokepoint") ? (
            <button
              type="button"
              aria-expanded={routeOpen}
              aria-controls="route-title"
              onClick={() => {
                setRouteOpen((o) => !o);
                setPanelOpen(false);
              }}
              className="inline-flex h-8 items-center gap-1.5 rounded-control border border-border-control bg-surface px-2.5 text-sm text-text hover:bg-surface-2"
            >
              <Route size={14} aria-hidden /> Sea route
            </button>
          ) : null}
        </div>
        {routeOpen ? <RoutePanel onDraw={setRouteDrawing} /> : null}
        {panelOpen && !routeOpen ? (
          <fieldset id="layers-panel" className="pointer-events-auto max-h-[calc(100dvh-12rem)] w-64 overflow-y-auto rounded-panel border border-border bg-surface p-3 shadow-[var(--shadow-1)]">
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
                    {l.is_demo && l.demo_count === l.count ? <DemoBadge /> : null}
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
            {layerList.some((l) => l.id === "pipeline") ? (
              <p className="mt-3 flex items-center gap-2 text-sm text-muted">
                <span aria-hidden className="h-0.5 w-4" style={{ background: palette?.types.pipeline }} /> Oil, NGL
                <span aria-hidden className="ml-2 h-0.5 w-4" style={{ background: palette?.gasPipeline }} /> Gas
              </p>
            ) : null}
            {layerList.some((l) => l.is_demo) ? (
              <p className="mt-3 text-sm text-faint">
                DEMO places use approximate locations for trying the product. They are not for analysis.
                {layerList
                  .filter((l) => l.is_demo && l.demo_count < l.count)
                  .map((l) => ` ${l.name} include ${l.demo_count} DEMO.`)
                  .join("")}
              </p>
            ) : null}
            <div className="mt-3 border-t border-border pt-3">
              <p className="text-xs font-semibold uppercase tracking-wider text-faint">Country data</p>
              <p className="mt-0.5 text-xs text-faint">Tick any; the dot picks which one colours the map.</p>
              {COUNTRY_LAYERS.map((g) => (
                <div key={g.group} className="mt-2">
                  <p className="text-xs text-muted">{g.group}</p>
                  <ul className="mt-1 space-y-1">
                    {g.items.map((i) => {
                      const on = checked.includes(i.value);
                      return (
                        <li key={i.value} className="flex items-center gap-2 text-sm">
                          <input
                            type="checkbox"
                            id={`cl-${i.value}`}
                            checked={on}
                            onChange={(e) => toggle(i.value, e.target.checked)}
                          />
                          <label htmlFor={`cl-${i.value}`} className="flex-1 text-text">
                            {i.label}
                          </label>
                          <input
                            type="radio"
                            name="colour-by"
                            aria-label={`Colour the map by ${i.label}`}
                            title="Colour the map by this"
                            disabled={!on}
                            checked={on && active === i.value}
                            onChange={() => setColourBy(i.value)}
                          />
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
            </div>
          </fieldset>
        ) : null}
      </div>

      {checked.length ? (
        <div className="pointer-events-auto absolute bottom-10 left-1/2 z-10 flex max-w-[calc(100%-2rem)] -translate-x-1/2 flex-wrap items-center gap-x-3 gap-y-1.5 rounded-panel border border-border bg-surface/95 px-3 py-2 shadow-[var(--shadow-1)] backdrop-blur sm:bottom-4">
          {usesSpan ? (
            <Segmented
              label="Over"
              options={SPANS.map((y) => ({ value: String(y) as `${Span}`, label: `${y}Y` }))}
              value={String(span) as `${Span}`}
              onChange={(v) => setSpan(Number(v) as Span)}
            />
          ) : null}
          {loaded.length && yMax >= yMin ? (
            <label className="flex items-center gap-2 text-sm text-muted">
              {usesSpan ? "Ending" : "Year"}
              <input
                type="range"
                min={yMin}
                max={yMax}
                value={year ?? yMax}
                onChange={(e) => setYear(Number(e.target.value) === yMax ? null : Number(e.target.value))}
                className="w-40 accent-[var(--accent)]"
                aria-valuetext={year ? String(year) : "latest"}
              />
              <span className="num w-12 text-text">{year ?? "latest"}</span>
            </label>
          ) : null}
          {usesSpan && active && !spanLayers.has(active) ? (
            <span className="text-xs text-faint">The span doesn&apos;t apply to {LAYER_LABEL[active]}.</span>
          ) : null}
          {year !== null ? (
            <button type="button" onClick={() => setYear(null)} className="text-xs text-accent underline underline-offset-2">
              Latest
            </button>
          ) : null}
        </div>
      ) : null}

      {shading && shadeData ? (
        <figure
          aria-label={`Legend: ${shadeData.label}`}
          className={`pointer-events-auto absolute bottom-24 right-4 z-10 max-w-[16rem] rounded-panel ${selectedId ? "sm:right-[410px]" : ""} border border-border bg-surface/95 px-3 py-2 shadow-[var(--shadow-1)] backdrop-blur sm:bottom-10`}
        >
          <figcaption className="text-sm font-medium text-text">
            {shadeData.label}
            {shadeData.years ? <span className="font-normal text-muted"> to {year ?? "latest year"}</span> : year ? <span className="font-normal text-muted"> ({year})</span> : null}
          </figcaption>
          <ul className="mt-1.5 space-y-0.5">
            {shading.legend.map((l, i) => (
              <li key={i} className="flex items-center gap-2 text-xs text-muted">
                <span aria-hidden className="h-2.5 w-4 rounded-sm" style={{ background: l.colour }} />
                {l.label}
              </li>
            ))}
            <li className="flex items-center gap-2 text-xs text-muted">
              <span aria-hidden className="h-2.5 w-4 rounded-sm border border-border" style={{ background: palette?.land }} />
              no data
            </li>
          </ul>
          <p className="mt-1.5 text-xs text-faint">{shadeData.note}</p>
          <p className="mt-0.5 text-xs text-faint">
            {shadeData.values.length} countries · {(layerSources[shadeData.measure] ?? []).join(", ") || "—"}
          </p>
        </figure>
      ) : null}

      {hover && hover.id !== selectedId ? (
        <div
          role="tooltip"
          className="pointer-events-none absolute z-10 rounded-control border border-border bg-surface px-2 py-1 text-sm shadow-[var(--shadow-1)]"
          style={{ left: hover.x + 12, top: hover.y + 12 }}
        >
          <span className="font-medium text-text">{hover.name}</span>
          {hover.is_demo ? <span className="ml-1 text-faint">· demo</span> : null}
          {hover.type === "country" && loaded.length ? (
            <dl className="mt-1 space-y-0.5">
              {checked.map((m) =>
                layerData[m] ? (
                  <div key={m} className="flex gap-2 text-xs">
                    <dt className={m === active ? "font-medium text-text" : "text-muted"}>{LAYER_LABEL[m]}</dt>
                    <dd className="num text-text">{describe(layerData[m]!, values[m]?.[hover.id])}</dd>
                  </div>
                ) : null,
              )}
            </dl>
          ) : null}
        </div>
      ) : null}

      {selectedId ? <EntityPanel key={selectedId} id={selectedId} onClose={() => select(null)} onPick={select} /> : null}
    </div>
  );
}

