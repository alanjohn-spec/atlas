// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Bell, Eye, Plus, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { ResourceView } from "@/components/resource-view";
import { Alert } from "@/components/ui/alert";
import { Badge, DemoBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, messageOf, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

type Watchlist = Schemas["WatchlistOut"];

const EMAIL: Record<string, string> = {
  awaiting_email_service: "email waiting for an email service",
  sent: "emailed",
  failed: "email failed",
  not_requested: "in-app only",
};

/** "What should I monitor?" — watchlists, their alerts, and the inbox. */
export function WatchlistsView() {
  const lists = useResource(() => api.GET("/api/v1/watchlists"));
  const [problem, setProblem] = useState<string | null>(null);
  const create = async () => {
    const { error } = await api.POST("/api/v1/watchlists", { body: { name: "New watchlist" } });
    if (error) setProblem(messageOf(error));
    else if (lists.state === "ready") lists.reload();
  };
  return (
    <>
      <PageHeader
        question="What should I monitor?"
        subtitle="Watch series and places. Alerts fire on new information only, once each, and always appear in the inbox."
        controls={<Button onClick={create}><Plus size={14} aria-hidden /> New watchlist</Button>}
      />
      {problem ? <div className="mb-4"><Alert tone="error">{problem}</Alert></div> : null}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <ResourceView resource={lists} rows={5}>
          {(data, reload) =>
            data.length ? (
              <div className="space-y-5">
                {data.map((w) => (
                  <WatchlistCard key={w.id} w={w} onChange={reload} onProblem={setProblem} />
                ))}
              </div>
            ) : (
              <EmptyState icon={<Eye size={18} />} title="You are not watching anything yet">
                Use Watch on any series, place or signal, or create a watchlist here. Then add an alert to hear about unusual moves.
              </EmptyState>
            )
          }
        </ResourceView>
        <Inbox />
      </div>
    </>
  );
}

function WatchlistCard({ w, onChange, onProblem }: { w: Watchlist; onChange: () => void; onProblem: (m: string) => void }) {
  const [name, setName] = useState(w.name);
  const call = async (p: Promise<{ error?: unknown }>) => {
    const { error } = await p;
    if (error) onProblem(messageOf(error));
    else onChange();
  };
  return (
    <Panel
      title={w.name}
      aside={
        <button type="button" aria-label={`Delete ${w.name}`} className="text-faint hover:text-text"
          onClick={() => void call(api.DELETE("/api/v1/watchlists/{watchlist_id}", { params: { path: { watchlist_id: w.id } } }))}>
          <Trash2 size={14} aria-hidden />
        </button>
      }
    >
      <form
        className="mb-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void call(api.PATCH("/api/v1/watchlists/{watchlist_id}", { params: { path: { watchlist_id: w.id } }, body: { name } }));
        }}
      >
        <input aria-label="Watchlist name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120}
          className="h-8 flex-1 rounded-control border border-border-control bg-surface px-2 text-sm" />
        {name !== w.name ? <Button size="sm" type="submit">Rename</Button> : null}
      </form>
      {w.items.length ? (
        <table className="w-full text-sm">
          <tbody>
            {w.items.map((i) => (
              <tr key={i.id} className="border-t border-border first:border-t-0">
                <td className="py-1.5 pr-3">
                  <Link className="text-text underline-offset-2 hover:underline" href={i.item_type === "series" ? `/series/${i.target_id}` : `/entities/${i.target_id}`}>{i.label}</Link>{" "}
                  {i.is_demo ? <DemoBadge /> : null}
                  <span className="block text-xs text-faint">{i.item_type === "series" ? i.detail : `${i.detail ?? "Place"}: everything in it`}</span>
                </td>
                <td className="num py-1.5 text-right text-text">{i.latest_value != null ? `${i.latest_value.toLocaleString("en-US", { maximumFractionDigits: 2 })} ${i.unit ?? ""}` : ""}</td>
                <td className="num py-1.5 pl-3 text-faint">{i.latest_period ?? ""}</td>
                <td className="py-1.5 pl-2 text-right">
                  <button type="button" aria-label={`Stop watching ${i.label}`} className="text-faint hover:text-text"
                    onClick={() => void call(api.DELETE("/api/v1/watchlists/{watchlist_id}/items/{item_id}", { params: { path: { watchlist_id: w.id, item_id: i.id } } }))}>
                    <X size={14} aria-hidden />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="text-sm text-muted">Empty. Use Watch on a series, place or signal to add it.</p>
      )}
      <div className="mt-4 border-t border-border pt-3">
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-faint">Alerts</h3>
        {w.rules.length ? (
          <ul className="mb-3 space-y-1.5 text-sm">
            {w.rules.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-2">
                <span className="text-text">{r.name}</span>
                <span className="text-muted">
                  {r.kind === "signal"
                    ? `a ${r.min_severity === "high" ? "High" : "Notable or High"} signal on anything here`
                    : `${w.items.find((i) => i.target_id === r.series_id)?.label ?? "series"} ${r.comparison} ${r.threshold}`}
                </span>
                <Badge tone={r.active ? "ok" : "idle"}>{r.active ? "On" : "Paused"}</Badge>
                <button type="button" className="text-xs text-accent"
                  onClick={() => void call(api.PATCH("/api/v1/alert-rules/{rule_id}", { params: { path: { rule_id: r.id } }, body: { active: !r.active } }))}>
                  {r.active ? "Pause" : "Resume"}
                </button>
                <button type="button" className="text-xs text-faint hover:text-text"
                  onClick={() => void call(api.DELETE("/api/v1/alert-rules/{rule_id}", { params: { path: { rule_id: r.id } } }))}>
                  Delete
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        <NewRule w={w} onDone={onChange} onProblem={onProblem} />
      </div>
    </Panel>
  );
}

function NewRule({ w, onDone, onProblem }: { w: Watchlist; onDone: () => void; onProblem: (m: string) => void }) {
  const series = w.items.filter((i) => i.item_type === "series");
  const [kind, setKind] = useState<"signal" | "threshold">("signal");
  const [severity, setSeverity] = useState<"notable" | "high">("notable");
  const [seriesId, setSeriesId] = useState(series[0]?.target_id ?? "");
  const [comparison, setComparison] = useState<"above" | "below">("above");
  const [threshold, setThreshold] = useState("");
  const [email, setEmail] = useState(true);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const label = series.find((s) => s.target_id === seriesId)?.label ?? "series";
    const body =
      kind === "signal"
        ? { name: severity === "high" ? "High signals" : "Unusual moves", kind, min_severity: severity, email }
        : { name: `${label} ${comparison} ${threshold}`, kind, min_severity: null, series_id: seriesId, comparison, threshold: Number(threshold), email };
    const { error } = await api.POST("/api/v1/watchlists/{watchlist_id}/rules", { params: { path: { watchlist_id: w.id } }, body });
    if (error) onProblem(messageOf(error));
    else onDone();
  };
  const field = "h-8 rounded-control border border-border-control bg-surface px-2 text-sm";
  return (
    <form onSubmit={submit} className="flex flex-wrap items-center gap-2 text-sm">
      <label className="sr-only" htmlFor={`kind-${w.id}`}>Alert type</label>
      <select id={`kind-${w.id}`} value={kind} onChange={(e) => setKind(e.target.value as "signal" | "threshold")} className={field}>
        <option value="signal">When something is flagged</option>
        <option value="threshold" disabled={!series.length}>When a value crosses a level</option>
      </select>
      {kind === "signal" ? (
        <select aria-label="Minimum severity" value={severity} onChange={(e) => setSeverity(e.target.value as "notable" | "high")} className={field}>
          <option value="notable">Notable or High</option>
          <option value="high">High only</option>
        </select>
      ) : (
        <>
          <select aria-label="Series" value={seriesId} onChange={(e) => setSeriesId(e.target.value)} className={`${field} max-w-[220px]`}>
            {series.map((s) => <option key={s.target_id} value={s.target_id}>{s.label}</option>)}
          </select>
          <select aria-label="Above or below" value={comparison} onChange={(e) => setComparison(e.target.value as "above" | "below")} className={field}>
            <option value="above">above</option>
            <option value="below">below</option>
          </select>
          <input aria-label="Level" inputMode="decimal" value={threshold} onChange={(e) => setThreshold(e.target.value)} className={`${field} w-24`} placeholder="level" required />
        </>
      )}
      <label className="inline-flex items-center gap-1 text-muted">
        <input type="checkbox" checked={email} onChange={(e) => setEmail(e.target.checked)} /> Email me
      </label>
      <Button size="sm" type="submit"><Bell size={13} aria-hidden /> Add alert</Button>
    </form>
  );
}

function Inbox() {
  const items = useResource(() => api.GET("/api/v1/notifications", { params: { query: { limit: 30 } } }));
  const read = async (id: string) => {
    await api.POST("/api/v1/notifications/{notification_id}/read", { params: { path: { notification_id: id } } });
    if (items.state === "ready") items.reload();
  };
  return (
    <Panel title="Inbox">
      <ResourceView resource={items} rows={4}>
        {(data) =>
          data.length ? (
            <ul className="divide-y divide-border">
              {data.map((n) => (
                <li key={n.id} className="py-2 first:pt-0">
                  <div className="flex items-start justify-between gap-2">
                    <Link href={n.link ?? "#"} onClick={() => void read(n.id)} className={`text-sm ${n.read_at ? "text-muted" : "font-medium text-text"} underline-offset-2 hover:underline`}>
                      {n.title}
                    </Link>
                    {n.is_demo ? <DemoBadge /> : null}
                  </div>
                  <p className="text-xs text-faint">{n.rule_name} · {formatDateTime(n.created_at)} · {EMAIL[n.email_status] ?? n.email_status}</p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">No alerts yet. They appear here as soon as a rule fires.</p>
          )
        }
      </ResourceView>
      <p className="mt-3 text-xs text-faint">Email delivery starts once an email service is configured; every alert always appears here.</p>
    </Panel>
  );
}
