// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useEffect, useState } from "react";
import { api, type Schemas } from "@/lib/api";
import { Input, Label, Select } from "@/components/ui/field";
import type { RouteDrawing } from "./atlas-map";

type Place = { id: string; name: string };
type Vessel = Schemas["SeaRouteOut"]["vessel"];

const VESSELS: { value: Vessel; label: string }[] = [
  { value: "vlcc", label: "VLCC (supertanker)" },
  { value: "suezmax", label: "Suezmax" },
  { value: "aframax", label: "Aframax" },
  { value: "product_tanker", label: "Product tanker" },
  { value: "lng_carrier", label: "LNG carrier" },
];

// Example voyages from the causation-map proposal; looked up by port name when picked.
const EXAMPLES: { label: string; from: string; to: string }[] = [
  { label: "Gulf → Kochi", from: "Ras Tanura", to: "Cochin (Kochi)" },
  { label: "Gulf → Ningbo", from: "Ras Tanura", to: "Ningbo" },
  { label: "Gulf → Rotterdam", from: "Ras Tanura", to: "Rotterdam" },
  { label: "US Gulf → Ningbo", from: "Corpus Christi", to: "Ningbo" },
];

async function findPort(name: string): Promise<Place | null> {
  const { data } = await api.GET("/api/v1/search", { params: { query: { q: name, type: ["port"], limit: 5 } } });
  const hit = data?.data.find((h) => h.name === name) ?? data?.data[0];
  return hit ? { id: hit.id, name: hit.name } : null;
}

function PortSearch({ id, label, value, onPick }: { id: string; label: string; value: Place | null; onPick: (p: Place) => void }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Place[]>([]);
  useEffect(() => {
    let live = true;
    if (q.trim().length < 2) {
      Promise.resolve().then(() => live && setHits([]));
      return () => {
        live = false;
      };
    }
    const t = setTimeout(() => {
      api.GET("/api/v1/search", { params: { query: { q, type: ["port"], limit: 8 } } }).then(({ data }) => {
        if (live) setHits((data?.data ?? []).map((h) => ({ id: h.id, name: `${h.name}${h.context ? `, ${h.context}` : ""}` })));
      });
    }, 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [q]);
  return (
    <div className="relative">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        value={q || value?.name || ""}
        placeholder="Search ports"
        onChange={(e) => setQ(e.target.value)}
        onFocus={(e) => e.target.select()}
        autoComplete="off"
      />
      {hits.length ? (
        <ul className="absolute z-20 mt-1 max-h-56 w-full overflow-y-auto rounded-control border border-border bg-surface shadow-[var(--shadow-1)]">
          {hits.map((h) => (
            <li key={h.id}>
              <button
                type="button"
                className="block w-full px-3 py-1.5 text-left text-sm text-text hover:bg-surface-2"
                onClick={() => {
                  onPick(h);
                  setQ("");
                  setHits([]);
                }}
              >
                {h.name}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

const nm = (v: number) => `${Math.round(v).toLocaleString()} nm`;
const days = (v: number) => `${v.toFixed(1)} days`;

/** Sea route between two ports, with chokepoints closed: the detour and its cost, or that no
 * sea route avoids the closure. Draws on the map through `onDraw`. */
export function RoutePanel({ onDraw }: { onDraw: (r: RouteDrawing) => void }) {
  const [from, setFrom] = useState<Place | null>(null);
  const [to, setTo] = useState<Place | null>(null);
  const [vessel, setVessel] = useState<Vessel>("vlcc");
  const [chokepoints, setChokepoints] = useState<Schemas["ClosableChokepoint"][]>([]);
  const [closed, setClosed] = useState<string[]>([]);
  const [result, setResult] = useState<Schemas["SeaRouteOut"] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.GET("/api/v1/routes/chokepoints").then(({ data }) => setChokepoints(data?.data ?? []));
  }, []);

  const query = JSON.stringify([from?.id, to?.id, vessel, closed]);
  useEffect(() => {
    let live = true;
    const [f, t, v, c] = JSON.parse(query) as [string | undefined, string | undefined, Vessel, string[]];
    if (!f || !t) {
      Promise.resolve().then(() => {
        if (!live) return;
        setResult(null);
        onDraw(null);
      });
      return () => {
        live = false;
      };
    }
    api
      .GET("/api/v1/routes/sea", { params: { query: { from: f, to: t, vessel: v, ...(c.length ? { closed: c } : {}) } } })
      .then(({ data, error: err }) => {
        if (!live) return;
        if (!data) {
          setError((err as { error?: { message?: string } } | undefined)?.error?.message ?? "No route.");
          setResult(null);
          onDraw(null);
          return;
        }
        const r = data.data;
        setError(null);
        setResult(r);
        const shut = chokepoints.filter((k) => c.includes(k.id)).map((k): [number, number] => [k.lon, k.lat]);
        onDraw({
          normal: r.normal ? (r.normal.path as [number, number][]) : null,
          detour: r.affected && r.rerouted ? (r.rerouted.path as [number, number][]) : null,
          closed: shut,
        });
      });
    return () => {
      live = false;
    };
  }, [query, chokepoints, onDraw]);

  const via = (leg: Schemas["Leg"]) => (leg.passages.length ? leg.passages.map((p) => p.name).join(" → ") : "open sea");

  return (
    <section aria-labelledby="route-title" className="pointer-events-auto max-h-[calc(100dvh-12rem)] w-72 overflow-y-auto rounded-panel border border-border bg-surface p-3 shadow-[var(--shadow-1)]">
      <h2 id="route-title" className="text-sm font-semibold text-text">Sea route</h2>
      <p className="mt-0.5 text-xs text-faint">Pick two ports, close chokepoints and see the detour.</p>
      <div className="mt-2 flex flex-wrap gap-1">
        {EXAMPLES.map((e) => (
          <button
            key={e.label}
            type="button"
            className="rounded-control border border-border-control px-2 py-0.5 text-xs text-muted hover:bg-surface-2 hover:text-text"
            onClick={async () => {
              const [a, b] = await Promise.all([findPort(e.from), findPort(e.to)]);
              if (a && b) {
                setFrom(a);
                setTo(b);
              }
            }}
          >
            {e.label}
          </button>
        ))}
      </div>
      <div className="mt-2 space-y-2">
        <PortSearch id="route-from" label="From" value={from} onPick={setFrom} />
        <PortSearch id="route-to" label="To" value={to} onPick={setTo} />
        <div>
          <Label htmlFor="route-vessel">Ship</Label>
          <Select id="route-vessel" value={vessel} onChange={(e) => setVessel(e.target.value as Vessel)}>
            {VESSELS.map((v) => (
              <option key={v.value} value={v.value}>
                {v.label}
              </option>
            ))}
          </Select>
        </div>
      </div>
      <fieldset className="mt-3 border-t border-border pt-2">
        <legend className="text-xs font-semibold uppercase tracking-wider text-faint">Close</legend>
        <ul className="mt-1 grid grid-cols-1 gap-0.5">
          {chokepoints.map((c) => (
            <li key={c.id}>
              <label className="flex items-center gap-2 text-sm text-text">
                <input
                  type="checkbox"
                  checked={closed.includes(c.id)}
                  onChange={(e) => setClosed((s) => (e.target.checked ? [...s, c.id] : s.filter((x) => x !== c.id)))}
                />
                {c.name}
              </label>
            </li>
          ))}
        </ul>
      </fieldset>
      {error ? <p className="mt-3 text-sm text-muted">{error}</p> : null}
      {result ? (
        <div className="mt-3 space-y-2 border-t border-border pt-2 text-sm" aria-live="polite">
          {result.normal ? (
            <p className="text-text">
              <span className="font-medium">Normal:</span> {nm(result.normal.distance_nm)} · {days(result.normal.days)}
              <span className="block text-xs text-muted">via {via(result.normal)}</span>
            </p>
          ) : (
            <p className="text-muted">No sea route between these ports.</p>
          )}
          {result.closed.length && result.normal ? (
            !result.affected ? (
              <p className="text-text">
                <span className="font-medium">Not affected:</span> the route does not pass {result.closed.map((c) => c.name).join(" or ")}.
              </p>
            ) : result.rerouted ? (
              <p className="text-text">
                <span className="font-medium">Detour:</span> {nm(result.rerouted.distance_nm)} · {days(result.rerouted.days)}
                <span className="block text-xs text-muted">
                  +{nm(result.added_nm ?? 0)}, +{days(result.added_days ?? 0)} at sea, via {via(result.rerouted)}
                </span>
              </p>
            ) : (
              <p className="text-text">
                <span className="font-medium">No sea route avoids it.</span>
                <span className="block text-xs text-muted">Cargo from here needs a pipeline bypass or another supplier.</span>
              </p>
            )
          ) : null}
          <p className="text-xs text-faint">
            {result.vessel_name} at {result.knots} knots. {result.note}
          </p>
        </div>
      ) : null}
    </section>
  );
}
