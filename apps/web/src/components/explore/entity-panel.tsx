// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ExternalLink, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ImpactChains } from "@/components/impact-chains";
import { ResourceView } from "@/components/resource-view";
import { DemoBadge } from "@/components/ui/badge";
import { buttonStyles } from "@/components/ui/button";
import { api, type Schemas } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useResource } from "@/lib/use-resource";

type Detail = Schemas["EntityDetail"];
type Meta = Schemas["DataMeta"];
type Tab = "data" | "why" | "overview" | "connections" | "sources";

/** Side panel for one entity (Part 2). Tabs with nothing in them are hidden; Activity and
 * Impact appear once the entity has series (Slice 5) and causal links (Slice 7). */
export function EntityPanel({ id, onClose, onPick }: { id: string; onClose: () => void; onPick: (id: string) => void }) {
  const detail = useResource(() => api.GET("/api/v1/entities/{entity_id}", { params: { path: { entity_id: id } } }));
  return (
    <aside
      aria-label="Selected item"
      className="absolute inset-x-0 bottom-0 z-10 max-h-[60%] overflow-y-auto rounded-t-panel border border-border bg-surface shadow-[var(--shadow-2)] sm:inset-y-4 sm:left-auto sm:right-4 sm:max-h-none sm:w-[380px] sm:rounded-panel"
    >
      <ResourceView resource={detail} rows={5}>
        {(envelope) => <Body detail={envelope.data} meta={envelope.meta} onClose={onClose} onPick={onPick} />}
      </ResourceView>
    </aside>
  );
}

function Body({ detail, meta, onClose, onPick }: { detail: Detail; meta: Meta; onClose: () => void; onPick: (id: string) => void }) {
  const [tab, setTab] = useState<Tab>("data");
  const tabs: { id: Tab; label: string }[] = [
    { id: "data", label: "Data" },
    { id: "why", label: "Why" },
    { id: "overview", label: "Overview" },
    { id: "connections", label: "Connections" },
    { id: "sources", label: "Sources" },
  ];
  const place = detail.ancestors.filter((a) => a.type === "state" || a.type === "country").map((a) => a.name).join(", ");

  return (
    <div className="p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-sm text-muted">
            {detail.type_name}
            {detail.is_demo ? <DemoBadge /> : null}
          </div>
          <h2 className="mt-0.5 text-lg font-semibold leading-tight text-text">{detail.name}</h2>
          {place ? <p className="text-base text-muted">{place}</p> : null}
        </div>
        <button type="button" onClick={onClose} aria-label="Close panel" className="rounded-control p-1 text-muted hover:bg-surface-2 hover:text-text">
          <X size={18} aria-hidden />
        </button>
      </div>

      <div role="tablist" aria-label="Details" className="mt-4 flex gap-1 border-b border-border">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            type="button"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={cn("-mb-px border-b-2 px-2.5 py-2 text-sm", tab === t.id ? "border-accent font-medium text-text" : "border-transparent text-muted hover:text-text")}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" className="pt-4">
        {tab === "data" ? <PlaceData id={detail.id} /> : null}
        {tab === "why" ? <Why id={detail.id} /> : null}
        {tab === "overview" ? <Overview detail={detail} /> : null}
        {tab === "connections" ? <Connections detail={detail} onPick={onPick} /> : null}
        {tab === "sources" ? <Sources meta={meta} detail={detail} /> : null}
      </div>

      <Link href={`/entities/${detail.id}`} className={buttonStyles({ variant: "secondary", size: "sm", className: "mt-5 w-full" })}>
        Open full page <ExternalLink size={14} aria-hidden />
      </Link>
    </div>
  );
}

export function Overview({ detail }: { detail: Detail }) {
  const facts: [string, string][] = [];
  const md = detail.metadata as Record<string, unknown>;
  if (typeof md.operator === "string" && md.operator) facts.push(["Operator", md.operator]);
  if (typeof md.role === "string" && md.role) facts.push(["Role", md.role]);
  if (typeof md.carries === "string" && md.carries) facts.push(["Carries", md.carries]);
  if (typeof md.division_type === "string" && md.division_type) facts.push(["Division", md.division_type]);
  if (typeof md.status === "string" && md.status) facts.push(["Status", md.status]);
  if (typeof md.capacity_bpd === "number") facts.push(["Capacity", `${Math.round(md.capacity_bpd).toLocaleString()} barrels a day`]);
  if (typeof md.capacity_bpd === "number" && typeof md.capacity_source === "string") facts.push(["Capacity source", md.capacity_source]);
  if (Array.isArray(md.eia_refineries) && md.eia_refineries.length > 1) facts.push(["EIA reports it as", md.eia_refineries.join("; ")]);
  if (typeof md.capacity_bcm_y === "number") facts.push(["Capacity", `${md.capacity_bcm_y.toLocaleString()} billion cubic metres a year`]);
  if (typeof md.owner === "string" && md.owner && md.owner !== "--") facts.push(["Owner", md.owner]);
  if (typeof md.parent === "string" && md.parent && md.parent !== md.owner && md.parent !== "--") facts.push(["Parent", md.parent]);
  if (typeof md.start === "string" && md.start) facts.push(["From", md.start]);
  if (typeof md.end === "string" && md.end) facts.push(["To", md.end]);
  if (typeof md.countries === "string" && md.countries && md.countries !== detail.ancestors.find((a) => a.type === "country")?.name)
    facts.push(["Countries", md.countries]);
  if (typeof md.tanker_export_t === "number" && md.tanker_export_t > 0)
    facts.push(["Tanker exports (2025)", `${(md.tanker_export_t / 1e6).toFixed(1)} million tonnes`]);
  if (typeof md.tanker_import_t === "number" && md.tanker_import_t > 0)
    facts.push(["Tanker imports (2025)", `${(md.tanker_import_t / 1e6).toFixed(1)} million tonnes`]);
  if (typeof md.kind === "string" && detail.type === "chokepoint") facts.push(["Kind", md.kind]);
  if (Array.isArray(md.bypasses) && md.bypasses.length) facts.push(["Sea alternatives", md.bypasses.join(", ")]);
  if (detail.location) facts.push(["Location", `${detail.location[1].toFixed(2)}°, ${detail.location[0].toFixed(2)}°`]);
  if (detail.aliases.length) facts.push(["Also known as", detail.aliases.slice(0, 4).join(", ")]);
  for (const [scheme, value] of Object.entries(detail.external_ids)) facts.push([SCHEMES[scheme] ?? scheme, value]);
  const precision = md.location_precision;
  return (
    <div className="space-y-3">
      <dl className="grid grid-cols-[120px_1fr] gap-x-3 gap-y-2 text-base">
        {facts.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted">{k}</dt>
            <dd className="min-w-0 break-words text-text">{v}</dd>
          </div>
        ))}
      </dl>
      {detail.is_demo && (precision === "approximate" || precision === "schematic") ? (
        <p className="text-sm text-faint">
          {precision === "approximate" ? "Location is approximate" : "Route is schematic"} in the demo dataset. Do not use it for analysis.
        </p>
      ) : null}
      {!detail.is_demo && typeof md.location_source === "string" ? (
        <p className="text-sm text-faint">
          {precision === "approximate"
            ? "Location is approximate: the town the facility is in, because its own coordinates are not published. "
            : precision === "route"
              ? "Route as mapped by the source, simplified to about 1 km. "
              : "Location of the facility itself. "}
          <a className="text-accent underline underline-offset-2" href={md.location_source} target="_blank" rel="noreferrer">
            Source: {sourceName(md.location_source)}
          </a>
        </p>
      ) : null}
      {detail.children.length ? (
        <div>
          <h3 className="mb-1 text-sm font-medium text-faint">Contains</h3>
          <p className="text-base text-text">{detail.children.map((c) => `${c.count} ${c.type_plural.toLowerCase()}`).join(" · ")}</p>
        </div>
      ) : null}
    </div>
  );
}

const SCHEMES: Record<string, string> = {
  iso3166_1_alpha2: "ISO code",
  iso3166_1_alpha3: "ISO-3 code",
  iso3166_2: "ISO 3166-2",
  ne_adm0_a3: "Natural Earth",
  ne_adm1_code: "Natural Earth",
  hasc: "HASC",
  wikidata: "Wikidata",
  atlas_commodity: "Commodity key",
};

/** Owners of an asset, or what an owner owns (GEM ownership tracker), largest share first. */
function OwnershipList({ id, onPick }: { id: string; onPick: (id: string) => void }) {
  const data = useResource(() => api.GET("/api/v1/entities/{entity_id}/ownership", { params: { path: { entity_id: id } } }));
  if (data.state !== "ready") return null;
  const { owners, owns } = data.data.data;
  if (!owners.length && !owns.length) return null;
  const section = (title: string, rows: Schemas["OwnershipLink"][]) =>
    rows.length ? (
      <div>
        <h3 className="mb-1 text-sm font-medium text-faint">{title}</h3>
        <ul className="divide-y divide-border">
          {rows.slice(0, 15).map((o) => (
            <li key={o.id}>
              <button type="button" onClick={() => onPick(o.id)} title={o.path ?? undefined} className="flex w-full items-start justify-between gap-3 py-1.5 text-left hover:text-accent">
                <span className="min-w-0">
                  <span className="block truncate text-base text-text">{o.name}</span>
                  <span className="text-xs text-muted">{o.direct ? "direct" : "through other companies"}</span>
                </span>
                <span className="shrink-0 text-sm text-muted">{o.share === null ? "share unknown" : `${o.share.toFixed(o.share < 10 ? 1 : 0)}%`}</span>
              </button>
            </li>
          ))}
        </ul>
        {rows.length > 15 ? <p className="mt-1 text-xs text-faint">and {rows.length - 15} more</p> : null}
      </div>
    ) : null;
  return (
    <div className="mb-4 space-y-3">
      {section("Owned by", owners)}
      {section("Owns", owns)}
      <p className="text-xs text-faint">Effective share through the ownership chain. Global Energy Monitor, CC BY 4.0.</p>
    </div>
  );
}

function Connections({ detail, onPick }: { detail: Detail; onPick: (id: string) => void }) {
  // An owner has no location, so there is nothing to search around: ownership only.
  const placed = detail.geometry_kind === "polygon" || Boolean(detail.location);
  return (
    <>
      <OwnershipList id={detail.id} onPick={onPick} />
      {placed ? <Around detail={detail} onPick={onPick} /> : null}
    </>
  );
}

function Around({ detail, onPick }: { detail: Detail; onPick: (id: string) => void }) {
  const isArea = detail.geometry_kind === "polygon";
  const list = useResource(() =>
    isArea
      ? api.GET("/api/v1/entities/{entity_id}/within", { params: { path: { entity_id: detail.id } } })
      : api.GET("/api/v1/entities/{entity_id}/nearby", { params: { path: { entity_id: detail.id }, query: { radius_km: 150 } } }),
  );
  return (
    <ResourceView resource={list} rows={3}>
      {(envelope) => {
        const items = envelope.data as (Schemas["EntityHit"] & { distance_km?: number })[];
        if (!items.length) return <p className="text-base text-muted">{isArea ? "No facilities recorded in this area yet." : "Nothing else within 150 km."}</p>;
        return (
          <div>
            <h3 className="mb-2 text-sm font-medium text-faint">{isArea ? "In this area" : "Within 150 km"}</h3>
            <ul className="divide-y divide-border">
              {items.map((h) => (
                <li key={h.id}>
                  <button type="button" onClick={() => onPick(h.id)} className="flex w-full items-center justify-between gap-3 py-2 text-left hover:text-accent">
                    <span className="min-w-0">
                      <span className="block truncate text-base text-text">{h.name}</span>
                      <span className="text-sm text-muted">{h.type_name}{h.is_demo ? " · demo" : ""}</span>
                    </span>
                    {h.distance_km !== undefined ? <span className="shrink-0 text-sm text-muted">{h.distance_km.toFixed(1)} km</span> : null}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        );
      }}
    </ResourceView>
  );
}

export function Sources({ meta, detail }: { meta: Meta; detail: Detail }) {
  return (
    <ul className="space-y-3">
      {meta.sources.map((s) => (
        <li key={s.id} className="text-base">
          <div className="flex items-center gap-2 font-medium text-text">
            {s.name} {s.is_demo ? <DemoBadge /> : null}
          </div>
          <div className="text-muted">Published by {s.publisher}</div>
          <div className="text-muted">Attribution: {s.attribution}</div>
          {s.licence_url && !s.is_demo ? (
            <a className="text-accent underline underline-offset-2" href={s.licence_url} target="_blank" rel="noreferrer">
              Licence terms
            </a>
          ) : null}
          {meta.as_of ? <div className="text-sm text-faint">Last refreshed {new Date(meta.as_of).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}</div> : null}
          {typeof (detail.metadata as Record<string, unknown>).source_file_sha256 === "string" ? (
            <div className="truncate text-xs text-faint" title="SHA-256 of the source file this row was loaded from">
              Source file {String((detail.metadata as Record<string, unknown>).source_file_sha256).slice(0, 16)}…
            </div>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

const num = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: Math.abs(v) >= 100 ? 0 : 2 });

/** What ATLAS measures about this place: its series (latest value, linked) and its most recent
 * flags. Empty places say so instead of showing a blank tab. */
function PlaceData({ id }: { id: string }) {
  const series = useResource(() => api.GET("/api/v1/series", { params: { query: { entity_id: id } } }));
  const flags = useResource(() =>
    api.GET("/api/v1/signals", { params: { query: { entity_id: id, range: "1y", limit: 5 } } }),
  );
  return (
    <div className="space-y-5">
      <ResourceView resource={flags} rows={2}>
        {(e) => {
          const cards = e.data.flatMap((c) => c.signals).slice(0, 5);
          return cards.length ? (
            <section aria-label="Recent flags">
              <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-faint">Flagged in the last year</h3>
              <ul className="space-y-1.5">
                {cards.map((c) => (
                  <li key={c.id}>
                    <Link href={`/signals/${c.id}`} className="text-sm text-accent underline-offset-2 hover:underline">
                      {c.headline}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ) : null;
        }}
      </ResourceView>
      <ResourceView resource={series} rows={4}>
        {(e) => {
          if (!e.data.length) {
            return <p className="text-sm text-faint">ATLAS has no data series for this place yet.</p>;
          }
          const population = e.data.find((s) => s.metric_id === "population_total");
          const groups = new Map<string, Schemas["SeriesSummary"][]>();
          for (const s of e.data) groups.set(s.metric_name, [...(groups.get(s.metric_name) ?? []), s]);
          return (
            <>
            {population ? <PopulationChange series={population} /> : null}
            <section aria-label="Data series" className="space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">{e.data.length} data series</h3>
              {[...groups.entries()].map(([metric, items]) => (
                <div key={metric}>
                  <h4 className="mb-1 text-sm font-medium text-muted">{metric}</h4>
                  <ul className="space-y-1">
                    {items.map((s) => (
                      <li key={s.id} className="flex items-baseline justify-between gap-3 text-sm">
                        <Link href={`/series/${s.id}`} className="min-w-0 truncate text-text underline-offset-2 hover:underline">
                          {s.name}
                        </Link>
                        <span className="num shrink-0 text-muted">
                          {s.latest_value != null ? `${num(s.latest_value)} ${s.unit}` : "—"}
                          {s.latest_period ? <span className="ml-1.5 text-xs text-faint">{s.latest_period.slice(0, 7)}</span> : null}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </section>
            </>
          );
        }}
      </ResourceView>
    </div>
  );
}

const SPANS = [1, 3, 5, 10, 20, 40] as const;
const people = (v: number) =>
  v >= 1e9 ? `${(v / 1e9).toFixed(2)}B` : v >= 1e6 ? `${(v / 1e6).toFixed(1)}M` : `${(v / 1e3).toFixed(0)}K`;

/** Population now and its change over 1 to 40 years, from the stored annual values. */
function PopulationChange({ series }: { series: Schemas["SeriesSummary"] }) {
  const obs = useResource(() =>
    api.GET("/api/v1/series/{series_id}/observations", { params: { path: { series_id: series.id } } }),
  );
  return (
    <ResourceView resource={obs} rows={3}>
      {(e) => {
        const byYear = new Map(
          e.data.points.filter((p) => p.value != null).map((p) => [Number(p.period_start.slice(0, 4)), p.value as number]),
        );
        const last = Math.max(...byYear.keys());
        const now = byYear.get(last);
        if (now == null) return null;
        return (
          <section aria-label="Population change" className="rounded-control bg-surface-2 p-2.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">Population</h3>
            <p className="num mt-0.5 text-md text-text">
              {now.toLocaleString("en-US")} <span className="text-xs text-faint">({last})</span>
            </p>
            <table className="mt-2 w-full text-sm">
              <caption className="sr-only">Population change over periods ending {last}</caption>
              <thead>
                <tr className="text-left text-xs text-faint">
                  <th scope="col" className="font-normal">Over</th>
                  <th scope="col" className="font-normal">From</th>
                  <th scope="col" className="text-right font-normal">Change</th>
                </tr>
              </thead>
              <tbody>
                {SPANS.map((y) => {
                  const then = byYear.get(last - y);
                  const pct = then ? (now / then - 1) * 100 : null;
                  return (
                    <tr key={y} className="border-t border-border">
                      <th scope="row" className="py-1 text-left font-normal text-muted">
                        {y} {y === 1 ? "year" : "years"}
                      </th>
                      <td className="num py-1 text-muted">
                        {then ? `${people(then)} (${last - y})` : "—"}
                      </td>
                      <td className={`num py-1 text-right ${pct == null ? "text-faint" : pct >= 0 ? "text-up" : "text-down"}`}>
                        {pct == null ? "—" : `${pct >= 0 ? "+" : "−"}${Math.abs(pct).toFixed(1)}%`}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <p className="mt-1.5 text-xs text-faint">World Bank WDI, midyear estimates.</p>
          </section>
        );
      }}
    </ResourceView>
  );
}

/** Place -> upstream, and what it affects: the curated, cited chains through this place's
 * causal factors (chokepoints first). Statistical links never appear here. */
function Why({ id }: { id: string }) {
  const impact = useResource(() => api.GET("/api/v1/impact/entities/{entity_id}", { params: { path: { entity_id: id } } }));
  const graph = useResource(() => api.GET("/api/v1/impact/graph"));
  const names = graph.state === "ready" ? Object.fromEntries(graph.data.nodes.map((n) => [n.id, n.name])) : {};
  return (
    <ResourceView resource={impact} rows={3}>
      {(d) =>
        d.nodes.length === 0 ? (
          <p className="text-sm text-muted">No curated causal links reach this place yet.</p>
        ) : (
          <div className="space-y-4">
            <p className="text-xs text-faint">
              Factors here: {d.nodes.map((n) => n.name).join(", ")}. Each link cites its evidence; solid is documented, dashed a hypothesis.
            </p>
            <section>
              <h3 className="mb-1 text-xs font-semibold uppercase tracking-wider text-faint">What it is exposed to</h3>
              <ImpactChains chains={d.upstream} names={names} empty="Nothing upstream in the curated graph." show={6} />
            </section>
            <section>
              <h3 className="mb-1 text-xs font-semibold uppercase tracking-wider text-faint">What it may affect</h3>
              <ImpactChains chains={d.downstream} names={names} empty="Nothing downstream in the curated graph." show={6} />
            </section>
          </div>
        )
      }
    </ResourceView>
  );
}

/** The publisher behind a location link, by its host. */
function sourceName(url: string): string {
  const host = (() => {
    try {
      return new URL(url).hostname;
    } catch {
      return "";
    }
  })();
  if (host.endsWith("wikidata.org")) return "Wikidata";
  if (host.endsWith("portwatch.imf.org")) return "IMF PortWatch";
  if (host.endsWith("gem.wiki") || host.endsWith("globalenergymonitor.org")) return "Global Energy Monitor";
  return host || "source";
}

