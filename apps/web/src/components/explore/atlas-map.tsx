// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import type { GeoJSONSource, Map as MapLibreMap, StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { useEffect, useRef, useState } from "react";
import { readPalette, type MapPalette } from "./palette";

export type MapFeature = { id: string; name: string; type: string; is_demo: boolean };
export type Bounds = [number, number, number, number];
export type Selection = { id: string; location: [number, number] | null } | null;
/** A sea route drawn on the map: the normal path, the detour around closed chokepoints, and
 * the closed chokepoints themselves. Points are [lon, lat]. */
export type RouteDrawing = {
  normal: [number, number][] | null;
  detour: [number, number][] | null;
  closed: [number, number][];
} | null;

export const FACILITY_LAYERS = ["pipeline", "oil_gas_field", "storage_hub", "port", "lng_terminal", "refinery", "chokepoint"] as const;
export const FRAMES: Record<"world" | "both" | "us" | "in", Bounds> = {
  // Every inhabited continent (Antarctica and the far Arctic left out of the frame).
  world: [-168, -50, 178, 72],
  both: [-128, 2, 100, 52],
  us: [-125, 24, -66, 50],
  in: [67, 6, 98, 36],
};
const POINT_LAYERS = ["oil_gas_field", "storage_hub", "port", "lng_terminal", "refinery"] as const;
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

function vector(layer: string, minzoom = 0) {
  return {
    type: "vector" as const,
    tiles: [`${window.location.origin}/api/v1/map/tiles/${layer}/{z}/{x}/{y}.mvt`],
    minzoom,
    maxzoom: 12,
    // Entity id as the feature id, so a country can be shaded by feature-state.
    promoteId: "id",
  };
}

function style(p: MapPalette): StyleSpecification {
  return {
    version: 8,
    sources: {
      countries: vector("countries"),
      states: vector("states", 2),
      ...Object.fromEntries(FACILITY_LAYERS.map((l) => [l, vector(l)])),
      selection: { type: "geojson", data: EMPTY },
      route: { type: "geojson", data: EMPTY },
    },
    layers: [
      { id: "water", type: "background", paint: { "background-color": p.water } },
      { id: "land", type: "fill", source: "countries", "source-layer": "countries", paint: { "fill-color": p.land } },
      // Countries shaded by a measure: the colour is set per country through feature-state.
      {
        id: "country-shade", type: "fill", source: "countries", "source-layer": "countries",
        paint: { "fill-color": ["coalesce", ["feature-state", "c"], "rgba(0,0,0,0)"] as unknown as string },
      },
      // Invisible fill so a click anywhere inside a state can pick it.
      { id: "state-fill", type: "fill", source: "states", "source-layer": "states", paint: { "fill-opacity": 0 } },
      {
        id: "country-border", type: "line", source: "countries", "source-layer": "countries",
        paint: { "line-color": p.border, "line-width": ["interpolate", ["linear"], ["zoom"], 1, 0.4, 6, 1.2] },
      },
      {
        id: "state-border", type: "line", source: "states", "source-layer": "states", minzoom: 2.5,
        paint: { "line-color": p.stateBorder, "line-width": 0.8 },
      },
      {
        id: "selected-area", type: "line", source: "states", "source-layer": "states",
        filter: ["==", ["get", "id"], ""], paint: { "line-color": p.text, "line-width": 2 },
      },
      {
        id: "pipeline", type: "line", source: "pipeline", "source-layer": "pipeline",
        paint: {
          "line-color": ["match", ["get", "carries"], "natural gas", p.gasPipeline, p.types.pipeline] as unknown as string,
          "line-width": 2,
          "line-dasharray": [2, 1.5],
        },
      },
      ...POINT_LAYERS.map((l) => ({
        id: l,
        type: "circle" as const,
        source: l,
        "source-layer": l,
        paint: {
          "circle-color": p.types[l],
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, 3, 6, 6, 10, 9] as unknown as number,
          "circle-stroke-color": p.halo,
          "circle-stroke-width": 1.5,
        },
      })),
      // Chokepoints: larger, with a ring, so a passage reads differently from a plant.
      {
        id: "chokepoint", type: "circle", source: "chokepoint", "source-layer": "chokepoint",
        paint: {
          "circle-color": p.types.chokepoint,
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 1, 4.5, 6, 8, 10, 11] as unknown as number,
          "circle-stroke-color": p.text,
          "circle-stroke-width": 1.5,
        },
      },
      // Sea route: the normal path dashed and muted, the detour solid, closed chokepoints ringed.
      {
        id: "route-normal", type: "line", source: "route", filter: ["==", ["get", "kind"], "normal"],
        paint: { "line-color": p.text, "line-opacity": 0.55, "line-width": 2, "line-dasharray": [2, 2] },
      },
      {
        id: "route-detour", type: "line", source: "route", filter: ["==", ["get", "kind"], "detour"],
        paint: { "line-color": p.route, "line-width": 3 },
      },
      {
        id: "route-closed", type: "circle", source: "route", filter: ["==", ["get", "kind"], "closed"],
        paint: { "circle-radius": 11, "circle-opacity": 0, "circle-stroke-color": p.text, "circle-stroke-width": 3 },
      },
      {
        id: "selected-point", type: "circle", source: "selection",
        paint: { "circle-radius": 13, "circle-opacity": 0, "circle-stroke-color": p.text, "circle-stroke-width": 2 },
      },
    ],
  };
}

/** Longitudes made continuous, so a route across the date line does not streak across the map. */
function unwrap(path: [number, number][]): [number, number][] {
  const out: [number, number][] = [];
  for (const [x, y] of path) {
    const prev = out[out.length - 1];
    let lon = x;
    if (prev) while (lon - prev[0] > 180) lon -= 360;
    if (prev) while (prev[0] - lon > 180) lon += 360;
    out.push([lon, y]);
  }
  return out;
}

function routeFeatures(route: RouteDrawing): GeoJSON.FeatureCollection {
  if (!route) return EMPTY;
  const line = (kind: string, path: [number, number][]): GeoJSON.Feature => ({
    type: "Feature",
    properties: { kind },
    geometry: { type: "LineString", coordinates: unwrap(path) },
  });
  return {
    type: "FeatureCollection",
    features: [
      ...(route.normal ? [line("normal", route.normal)] : []),
      ...(route.detour ? [line("detour", route.detour)] : []),
      ...route.closed.map((c): GeoJSON.Feature => ({ type: "Feature", properties: { kind: "closed" }, geometry: { type: "Point", coordinates: c } })),
    ],
  };
}

export function AtlasMap({ visible, selection, frame, onSelect, onHover, shade = null, route = null }: {
  visible: Record<string, boolean>;
  selection: Selection;
  frame: Bounds | null;
  onSelect: (f: MapFeature | null) => void;
  onHover: (f: (MapFeature & { x: number; y: number }) | null) => void;
  /** Country entity id -> fill colour; null for no shading. Hovering a country reports it. */
  shade?: Record<string, string> | null;
  route?: RouteDrawing;
}) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibreMap | null>(null);
  const [ready, setReady] = useState(false); // map is created asynchronously; effects wait for it
  const handlers = useRef({ onSelect, onHover });
  const shading = useRef(false);
  const routeData = useRef<GeoJSON.FeatureCollection>(EMPTY);
  useEffect(() => {
    handlers.current = { onSelect, onHover };
    shading.current = shade !== null;
  });

  useEffect(() => {
    let cancelled = false;
    let observer: MutationObserver | null = null;
    let media: MediaQueryList | null = null;
    // A theme change rebuilds the style, which empties the route source: put the route back.
    const restyle = () => {
      const m = map.current;
      if (!m) return;
      m.setStyle(style(readPalette()), { diff: true });
      m.once("idle", () => (m.getSource("route") as GeoJSONSource | undefined)?.setData(routeData.current));
    };
    import("maplibre-gl").then(({ Map, setWorkerUrl }) => {
      if (cancelled || !container.current) return;
      setWorkerUrl("/maplibre/maplibre-gl-worker.mjs"); // see scripts/copy-maplibre-worker.mjs
      const m = new Map({
        container: container.current,
        style: style(readPalette()),
        bounds: FRAMES.world,
        renderWorldCopies: false,
        attributionControl: { compact: true, customAttribution: "Made with Natural Earth · Refineries © OpenStreetMap contributors (ODbL) · Pipelines, LNG terminals and oil and gas fields: Global Energy Monitor (CC BY 4.0)" },
        dragRotate: false,
        pitchWithRotate: false,
      });
      m.touchZoomRotate.disableRotation();
      map.current = m;
      // Development builds only: lets the performance check drive the map (docs/PERFORMANCE.md).
      if (process.env.NODE_ENV !== "production") (window as unknown as { __atlasMap?: MapLibreMap }).__atlasMap = m;
      m.once("load", () => setReady(true));
      m.on("click", (e) => {
        const facility = m.queryRenderedFeatures(e.point, { layers: [...FACILITY_LAYERS] })[0];
        const area =
          m.queryRenderedFeatures(e.point, { layers: ["state-fill"] })[0] ??
          m.queryRenderedFeatures(e.point, { layers: ["land"] })[0];
        const picked = facility ?? area;
        handlers.current.onSelect(picked ? (picked.properties as MapFeature) : null);
      });
      m.on("mousemove", (e) => {
        const hit =
          m.queryRenderedFeatures(e.point, { layers: [...FACILITY_LAYERS] })[0] ??
          (shading.current ? m.queryRenderedFeatures(e.point, { layers: ["land"] })[0] : undefined);
        m.getCanvas().style.cursor = hit ? "pointer" : "";
        handlers.current.onHover(hit ? { ...(hit.properties as MapFeature), x: e.point.x, y: e.point.y } : null);
      });
      observer = new MutationObserver(restyle);
      observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
      media = window.matchMedia("(prefers-color-scheme: dark)");
      media.addEventListener("change", restyle);
    });
    return () => {
      cancelled = true;
      observer?.disconnect();
      media?.removeEventListener("change", restyle);
      map.current?.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const apply = () => {
      for (const [layer, on] of Object.entries(visible)) {
        if (m.getLayer(layer)) m.setLayoutProperty(layer, "visibility", on ? "visible" : "none");
      }
      m.setFilter("selected-area", ["==", ["get", "id"], selection?.id ?? ""]);
      const point: GeoJSON.FeatureCollection =
        selection?.location
          ? { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: selection.location } }] }
          : EMPTY;
      (m.getSource("selection") as GeoJSONSource | undefined)?.setData(point);
    };
    if (m.isStyleLoaded()) apply();
    else m.once("idle", apply);
  }, [visible, selection, ready]);

  useEffect(() => {
    const m = map.current;
    if (frame && m && ready) m.fitBounds(frame, { padding: 64, maxZoom: 8, duration: 600 });
  }, [frame, ready]);

  useEffect(() => {
    const m = map.current;
    routeData.current = routeFeatures(route);
    if (!m || !ready) return;
    const apply = () => (m.getSource("route") as GeoJSONSource | undefined)?.setData(routeData.current);
    if (m.isStyleLoaded()) apply();
    else m.once("idle", apply);
  }, [route, ready]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const target = { source: "countries", sourceLayer: "countries" };
    m.removeFeatureState(target);
    for (const [id, colour] of Object.entries(shade ?? {})) m.setFeatureState({ ...target, id }, { c: colour });
  }, [shade, ready]);

  // MapLibre's CSS makes its container position:relative, so the container fills a
  // positioned wrapper instead of being positioned itself.
  return (
    <div className="absolute inset-0">
      <div ref={container} className="h-full w-full" role="region" aria-label="World map of countries and facilities" />
    </div>
  );
}
