// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Plus, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { CompareChart, type CompareLine } from "@/components/charts/compare-chart";
import { ResourceView } from "@/components/resource-view";
import { Badge, DemoBadge } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { Segmented } from "@/components/ui/segmented";
import { api, type Schemas } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

type Summary = Schemas["SeriesSummary"];
type Range = "1y" | "3y" | "5y" | "10y" | "max";

const MAX = 6; // the validated palette has six slots
const SLOT_FALLBACK = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#9085e9"];
const RANGES: readonly { value: Range; label: string }[] = [
  { value: "1y", label: "1Y" },
  { value: "3y", label: "3Y" },
  { value: "5y", label: "5Y" },
  { value: "10y", label: "10Y" },
  { value: "max", label: "Max" },
];

/** Starting points, matched by series name; a preset shows only when at least two of its series
 * exist for this account (licences and plans differ). */
const PRESETS: { label: string; names: RegExp[] }[] = [
  { label: "Crude benchmarks", names: [/^WTI crude oil spot, Cushing/, /^Brent crude oil spot \(EIA\)/, /Indian (crude )?basket/i] },
  { label: "Oil and gas", names: [/^WTI crude oil spot, Cushing/, /^Henry Hub natural gas spot \(EIA\)/] },
  { label: "Precious metals", names: [/^Gold,/, /^Silver,/, /^Platinum,/] },
  { label: "Oil, copper, gold", names: [/^Brent crude, monthly/, /^Copper,/, /^Gold,/] },
];

/** `ids=uuid~slot,…`: the slot (colour) travels with the series, so removing one line never
 * repaints the others, and a shared link shows the same colours. */
function parse(raw: string | null): { id: string; slot: number }[] {
  const out: { id: string; slot: number }[] = [];
  for (const part of (raw ?? "").split(",").filter(Boolean)) {
    const [id, s] = part.split("~");
    const used = new Set(out.map((o) => o.slot));
    let slot = Number(s);
    if (!Number.isInteger(slot) || slot < 1 || slot > MAX || used.has(slot)) slot = [1, 2, 3, 4, 5, 6].find((k) => !used.has(k)) ?? 0;
    if (slot && !out.some((o) => o.id === id)) out.push({ id, slot });
  }
  return out.slice(0, MAX);
}

function fromDate(range: Range): string | undefined {
  if (range === "max") return undefined;
  const d = new Date();
  d.setFullYear(d.getFullYear() - Number(range.slice(0, -1)));
  return d.toISOString().slice(0, 10);
}

export function CompareView() {
  const series = useResource(() => api.GET("/api/v1/series"));
  return <ResourceView resource={series} rows={8}>{(e) => <Body all={e.data} />}</ResourceView>;
}

function Body({ all }: { all: Summary[] }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const chosen = parse(params.get("ids"));
  const range = (RANGES.some((r) => r.value === params.get("range")) ? params.get("range") : "5y") as Range;
  const byId = useMemo(() => Object.fromEntries(all.map((s) => [s.id, s])), [all]);

  const go = (next: { id: string; slot: number }[], nextRange: Range = range) => {
    const q = new URLSearchParams();
    if (next.length) q.set("ids", next.map((c) => `${c.id}~${c.slot}`).join(","));
    q.set("range", nextRange);
    router.replace(`${pathname}?${q.toString()}`, { scroll: false });
  };
  const add = (id: string) => {
    if (chosen.length >= MAX || chosen.some((c) => c.id === id)) return;
    const used = new Set(chosen.map((c) => c.slot));
    go([...chosen, { id, slot: [1, 2, 3, 4, 5, 6].find((k) => !used.has(k))! }]);
  };
  const remove = (id: string) => go(chosen.filter((c) => c.id !== id));

  const presets = PRESETS.map((p) => ({
    label: p.label,
    ids: p.names
      .map((re) => all.filter((s) => re.test(s.name)).sort((a, b) => Number(a.is_demo) - Number(b.is_demo))[0])
      .filter((s): s is Summary => Boolean(s))
      .map((s) => s.id),
  })).filter((p) => p.ids.length >= 2);

  return (
    <>
      <PageHeader
        question="How have these moved against each other?"
        subtitle="Up to six series on one chart, each set to 100 at a common start, so different units compare as change since then."
        controls={<Segmented label="Period" options={RANGES} value={range} onChange={(r) => go(chosen, r)} />}
      />
      <div className="grid gap-5 lg:grid-cols-[300px_minmax(0,1fr)]">
        <div className="order-2 min-w-0 lg:order-1">
          <Picker all={all} chosen={chosen.map((c) => c.id)} onAdd={add} />
        </div>
        <div className="order-1 min-w-0 space-y-5 lg:order-2">
          <div className="flex flex-wrap items-center gap-2">
            {chosen.map((c) => (
              <span key={c.id} className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-border bg-surface py-0.5 pl-2 pr-1 text-sm text-text">
                <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: `var(--series-${c.slot}, ${SLOT_FALLBACK[c.slot - 1]})` }} />
                <span className="truncate">{byId[c.id]?.name ?? "Unavailable series"}</span>
                <button type="button" onClick={() => remove(c.id)} aria-label={`Remove ${byId[c.id]?.name ?? "series"}`} className="rounded-full p-0.5 text-muted hover:bg-surface-2 hover:text-text">
                  <X size={12} aria-hidden />
                </button>
              </span>
            ))}
            {presets.length ? <span className="text-xs text-faint">{chosen.length ? "Or start from:" : "Start from:"}</span> : null}
            {presets.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => go(p.ids.map((id, i) => ({ id, slot: i + 1 })))}
                className="rounded-full border border-dashed border-border-control px-2.5 py-0.5 text-sm text-muted hover:border-accent hover:text-accent"
              >
                {p.label}
              </button>
            ))}
          </div>
          {chosen.length ? (
            <Result key={`${chosen.map((c) => c.id).join(",")}|${range}`} chosen={chosen} from={fromDate(range)} />
          ) : (
            <EmptyState title="Pick two or more series" className="py-10">
              Choose series on the left, or start from one of the sets above.
            </EmptyState>
          )}
        </div>
      </div>
    </>
  );
}

function Picker({ all, chosen, onAdd }: { all: Summary[]; chosen: string[]; onAdd: (id: string) => void }) {
  const [q, setQ] = useState("");
  const full = chosen.length >= MAX;
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = all.filter((s) => words.every((w) => `${s.name} ${s.metric_name} ${s.entity_name}`.toLowerCase().includes(w)));
  const groups = new Map<string, Summary[]>();
  for (const s of shown) groups.set(s.metric_name, [...(groups.get(s.metric_name) ?? []), s]);
  return (
    <Panel title="Series" aside={<span className="text-xs text-faint">{chosen.length} of {MAX}</span>}>
      <Input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search, e.g. gold, diesel, India" aria-label="Search series" />
      <div className="mt-3 max-h-72 overflow-y-auto pr-1 lg:max-h-[28rem]">
        {[...groups.entries()].map(([metric, items]) => (
          <div key={metric} className="mb-3">
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wider text-faint">{metric}</h3>
            <ul>
              {items.map((s) => {
                const picked = chosen.includes(s.id);
                return (
                  <li key={s.id}>
                    <button
                      type="button"
                      disabled={picked || full}
                      onClick={() => onAdd(s.id)}
                      title={full && !picked ? `Up to ${MAX} series` : undefined}
                      className="flex w-full items-center gap-2 rounded-control px-2 py-1 text-left text-sm text-muted hover:bg-surface-2 hover:text-text disabled:cursor-default disabled:opacity-50 disabled:hover:bg-transparent"
                    >
                      <Plus size={12} aria-hidden className={picked ? "invisible" : ""} />
                      <span className="min-w-0 flex-1 truncate">{s.name}</span>
                      {s.is_demo ? <DemoBadge /> : null}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
        {!shown.length ? <p className="text-sm text-faint">No series match “{q}”.</p> : null}
      </div>
    </Panel>
  );
}

function Result({ chosen, from }: { chosen: { id: string; slot: number }[]; from: string | undefined }) {
  const [picked, setScale] = useState<"linear" | "log" | null>(null);
  const data = useResource(() => api.GET("/api/v1/compare", { params: { query: { ids: chosen.map((c) => c.id), from } } }));
  return (
    <ResourceView resource={data} rows={6}>
      {(e) => {
        const d = e.data;
        const slot = Object.fromEntries(chosen.map((c) => [c.id, c.slot]));
        const ok = d.series.filter((s) => s.status === "ok");
        const lines: CompareLine[] = ok.map((s) => ({
          id: s.series.id,
          name: s.series.name,
          slot: `--series-${slot[s.series.id] ?? 1}`,
          unit: s.series.unit,
          points: s.points.map((p) => [p.period, p.index, p.value] as [string, number, number]),
        }));
        const skipped = d.series.filter((s) => s.status !== "ok");
        // Open on a log scale when one series swings so far (3x up or to a third) that a linear
        // axis would flatten the others; the choice is the reader's after that.
        const indices = ok.flatMap((s) => s.points.map((p) => p.index));
        const wide = indices.length > 0 && (Math.max(...indices) > 300 || Math.min(...indices) < 100 / 3);
        const scale = picked ?? (wide ? "log" : "linear");
        return (
          <div className="space-y-5">
            <Panel
              title={d.start ? `Change since ${formatDate(d.start)}` : "Comparison"}
              aside={
                <Segmented
                  label="Scale"
                  options={[
                    { value: "linear", label: "Linear" },
                    { value: "log", label: "Log" },
                  ]}
                  value={scale}
                  onChange={setScale}
                />
              }
            >
              {lines.length ? <CompareChart lines={lines} baseLabel={d.start ? formatDate(d.start) : "start"} log={scale === "log"} /> : null}
              {wide && picked === null ? <p className="mt-2 text-xs text-faint">Shown on a log scale because one series moved far enough to flatten the others on a linear one; equal distances are equal percentage moves.</p> : null}
              {skipped.map((s) => (
                <p key={s.series.id} className="mt-2 text-sm text-warn">
                  {s.series.name} is not shown: {s.reason}
                </p>
              ))}
              <p className="mt-2 text-xs text-faint">{d.basis}</p>
              {e.meta.is_demo ? <p className="mt-1 text-xs text-faint">Includes DEMO data, which is illustrative only.</p> : null}
            </Panel>
            <Panel title="Values">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <caption className="sr-only">Start, latest and change for each series</caption>
                  <thead>
                    <tr className="border-b border-border text-left text-xs uppercase tracking-wider text-faint">
                      <th scope="col" className="py-1.5 pr-3 font-semibold">Series</th>
                      <th scope="col" className="py-1.5 pr-3 font-semibold">Start (= 100)</th>
                      <th scope="col" className="py-1.5 pr-3 font-semibold">Latest</th>
                      <th scope="col" className="py-1.5 text-right font-semibold">Change</th>
                    </tr>
                  </thead>
                  <tbody>
                    {ok.map((s) => (
                      <tr key={s.series.id} className="border-b border-border last:border-0">
                        <th scope="row" className="py-2 pr-3 text-left font-normal">
                          <span className="flex items-center gap-2">
                            <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: `var(--series-${slot[s.series.id] ?? 1}, ${SLOT_FALLBACK[(slot[s.series.id] ?? 1) - 1]})` }} />
                            <Link href={`/series/${s.series.id}`} className="text-text underline-offset-2 hover:underline">{s.series.name}</Link>
                            {s.series.is_demo ? <DemoBadge /> : null}
                          </span>
                        </th>
                        <td className="num py-2 pr-3 text-muted">
                          {num(s.base_value!)} {s.series.unit}
                          <span className="block text-xs text-faint">{formatDate(s.base_period!)}</span>
                        </td>
                        <td className="num py-2 pr-3 text-muted">
                          {num(s.last_value!)} {s.series.unit}
                          <span className="block text-xs text-faint">{formatDate(s.last_period!)}</span>
                        </td>
                        <td className="num py-2 text-right text-text">
                          {s.change_pct! >= 0 ? "+" : "−"}
                          {Math.abs(s.change_pct!).toFixed(1)}%
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-xs text-faint">
                {e.meta.sources.map((src) => src.attribution).join("; ")}.
                {d.series.some((s) => s.series.frequency !== d.series[0].series.frequency) ? (
                  <> Cadences differ: monthly averages are smoother than daily prices, so short swings show only on the daily lines.</>
                ) : null}
              </p>
              {ok.length < 2 ? <Badge className="mt-2">Add another series to compare</Badge> : null}
            </Panel>
          </div>
        );
      }}
    </ResourceView>
  );
}

const num = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: Math.abs(v) >= 100 ? 1 : 2 });
