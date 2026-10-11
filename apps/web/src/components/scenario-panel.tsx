// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Segmented } from "@/components/ui/segmented";
import { Panel } from "@/components/ui/panel";
import { api, messageOf, type Schemas } from "@/lib/api";

type Closed = "hormuz" | "bab_el_mandeb" | "malacca" | "suez";
const CLOSABLE: Closed[] = ["hormuz", "bab_el_mandeb", "malacca", "suez"];
const CHOKEPOINTS: { id: Closed; label: string }[] = [
  { id: "hormuz", label: "Strait of Hormuz" },
  { id: "bab_el_mandeb", label: "Bab el-Mandeb (the Red Sea exit of the Hormuz bypass)" },
  { id: "malacca", label: "Malacca Strait (detour via Sunda or Lombok)" },
  { id: "suez", label: "Suez Canal (detour round the Cape)" },
];
const BEFORE_CRISIS = 70.9; // EIA Brent spot, February 2026 average

// What happened in 2026, for replays: EIA STEO September 2026 shut-ins; Brent from EIA spot.
const REPLAYS = [
  { value: "none", label: "No", loss: null, brent: null },
  { value: "marjun", label: "Mar–Jun 2026", loss: 9.435, brent: 103.2 },
  { value: "jul", label: "Jul 2026", loss: 4.98, brent: 83.8 },
  { value: "aug", label: "Aug 2026", loss: 6.72, brent: 91.1 },
] as const;
type Replay = (typeof REPLAYS)[number]["value"];

const fmt = (v: number, unit: string) => {
  if (unit === "%") return `${v >= 0 ? "+" : ""}${v.toFixed(Math.abs(v) < 10 ? 1 : 0)}%`;
  if (unit === "million b/d") return `${v.toFixed(1)} million b/d`;
  if (unit === "million barrels") return `${v.toFixed(0)} million barrels`;
  if (unit === "US cents per litre") return `${v.toFixed(0)}¢/litre`;
  if (unit === "US cents per gallon") return `${v.toFixed(0)}¢/gal`;
  if (unit === "US$ million a month") return `${v >= 1000 ? `$${(v / 1000).toFixed(1)}bn` : `$${Math.round(v)}m`} a month`;
  return `${v} ${unit}`;
};

function Stage({ step, cite }: { step: Schemas["Step"]; cite: (id: string) => number }) {
  const v = step.value;
  return (
    <li className="border-t border-border py-3 first:border-t-0">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <p className="text-sm font-medium text-text">
          {step.label}
          <span className="ml-1 align-super text-[10px] text-faint">{step.evidence.map((e) => cite(e)).join(",")}</span>
        </p>
        {v && v.p10 === v.p90 ? (
          <p className="num text-sm text-text">{fmt(v.p50, v.unit)}</p>
        ) : v ? (
          <p className="num text-sm text-text">
            {fmt(v.p10, v.unit)} to {fmt(v.p90, v.unit)} <span className="text-muted">(middle {fmt(v.p50, v.unit)})</span>
          </p>
        ) : (
          <p className="text-sm text-text">
            {step.direction === "up" ? "↑ rises" : "↓ falls"} <span className="text-muted">(direction only: no cited size)</span>
          </p>
        )}
      </div>
      <p className="mt-0.5 text-xs text-muted">{step.explanation}</p>
    </li>
  );
}

const money = (v: number[] | null | undefined) =>
  v && v.length === 2 ? `$${(v[0] / 1000).toFixed(1)}–${(v[1] / 1000).toFixed(1)}bn a month` : "";

function HitList({ title, hint, rows, show }: { title: string; hint: string; rows: Schemas["CountryHit"][]; show: "share" | "money" | "share_mt" }) {
  return (
    <div>
      <h4 className="text-sm font-medium text-text">{title}</h4>
      <p className="text-xs text-faint">{hint}</p>
      {rows.length ? (
        <ol className="mt-1 divide-y divide-border">
          {rows.map((h) => (
            <li key={h.id} className="flex items-baseline justify-between gap-3 py-1 text-sm">
              <span className="truncate text-text">{h.name}</span>
              <span className="num shrink-0 text-muted">
                {show === "share"
                  ? `${Math.round(h.share * 100)}% of ${h.crude_mbd.toFixed(1)} mb/d`
                  : show === "share_mt"
                    ? `${Math.round(h.share * 100)}% of ${(h.mt_year ?? 0).toFixed(1)} Mt a year`
                    : money(h.usd_m_month)}
              </span>
            </li>
          ))}
        </ol>
      ) : (
        <p className="mt-1 text-sm text-muted">None.</p>
      )}
    </div>
  );
}

/** Event -> everywhere: who is hit and who gains, ranked, from the routed flows. */
function Everywhere({ e }: { e: Schemas["Everywhere"] }) {
  return (
    <section className="mt-4 border-t border-border pt-3" aria-labelledby="everywhere-title">
      <h3 id="everywhere-title" className="text-xs font-semibold uppercase tracking-wider text-faint">Who is hit, who gains</h3>
      <div className="mt-2 grid gap-x-6 gap-y-4 md:grid-cols-2 xl:grid-cols-3">
        <HitList title="Supply cut off" hint="Share of each importer's crude with no sea route left" rows={e.cut_off_importers} show="share" />
        {e.delayed_importers.length ? <HitList title="Supply delayed" hint="Share of each importer's crude that must detour" rows={e.delayed_importers} show="share" /> : null}
        <HitList title="Pays most" hint="Extra cost of all crude imports at the scenario price" rows={e.import_bill} show="money" />
        <HitList title="Exports stranded" hint="Share of each exporter's crude that cannot leave" rows={e.stranded_exporters} show="share" />
        <HitList title="Exporters who gain" hint="Extra revenue on exports that still sail" rows={e.gaining_exporters} show="money" />
      </div>
      <p className="mt-2 text-xs text-faint">{e.note}</p>
    </section>
  );
}

const WHAT: Record<string, string> = { crude: "Crude", lng: "LNG" };
const FUEL: Record<string, string> = {
  jet_fuel: "jet fuel",
  diesel: "diesel",
  jet_fuel_and_diesel: "jet fuel and diesel",
  marine_fuel: "marine fuel",
};

function usdM(x: number): string {
  return x >= 1000 ? `$${(x / 1000).toFixed(1)}bn` : `$${Math.round(x)}m`;
}

/** Companies hit: the fuel-heavy transport companies' extra fuel bill a month at the scenario's
 * Brent range, from their own SEC filings. */
function Companies({ c }: { c: Schemas["CompaniesView"] }) {
  if (!c.companies.length) return null;
  return (
    <section className="mt-4 border-t border-border pt-3" aria-labelledby="companies-title">
      <h3 id="companies-title" className="text-xs font-semibold uppercase tracking-wider text-faint">
        Companies hit: extra fuel bill
      </h3>
      <table className="mt-2 w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-faint">
            <th className="py-1 pr-3 font-medium">Company</th>
            <th className="py-1 pr-3 font-medium">Burns</th>
            <th className="py-1 pr-3 text-right font-medium">Fuel bill a year</th>
            <th className="py-1 pr-3 text-right font-medium">Share of revenue</th>
            <th className="py-1 pr-3 text-right font-medium">Extra a month</th>
            <th className="py-1 text-right font-medium">Of a month&apos;s revenue</th>
          </tr>
        </thead>
        <tbody>
          {c.companies.map((h) => (
            <tr key={h.id} className="border-t border-border/60">
              <td className="py-1 pr-3 text-text">{h.name}</td>
              <td className="py-1 pr-3 text-muted">{FUEL[h.fuel] ?? h.fuel}</td>
              <td className="num py-1 pr-3 text-right text-muted">
                {usdM(h.fuel_cost_usd_m)} <span className="text-xs text-faint">({h.year})</span>
              </td>
              <td className="num py-1 pr-3 text-right text-muted">
                {h.fuel_share_of_revenue !== null && h.fuel_share_of_revenue !== undefined ? `${Math.round(h.fuel_share_of_revenue * 100)}%` : "–"}
              </td>
              <td className="num py-1 pr-3 text-right text-text">
                {h.extra_usd_m_month ? `${usdM(h.extra_usd_m_month[0])}–${usdM(h.extra_usd_m_month[1])}` : "not sized"}
              </td>
              <td className="num py-1 text-right text-text">
                {h.extra_share_of_revenue
                  ? `${(h.extra_share_of_revenue[0] * 100).toFixed(1)}–${(h.extra_share_of_revenue[1] * 100).toFixed(1)}%`
                  : "–"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-faint">{c.note}</p>
    </section>
  );
}

const ROLE: Record<string, string> = { refiner: "Refiner", producer: "Producer", integrated: "Integrated", oil_marketing: "Oil marketing" };

/** A company's money effect, signed from its own side: a loss shows as −, a gain as +. */
function signedRange(r: number[], side: string): string {
  const v = side === "gains" ? r : r.map((x) => -x);
  const f = (x: number) => (x === 0 ? "$0" : x < 0 ? `−${usdM(-x)}` : `+${usdM(x)}`);
  const [a, b] = [...v].sort((x, y) => Math.abs(x) - Math.abs(y));
  return `${f(a)} to ${f(b)}`;
}

/** Refiners and producers (phase D): a refinery outage's lost margin for each owner, and each
 * producer's extra crude revenue at the scenario's price range, from their 10-K filings. */
function Energy({ e }: { e: Schemas["EnergyView"] }) {
  if (!e.hits.length) return null;
  return (
    <section className="mt-4 border-t border-border pt-3" aria-labelledby="energy-title">
      <h3 id="energy-title" className="text-xs font-semibold uppercase tracking-wider text-faint">
        Refiners, producers and oil marketing companies
      </h3>
      {e.outage_owned_share !== null && e.outage_owned_share !== undefined ? (
        <p className="mt-1 text-xs text-muted">
          Owners listed here run {Math.round(e.outage_owned_share * 100)}% of the refinery runs the shock stops; the rest belongs to
          owners ATLAS has no filed figures for.
        </p>
      ) : null}
      <table className="mt-2 w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-faint">
            <th className="py-1 pr-3 font-medium">Company</th>
            <th className="py-1 pr-3 font-medium">Role</th>
            <th className="py-1 pr-3 font-medium">How the scenario reaches it</th>
            <th className="py-1 pr-3 text-right font-medium">A month</th>
            <th className="py-1 text-right font-medium">Of a month&apos;s revenue</th>
          </tr>
        </thead>
        <tbody>
          {e.hits.map((h) => (
            <tr key={`${h.id}-${h.edge}`} className="border-t border-border/60 align-top">
              <td className="py-1 pr-3 text-text">{h.name}</td>
              <td className="py-1 pr-3 text-muted">{ROLE[h.role] ?? h.role}</td>
              <td className="py-1 pr-3 text-muted">
                {h.channel}
                <span className="block text-xs text-faint">{h.sized}</span>
              </td>
              <td
                className={`num py-1 pr-3 text-right ${
                  h.usd_m_month && (h.side === "gains") === h.usd_m_month[1] > 0 ? "text-up" : "text-down"
                }`}
              >
                {h.usd_m_month ? signedRange(h.usd_m_month, h.side) : <span className="text-muted">not sized</span>}
              </td>
              <td className="num py-1 text-right text-text">
                {h.share_of_revenue
                  ? `${(h.share_of_revenue[0] * 100).toFixed(1)}–${(h.share_of_revenue[1] * 100).toFixed(1)}%`
                  : "–"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-faint">{e.note}</p>
    </section>
  );
}

/** A company as the place: the refineries it owns (EIA parent), and the pipelines it owns that
 * the scenario strands, or that bypass it. */
function CompanyAssets({ c }: { c: Schemas["CompanyPlace"] }) {
  const refineries = c.refineries ?? [];
  return (
    <div className="mt-3">
      {refineries.length ? (
        <table className="mb-3 w-full text-sm">
          <caption className="mb-1 text-left text-xs font-semibold uppercase tracking-wider text-faint">
            Refineries it owns ({refineries.length})
          </caption>
          <thead>
            <tr className="text-left text-xs text-faint">
              <th className="pr-4 font-medium">Refinery</th>
              <th className="pr-4 font-medium">Country</th>
              <th className="pr-4 text-right font-medium">Capacity, mb/d</th>
              <th className="pr-4 text-right font-medium">Its share</th>
              <th className="text-right font-medium">In this scenario</th>
            </tr>
          </thead>
          <tbody>
            {refineries.map((r) => (
              <tr key={r.id} className="border-t border-border/60">
                <td className="pr-4 text-text">{r.name}</td>
                <td className="pr-4 text-muted">{r.country ?? "—"}</td>
                <td className="num pr-4 text-right text-muted">{r.capacity_mbd?.toFixed(2) ?? "unknown"}</td>
                <td className="num pr-4 text-right text-muted">{r.owner_share !== null && r.owner_share !== undefined ? `${Math.round(r.owner_share * 100)}%` : "unknown"}</td>
                <td className={`text-right ${r.stopped ? "text-bad" : "text-muted"}`}>{r.stopped ? "stopped" : "running"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {c.fields?.length ? (
        <table className="mb-3 w-full text-sm">
          <caption className="mb-1 text-left text-xs font-semibold uppercase tracking-wider text-faint">
            Oil and gas fields it owns (largest {c.fields.length} of {c.fields_total}, GEM)
          </caption>
          <thead>
            <tr className="text-left text-xs text-faint">
              <th className="pr-4 font-medium">Field</th>
              <th className="pr-4 font-medium">Country</th>
              <th className="pr-4 font-medium">Status</th>
              <th className="pr-4 text-right font-medium">Liquids, mb/d</th>
              <th className="text-right font-medium">Its share</th>
            </tr>
          </thead>
          <tbody>
            {c.fields.map((f) => (
              <tr key={f.id} className="border-t border-border/60">
                <td className="pr-4 text-text">{f.name}</td>
                <td className="pr-4 text-muted">{f.country ?? "—"}</td>
                <td className="pr-4 text-muted">{f.status}</td>
                <td className="num pr-4 text-right text-muted">
                  {f.liquids_mbd !== null && f.liquids_mbd !== undefined ? f.liquids_mbd.toFixed(2) : "unknown"}
                  {f.year ? <span className="text-xs text-faint"> ({f.year})</span> : null}
                </td>
                <td className="num text-right text-muted">{f.owner_share !== null && f.owner_share !== undefined ? `${Math.round(f.owner_share * 100)}%` : "unknown"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {c.assets.length ? (
        <table className="w-full text-sm">
          <caption className="mb-1 text-left text-xs font-semibold uppercase tracking-wider text-faint">
            Oil pipelines it owns in countries the closure strands ({c.assets_total})
          </caption>
          <thead>
            <tr className="text-left text-xs text-faint">
              <th className="pr-4 font-medium">Pipeline</th>
              <th className="pr-4 font-medium">Country</th>
              <th className="pr-4 text-right font-medium">Capacity, mb/d</th>
              <th className="pr-4 text-right font-medium">Its share</th>
              <th className="text-right font-medium">Country&apos;s exports stranded</th>
            </tr>
          </thead>
          <tbody>
            {c.assets.map((a) => (
              <tr key={a.name} className="border-t border-border/60">
                <td className="pr-4 text-text">{a.name}</td>
                <td className="pr-4 text-muted">{a.country}</td>
                <td className="num pr-4 text-right text-muted">{a.capacity_mbd?.toFixed(2) ?? "unknown"}</td>
                <td className="num pr-4 text-right text-muted">{a.owner_share !== null ? `${Math.round(a.owner_share * 100)}%` : "unknown"}</td>
                <td className="num text-right text-text">{a.bypass ? "bypass: in use" : `${Math.round(a.stranded_share * 100)}%`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      <p className="mt-1 text-xs text-muted">{c.note}</p>
    </div>
  );
}

/** Who uses the state's fuel, and the crude cost the scenario's price range adds to each. */
function FuelUsers({ f, name }: { f: Schemas["FuelBill"]; name: string }) {
  return (
    <div className="mt-3">
      <table className="w-full text-sm">
        <caption className="mb-1 text-left text-xs font-semibold uppercase tracking-wider text-faint">
          Who uses {name}&apos;s fuel ({f.period}, {f.source})
        </caption>
        <thead>
          <tr className="text-left text-xs text-faint">
            <th className="pr-4 font-medium">Users</th>
            <th className="pr-4 text-right font-medium">Million barrels a year</th>
            <th className="pr-4 text-right font-medium">Share</th>
            <th className="text-right font-medium">Extra crude cost a month</th>
          </tr>
        </thead>
        <tbody>
          {f.rows.map((r) => (
            <tr key={r.label} className="border-t border-border/60">
              <td className={r.parent ? "pl-4 pr-4 text-muted" : "pr-4 text-text"}>{r.label}</td>
              <td className="num pr-4 text-right text-muted">{r.mbbl_year.toFixed(1)}</td>
              <td className="num pr-4 text-right text-muted">{Math.round(r.share * 100)}%</td>
              <td className="num text-right text-text">
                {usdM(r.extra_usd_m_month[0])} to {usdM(r.extra_usd_m_month[1])}
              </td>
            </tr>
          ))}
          <tr className="border-t border-border font-medium">
            <td className="pr-4 text-text">All users</td>
            <td className="num pr-4 text-right text-text">{f.total_mbbl_year.toFixed(1)}</td>
            <td className="num pr-4 text-right text-muted">100%</td>
            <td className="num text-right text-text">
              {usdM(f.extra_usd_m_month[0])} to {usdM(f.extra_usd_m_month[1])}
            </td>
          </tr>
        </tbody>
      </table>
      <p className="mt-1 text-xs text-muted">{f.note}</p>
    </div>
  );
}

function OnePlace({
  places,
  value,
  onChange,
  group,
  onGroup,
  p,
}: {
  places: Schemas["PlaceOption"][];
  value: string;
  onChange: (v: string) => void;
  group: string;
  onGroup: (v: string) => void;
  p: Schemas["PlaceImpact"] | null;
}) {
  const groups = p && !p.country && p.fuel ? p.fuel.rows.filter((r) => !r.label.startsWith("Diesel the country")) : [];
  if (!places.length) return null;
  return (
    <section className="mt-4 border-t border-border pt-3" aria-labelledby="one-place-title">
      <div className="flex flex-wrap items-center gap-3">
        <h3 id="one-place-title" className="scroll-mt-16 text-xs font-semibold uppercase tracking-wider text-faint">
          Does it reach one place?
        </h3>
        <select
          aria-label="Place"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="h-8 rounded-control border border-border-control bg-surface px-2 text-sm text-text"
        >
          <option value="">Pick a country, state or company</option>
          {places.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
              {o.kind === "state" ? " (state)" : o.kind === "company" ? " (company)" : ""}
            </option>
          ))}
        </select>
      </div>
      {groups.length && p?.fuel?.source.startsWith("UN") ? (
        <select
          aria-label="Consumer group"
          value={group}
          onChange={(e) => onGroup(e.target.value)}
          className="mt-2 h-8 rounded-control border border-border-control bg-surface px-2 text-sm text-text"
        >
          <option value="">The whole country, or one consumer group</option>
          {groups.map((r) => (
            <option key={r.label} value={r.label}>
              {r.label}
            </option>
          ))}
        </select>
      ) : null}
      {p ? (
        <div className="mt-2">
          <ul className="space-y-1 text-sm text-text">
            {p.verdict.map((v) => (
              <li key={v}>{v}</li>
            ))}
          </ul>
          {p.flows.length ? (
            <table className="mt-2 text-sm">
              <thead>
                <tr className="text-left text-xs text-faint">
                  <th className="pr-4 font-medium">Routed flow{p.country ? ` (${p.country})` : ""}</th>
                  <th className="pr-4 text-right font-medium">Mt a year</th>
                  <th className="pr-4 text-right font-medium">Cut off</th>
                  <th className="text-right font-medium">Must detour</th>
                </tr>
              </thead>
              <tbody>
                {p.flows.map((f) => (
                  <tr key={`${f.commodity}-${f.side}`} className="border-t border-border/60">
                    <td className="pr-4 text-text">
                      {WHAT[f.commodity]} {f.side}s
                    </td>
                    <td className="num pr-4 text-right text-muted">{f.mt_year.toFixed(1)}</td>
                    <td className="num pr-4 text-right text-text">{Math.round(f.cut_share * 100)}%</td>
                    <td className="num text-right text-text">{Math.round(f.delayed_share * 100)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
          {p.fuel && !p.group ? <FuelUsers f={p.fuel} name={p.name} /> : null}
          {p.company ? <CompanyAssets c={p.company} /> : null}
          {p.pump ? (
            <p className="mt-2 text-xs text-muted">
              <span className="font-semibold uppercase tracking-wider text-faint">Pump pass-through </span>
              <span className="num text-text">{p.pump.pass_through.toFixed(2)}</span> ({p.pump.reading}). {p.pump.note}
            </p>
          ) : null}
          {p.steps.length ? (
            <p className="mt-2 text-xs text-muted">
              The engine&apos;s own figures for this place ({p.steps.map((s) => s.label.split(":")[0]).join("; ")}) are above, with
              their sources.
            </p>
          ) : null}
          {p.paths.length ? (
            <div className="mt-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-faint">Curated paths</p>
              <ul className="mt-1 space-y-1 text-sm">
                {p.paths.map((c) => (
                  <li key={c.edge_ids.join("|")} className="text-text">
                    {c.summary}{" "}
                    <span className="text-xs text-muted">
                      ({c.weakest_confidence} confidence at its weakest link, {c.lag_days_min}-{c.lag_days_max} days)
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

/** LNG: what is trapped and who loses it (routed flows), beside what was observed in 2026. */
function Lng({ l }: { l: Schemas["LngView"] }) {
  if (!l.trapped_mt_year && !l.delayed_importers.length) return null;
  return (
    <section className="mt-4 border-t border-border pt-3" aria-labelledby="lng-title">
      <h3 id="lng-title" className="text-xs font-semibold uppercase tracking-wider text-faint">LNG</h3>
      {l.trapped_mt_year ? (
        <p className="mt-1 text-sm text-text">
          <span className="num">{l.trapped_mt_year.toFixed(1)}</span> million tonnes a year of LNG cannot leave (
          {Math.round((l.trapped_mt_year / Math.max(l.routed_mt_year, 1)) * 100)}% of the {l.routed_mt_year.toFixed(0)} Mt ATLAS routes).
        </p>
      ) : null}
      <div className="mt-2 grid gap-x-6 gap-y-4 md:grid-cols-2 xl:grid-cols-3">
        {l.cut_off_importers.length ? <HitList title="LNG cut off" hint="Share of each importer's LNG with no sea route left" rows={l.cut_off_importers} show="share_mt" /> : null}
        {l.delayed_importers.length ? <HitList title="LNG delayed" hint="Share of each importer's LNG that must detour" rows={l.delayed_importers} show="share_mt" /> : null}
        {l.stranded_exporters.length ? <HitList title="LNG stranded" hint="Share of each exporter's LNG that cannot leave" rows={l.stranded_exporters} show="share_mt" /> : null}
      </div>
      {l.observed.length ? (
        <div className="mt-3 rounded-control bg-surface-2 px-3 py-2">
          <p className="text-xs font-semibold uppercase tracking-wider text-faint">Observed in 2026, and the engine scored against it</p>
          <ul className="mt-1 space-y-0.5 text-sm text-text">
            {l.observed.map((o) => (
              <li key={o.label}>
                {o.label}: <span className="num">{o.value}</span> <span className="text-xs text-muted">({o.source})</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <p className="mt-2 text-xs text-faint">{l.note}</p>
    </section>
  );
}

type Release = "us_spr" | "india_spr";
type ShockKind = "none" | "outage" | "field" | "lng_terminal" | "pipeline" | "opec_cut" | "refinery" | "hurricane" | "export_ban";
const RESERVES: { id: Release; label: string }[] = [
  { id: "us_spr", label: "US Strategic Petroleum Reserve" },
  { id: "india_spr", label: "India's strategic caverns (ISPRL)" },
];

const KINDS: { value: "all" | Schemas["ScoreRow"]["kind"]; label: string }[] = [
  { value: "all", label: "Everyone" },
  { value: "country", label: "Countries" },
  { value: "group", label: "Consumer groups" },
  { value: "state", label: "US and Indian states" },
  { value: "company", label: "Companies" },
];
const fmtRange = (r: number[], f: (x: number) => string) => `${f(r[0])} to ${f(r[1])}`;
const pctOf = (x: number) => (Math.abs(x) >= 10 ? `${x.toFixed(0)}%` : Math.abs(x) >= 1 ? `${x.toFixed(1)}%` : `${x.toFixed(2)}%`);

/** The scoring stage: one ranked list of everyone the scenario reaches, filterable. */
function Ranked({ r }: { r: Schemas["Ranking"] }) {
  const [kind, setKind] = useState<(typeof KINDS)[number]["value"]>("all");
  const [side, setSide] = useState<"loses" | "gains">("loses");
  // ?by=burden (the Overview's "hit hardest" sorts by burden) opens the list the same way. The
  // list renders only after the scenario loads in the browser, so `window` is there.
  const [by, setBy] = useState<"size" | "burden">(() =>
    typeof window !== "undefined" && new URLSearchParams(window.location.search).get("by") === "burden" ? "burden" : "size",
  );
  const [country, setCountry] = useState<string>("");
  const [region, setRegion] = useState<string>("");
  const [shown, setShown] = useState(25);
  const regions = [...new Set(r.rows.map((x) => x.region).filter(Boolean) as string[])].sort();
  const countries = [...new Set(r.rows.map((x) => x.where ?? (x.kind === "country" ? x.name : null)).filter(Boolean) as string[])].sort();
  const rows = r.rows
    .filter((x) => x.side === side && (kind === "all" || x.kind === kind))
    .filter((x) => !country || x.where === country || (x.kind === "country" && x.name === country))
    .filter((x) => !region || x.region === region)
    .filter((x) => by === "size" || x.burden_pct)
    .sort((a, b) =>
      by === "size"
        ? b.usd_m_month[0] + b.usd_m_month[1] - (a.usd_m_month[0] + a.usd_m_month[1])
        : (b.burden_pct![0] + b.burden_pct![1]) - (a.burden_pct![0] + a.burden_pct![1]),
    );
  return (
    <section className="mt-4 border-t border-border pt-3" aria-labelledby="ranked-title">
      <h3 id="ranked-title" className="scroll-mt-16 text-xs font-semibold uppercase tracking-wider text-faint">
        Ranked: who is hit most
      </h3>
      <div className="mt-2 flex flex-wrap items-end gap-3">
        <Segmented label="Who" options={KINDS} value={kind} onChange={(v) => { setKind(v); setShown(25); }} />
        <Segmented label="Side" options={[{ value: "loses", label: "Losers" }, { value: "gains", label: "Gainers" }]} value={side} onChange={setSide} />
        <Segmented
          label="Rank by"
          options={[{ value: "size", label: "Size ($ a month)" }, { value: "burden", label: "Burden (% of GDP or revenue)" }]}
          value={by}
          onChange={setBy}
        />
        <select
          aria-label="Country filter"
          value={country}
          onChange={(e) => setCountry(e.target.value)}
          className="h-8 rounded-control border border-border-control bg-surface px-2 text-sm text-text"
        >
          <option value="">All countries</option>
          {countries.map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
        <select
          aria-label="Region filter"
          value={region}
          onChange={(e) => setRegion(e.target.value)}
          className="h-8 rounded-control border border-border-control bg-surface px-2 text-sm text-text"
        >
          <option value="">All regions</option>
          {regions.map((g) => (
            <option key={g} value={g}>{g}</option>
          ))}
        </select>
      </div>
      <table className="mt-2 w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-faint">
            <th className="w-8 pr-2 font-medium">#</th>
            <th className="pr-4 font-medium">Who</th>
            <th className="pr-4 text-right font-medium">Extra a month</th>
            <th className="pr-4 text-right font-medium">Burden</th>
            <th className="pr-4 font-medium">Through</th>
            <th className="text-right font-medium">Lag, confidence</th>
          </tr>
        </thead>
        <tbody>
          {rows.slice(0, shown).map((x, i) => (
            <tr key={`${x.kind}-${x.id}-${x.name}-${x.channel}`} className="border-t border-border/60 align-top">
              <td className="num pr-2 text-faint">{i + 1}</td>
              <td className="pr-4 text-text">
                {x.name}
                {x.where ? <span className="text-muted">, {x.where}</span> : null}
                <span className="ml-1 text-xs text-faint">({x.kind})</span>
                {x.physical ? <div className="text-xs text-muted">{x.physical}</div> : null}
              </td>
              <td className="num whitespace-nowrap pr-4 text-right text-text">{fmtRange(x.usd_m_month, usdM)}</td>
              <td className="num whitespace-nowrap pr-4 text-right text-muted">
                {x.burden_pct ? `${fmtRange(x.burden_pct, pctOf)} of ${x.yardstick}` : "no yardstick"}
              </td>
              <td className="pr-4 text-xs text-muted">{x.channel}</td>
              <td className="num text-right text-xs text-muted">
                {x.lag_days[0]}-{x.lag_days[1]} days, {x.confidence}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > shown ? (
        <button type="button" onClick={() => setShown((n) => n + 50)} className="mt-2 text-sm text-accent underline underline-offset-2">
          Show more ({rows.length - shown} left)
        </button>
      ) : null}
      {!rows.length ? <p className="mt-2 text-sm text-muted">Nothing reached in this filter.</p> : null}
      <p className="mt-2 text-xs text-muted">{r.note}</p>
    </section>
  );
}

function ShockPick({ label, value, onChange, placeholder, options }: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  options: [string, string][];
}) {
  return (
    <select
      aria-label={label}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="mt-2 block h-8 max-w-80 rounded-control border border-border-control bg-surface px-2 text-sm text-text"
    >
      <option value="">{placeholder}</option>
      {options.map(([v, l]) => (
        <option key={v} value={v}>
          {l}
        </option>
      ))}
    </select>
  );
}

/** "If a chokepoint closes, what happens, to whom, and how strongly?" The staged engine over
 * the curated, cited links, as ranges; or a replay of 2026 with what actually happened. */
export function ScenarioPanel() {
  // ?closed=suez (an Overview playbook) opens with that closure; Hormuz otherwise.
  const params = useSearchParams();
  const [closed, setClosed] = useState<Closed[]>(() => {
    const asked = (params.get("closed") ?? "").split(",").filter((c): c is Closed => CLOSABLE.includes(c as Closed));
    // A terminal playbook (?lng_terminal=) opens with no closure, only that shock.
    return asked.length ? asked : params.get("lng_terminal") ? [] : ["hormuz"];
  });
  const [share, setShare] = useState<"0.25" | "0.5" | "0.75" | "1">("1");
  const [start, setStart] = useState<"today" | "before">("before");
  const [replay, setReplay] = useState<Replay>("none");
  const [months, setMonths] = useState<"1" | "3" | "6" | "12">("1");
  const [place, setPlace] = useState<string>("");
  const [group, setGroup] = useState<string>("");
  const [release, setRelease] = useState<Release[]>([]);
  const [shock, setShock] = useState<ShockKind>(params.get("lng_terminal") ? "lng_terminal" : "none");
  const [outage, setOutage] = useState<string>("");
  const [outageShare, setOutageShare] = useState<"0.25" | "0.5" | "1">("1");
  const [pipeline, setPipeline] = useState<string>("");
  const [field, setField] = useState<string>("");
  const [terminal, setTerminal] = useState<string>(params.get("lng_terminal") ?? "");
  const [cut, setCut] = useState<"1" | "2" | "3">("2");
  const [refinery, setRefinery] = useState<string>("");
  const [hurricane, setHurricane] = useState<string>("");
  const [exporter, setExporter] = useState<string>("");
  // The shock targets come with every reply; kept apart so they stay while nothing is chosen.
  const [targets, setTargets] = useState<Pick<
    Schemas["ScenarioOut"],
    "producers" | "fields" | "lng_terminals" | "pipelines" | "refineries" | "hurricanes" | "exporters"
  > | null>(null);
  const [out, setOut] = useState<Schemas["ScenarioOut"] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const r = closed.includes("hormuz") ? REPLAYS.find((x) => x.value === replay)! : REPLAYS[0];
  const shockQuery =
    shock === "outage" && outage
      ? { outage, outage_share: Number(outageShare) }
      : shock === "field" && field
        ? { field }
      : shock === "lng_terminal" && terminal
        ? { lng_terminal: terminal }
      : shock === "pipeline" && pipeline
        ? { pipeline }
        : shock === "opec_cut"
          ? { opec_cut: Number(cut) }
          : shock === "refinery" && refinery
            ? { refinery }
            : shock === "hurricane" && hurricane
              ? { hurricane }
              : shock === "export_ban" && exporter
                ? { export_ban: exporter }
                : {};
  const query = JSON.stringify([closed, share, start, replay, months, place, release, shockQuery, group]);
  useEffect(() => {
    let live = true;
    const [c, sh, st, rp, mo, pl, rel, sq, gr] = JSON.parse(query) as [
      Closed[], string, string, Replay, string, string, Release[], Record<string, string | number>, string,
    ];
    const rep = c.includes("hormuz") ? REPLAYS.find((x) => x.value === rp)! : REPLAYS[0];
    const first = targets === null;
    if (!c.length && !Object.keys(sq).length && !first) {
      Promise.resolve().then(() => live && setOut(null));
      return () => {
        live = false;
      };
    }
    api
      .GET("/api/v1/impact/scenario", {
        params: {
          query: {
            ...(c.length || Object.keys(sq).length ? { closed: c } : { closed: ["hormuz"] }),
            ...sq,
            closure: Number(sh),
            months: Number(mo),
            ...(st === "before" || rep.loss !== null ? { start: "2026-02-01" } : {}),
            ...(rep.loss !== null ? { observed_loss: rep.loss } : {}),
            ...(pl ? { place: pl } : {}),
            ...(pl && gr ? { group: gr } : {}),
            // A replay uses the loss that happened, which already includes any reserves released.
            ...(rel.length && rep.loss === null ? { release: rel } : {}),
          },
        },
      })
      .then(({ data, error: err }) => {
        if (!live) return;
        setError(data ? null : messageOf(err));
        if (data)
          setTargets({
            producers: data.producers,
            fields: data.fields,
            lng_terminals: data.lng_terminals,
            pipelines: data.pipelines,
            refineries: data.refineries,
            hurricanes: data.hurricanes,
            exporters: data.exporters,
          });
        // The first load only fetches the shock targets when nothing is chosen.
        setOut(c.length || Object.keys(sq).length ? (data ?? null) : null);
      });
    return () => {
      live = false;
    };
  }, [query]);

  // A link from the Overview names a section (#ranked-title, #one-place-title, #replays): go
  // there once the first result has drawn it.
  const arrived = out !== null;
  useEffect(() => {
    const id = arrived ? window.location.hash.slice(1) : "";
    if (id) document.getElementById(id)?.scrollIntoView({ block: "start" });
  }, [arrived]);

  const evidence = out?.evidence ?? [];
  const cite = (id: string) => evidence.findIndex((e) => e.id === id) + 1;
  const price = out?.result.steps.find((s) => s.stage === "market")?.value;
  const actual = r.brent !== null ? (r.brent / BEFORE_CRISIS - 1) * 100 : null;

  return (
    <Panel title="Scenario: a closure or a supply shock">
      <div className="flex flex-wrap items-start gap-x-6 gap-y-3">
        <fieldset>
          <legend className="mb-1 text-xs font-semibold uppercase tracking-wider text-faint">Close</legend>
          {CHOKEPOINTS.map((c) => (
            <label key={c.id} className="flex items-center gap-2 text-sm text-text">
              <input
                type="checkbox"
                checked={closed.includes(c.id)}
                onChange={(e) => setClosed((s) => (e.target.checked ? [...s, c.id] : s.filter((x) => x !== c.id)))}
              />
              {c.label}
            </label>
          ))}
        </fieldset>
        <Segmented
          label="How much is stopped"
          options={[
            { value: "0.25", label: "25%" },
            { value: "0.5", label: "50%" },
            { value: "0.75", label: "75%" },
            { value: "1", label: "All" },
          ]}
          value={share}
          onChange={setShare}
        />
        <Segmented
          label="For how long"
          options={[
            { value: "1", label: "1 month" },
            { value: "3", label: "3" },
            { value: "6", label: "6" },
            { value: "12", label: "12" },
          ]}
          value={months}
          onChange={setMonths}
        />
        <Segmented
          label="Start from"
          options={[
            { value: "before", label: `Before the 2026 crisis ($${BEFORE_CRISIS})` },
            { value: "today", label: "Today's Brent" },
          ]}
          value={replay === "none" ? start : "before"}
          onChange={setStart}
        />
        <fieldset className="min-w-0">
          <legend className="mb-1 text-xs font-semibold uppercase tracking-wider text-faint">Or a shock</legend>
          <select
            aria-label="Shock"
            value={shock}
            onChange={(e) => setShock(e.target.value as ShockKind)}
            className="h-8 rounded-control border border-border-control bg-surface px-2 text-sm text-text"
          >
            <option value="none">None</option>
            <option value="outage">Production outage in a country</option>
            <option value="field">Oil field outage</option>
            <option value="lng_terminal">LNG export terminal outage</option>
            <option value="pipeline">Oil pipeline outage</option>
            <option value="opec_cut">OPEC+ cut</option>
            <option value="refinery">Refinery outage</option>
            <option value="hurricane">Hurricane on Gulf Coast refineries</option>
            <option value="export_ban">Fuel export ban</option>
          </select>
          {shock === "field" ? (
            <ShockPick label="Field" value={field} onChange={setField} placeholder="Pick an oil field (the 100 largest operating, GEM)"
              options={(targets?.fields ?? []).map((t) => [t.id, `${t.name} (${t.mbd.toFixed(2)} mb/d, ${t.as_of})`])} />
          ) : null}
          {shock === "lng_terminal" ? (
            <ShockPick label="Terminal" value={terminal} onChange={setTerminal} placeholder="Pick an LNG export terminal (operating, GEM)"
              options={(targets?.lng_terminals ?? []).map((t) => [t.id, `${t.name} (${t.mbd.toFixed(1)} Mt a year)`])} />
          ) : null}
          {shock === "refinery" ? (
            <ShockPick label="Refinery" value={refinery} onChange={setRefinery} placeholder="Pick a refinery (US and India: capacity known)"
              options={(targets?.refineries ?? []).map((t) => [t.id, `${t.name} (${t.mbd.toFixed(2)} mb/d)`])} />
          ) : null}
          {shock === "hurricane" ? (
            <ShockPick label="Region" value={hurricane} onChange={setHurricane} placeholder="Pick a region"
              options={(targets?.hurricanes ?? []).map((h) => [h, h])} />
          ) : null}
          {shock === "export_ban" ? (
            <ShockPick label="Exporter" value={exporter} onChange={setExporter} placeholder="Pick a fuel exporter"
              options={(targets?.exporters ?? []).map((t) => [t.id, `${t.name} (${t.mbd.toFixed(2)} mb/d, ${t.as_of})`])} />
          ) : null}
          {shock === "outage" ? (
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <select
                aria-label="Country"
                value={outage}
                onChange={(e) => setOutage(e.target.value)}
                className="h-8 max-w-56 rounded-control border border-border-control bg-surface px-2 text-sm text-text"
              >
                <option value="">Pick a producer</option>
                {(targets?.producers ?? []).map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name} ({t.mbd.toFixed(2)} mb/d, {t.as_of})
                  </option>
                ))}
              </select>
              <Segmented
                label="Share lost"
                options={[
                  { value: "0.25", label: "25%" },
                  { value: "0.5", label: "50%" },
                  { value: "1", label: "All" },
                ]}
                value={outageShare}
                onChange={setOutageShare}
              />
            </div>
          ) : null}
          {shock === "pipeline" ? (
            <select
              aria-label="Pipeline"
              value={pipeline}
              onChange={(e) => setPipeline(e.target.value)}
              className="mt-2 block h-8 max-w-72 rounded-control border border-border-control bg-surface px-2 text-sm text-text"
            >
              <option value="">Pick an oil pipeline</option>
              {(targets?.pipelines ?? []).map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.mbd.toFixed(2)} mb/d capacity)
                </option>
              ))}
            </select>
          ) : null}
          {shock === "opec_cut" ? (
            <div className="mt-2">
              <Segmented
                label="Cut announced (million b/d)"
                options={[
                  { value: "1", label: "1" },
                  { value: "2", label: "2" },
                  { value: "3", label: "3" },
                ]}
                value={cut}
                onChange={setCut}
              />
            </div>
          ) : null}
        </fieldset>
        {r.loss === null ? (
          <fieldset>
            <legend className="mb-1 text-xs font-semibold uppercase tracking-wider text-faint">Release reserves</legend>
            {RESERVES.map((x) => (
              <label key={x.id} className="flex items-center gap-2 text-sm text-text">
                <input
                  type="checkbox"
                  checked={release.includes(x.id)}
                  onChange={(e) => setRelease((s) => (e.target.checked ? [...s, x.id] : s.filter((v) => v !== x.id)))}
                />
                {x.label}
              </label>
            ))}
          </fieldset>
        ) : null}
        {closed.includes("hormuz") ? (
          <Segmented
            label="Replay 2026 (use the loss that happened)"
            options={REPLAYS.map((x) => ({ value: x.value, label: x.label }))}
            value={replay}
            onChange={setReplay}
          />
        ) : null}
      </div>

      {error ? <p className="mt-3 text-sm text-muted">{error}</p> : null}
      {!closed.length && !Object.keys(shockQuery).length ? (
        <p className="mt-3 text-sm text-muted">Pick a chokepoint to close, or a shock.</p>
      ) : null}
      {out ? (
        <>
          <p className="mt-3 text-xs text-faint">
            Starting from Brent ${out.result.base_brent_usd.toFixed(2)}
            {out.base_brent_date ? ` (EIA, ${out.base_brent_date}; today's price already includes the current disruption)` : ""}. Ranges are the 10th to 90th percentiles of 2,000 draws across the cited ranges.
          </p>
          {actual !== null && price ? (
            <p className="mt-2 rounded-control bg-surface-2 px-3 py-2 text-sm text-text" role="status">
              What happened: Brent averaged ${r.brent} ({fmt(actual, "%")} on February). The engine predicted {fmt(price.p10, "%")} to {fmt(price.p90, "%")}:{" "}
              <strong>{actual >= price.p10 && actual <= price.p90 ? "inside the range" : "outside the range"}</strong>.
            </p>
          ) : null}
          {(["World", "India and Kerala", "US and Tennessee"] as const).map((place) => (
            <section key={place} className="mt-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-faint">{place}</h3>
              <ol>
                {out.result.steps
                  .filter((s) => s.place === place)
                  .map((s) => (
                    <Stage key={`${s.stage}-${s.node}-${s.label}`} step={s} cite={cite} />
                  ))}
              </ol>
            </section>
          ))}
          <OnePlace
            places={out.places}
            value={place}
            onChange={(v) => {
              setPlace(v);
              setGroup("");
            }}
            group={group}
            onGroup={setGroup}
            p={out.place ?? null}
          />
          {out.ranking ? <Ranked r={out.ranking} /> : null}
          {out.everywhere ? <Everywhere e={out.everywhere} /> : null}
          {out.companies ? <Companies c={out.companies} /> : null}
          {out.energy ? <Energy e={out.energy} /> : null}
          {out.lng ? <Lng l={out.lng} /> : null}
          <div className="mt-2 border-t border-border pt-2">
            <p className="text-xs font-semibold uppercase tracking-wider text-faint">Assumptions</p>
            <ul className="mt-1 list-disc pl-5 text-xs text-muted">
              {out.result.assumptions.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
            <p className="mt-2 text-xs font-semibold uppercase tracking-wider text-faint">Sources</p>
            <ol className="mt-1 list-decimal pl-5 text-xs text-muted">
              {evidence.map((e) => (
                <li key={e.id}>
                  <a href={e.url} target="_blank" rel="noreferrer" className="text-accent underline underline-offset-2">
                    {e.title}
                  </a>{" "}
                  ({e.publisher}){e.last_check_ok === false ? " — quote not found at last check" : ""}
                </li>
              ))}
            </ol>
          </div>
        </>
      ) : null}
    </Panel>
  );
}
