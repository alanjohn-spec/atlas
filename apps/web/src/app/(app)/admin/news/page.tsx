// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useState } from "react";
import { ResourceView } from "@/components/resource-view";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { api, messageOf, type Schemas } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

type NewsAlert = Schemas["AlertOut"];
type NewsWatch = Schemas["WatchOut"];

const STATUS: Record<NewsAlert["status"], { label: string; tone: "neutral" | "ok" | "idle" }> = {
  pending: { label: "Waiting for you", tone: "neutral" },
  confirmed: { label: "Confirmed as an event", tone: "ok" },
  dismissed: { label: "Dismissed", tone: "idle" },
};

/** Plan E18: GDELT news watches. A spike is only an alert; the operator decides if it is an event. */
export default function NewsWatchesPage() {
  const view = useResource(() => api.GET("/api/v1/admin/news-watches"));
  return (
    <>
      <PageHeader
        question="Is something happening at a chokepoint or oil port?"
        subtitle="Daily news mentions of conflict near each watched place, from the GDELT Project. A spike waits here until you confirm it as a map event or dismiss it."
      />
      <ResourceView resource={view} rows={6}>
        {(data, reload) => (
          <div className="space-y-6">
            <p className="text-sm text-muted">
              {data.method} Counted to {data.counted_to ? formatDate(data.counted_to) : "no day yet (run atlas news sync)"}.
            </p>
            <section aria-labelledby="alerts-title">
              <h2 id="alerts-title" className="mb-2 text-xs font-semibold uppercase tracking-wider text-faint">Spikes</h2>
              {data.alerts.length ? (
                <div className="space-y-3">
                  {data.alerts.map((a) => (
                    <Spike key={a.id} a={a} onDone={reload} />
                  ))}
                </div>
              ) : (
                <p className="text-sm text-muted">No spikes in the days counted.</p>
              )}
            </section>
            <section aria-labelledby="watches-title">
              <h2 id="watches-title" className="mb-2 text-xs font-semibold uppercase tracking-wider text-faint">Watches</h2>
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border text-left text-xs text-faint">
                    <th className="py-1.5 pr-3 font-medium">Place</th>
                    <th className="py-1.5 pr-3 text-right font-medium">Radius</th>
                    <th className="py-1.5 pr-3 text-right font-medium">Latest day</th>
                    <th className="py-1.5 font-medium">Mentions per 1,000 of all news, last {data.watches[0]?.days.length ?? 0} days</th>
                  </tr>
                </thead>
                <tbody>
                  {data.watches.map((w) => (
                    <WatchRow key={w.key} w={w} />
                  ))}
                </tbody>
              </table>
            </section>
          </div>
        )}
      </ResourceView>
    </>
  );
}

function against(a: NewsAlert): string {
  if (a.normal_mentions < 1) return "against almost none normally";
  return `${a.ratio.toFixed(1)}× the normal ${Math.round(a.normal_mentions)}`;
}

function host(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function Spike({ a, onDone }: { a: NewsAlert; onDone: () => void }) {
  const [title, setTitle] = useState(a.title ?? "");
  const [note, setNote] = useState(a.note ?? "");
  const [problem, setProblem] = useState<string | null>(null);
  const decide = async (decision: "confirmed" | "dismissed") => {
    const { error } = await api.POST("/api/v1/admin/news-alerts/{alert_id}/decision", {
      params: { path: { alert_id: a.id } },
      body: { decision, title: title.trim() || null, note: note.trim() || null },
    });
    if (error) setProblem(messageOf(error));
    else onDone();
  };
  const status = STATUS[a.status];
  return (
    <div className="rounded-panel border border-border bg-surface p-4 text-base">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-text">{a.watch_name}</span>
        <Badge tone={status.tone}>{status.label}</Badge>
        {a.status === "confirmed" && !a.event_id ? <span className="text-xs text-faint">becomes an event at the next worker run or atlas news sync</span> : null}
      </div>
      <p className="mt-1 text-sm text-muted">
        From {formatDate(a.starts_on)}
        {a.ended_on ? ` to ${formatDate(a.ended_on)}` : ", still going"}. At the peak ({formatDate(a.peak_on)}):{" "}
        <span className="num text-text">{Math.round(a.recent_mentions)}</span> mentions a day, {against(a)}.
      </p>
      {a.urls.length ? (
        <ul className="mt-2 space-y-0.5 text-sm">
          {a.urls.slice(0, 5).map((u) => (
            <li key={u} className="truncate">
              <a href={u} target="_blank" rel="noreferrer noopener" className="text-accent hover:underline">
                {host(u)}
              </a>{" "}
              <span className="text-xs text-faint">{u.replace(/^https?:\/\/[^/]+/, "").slice(0, 90)}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {a.status === "pending" ? (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <input
            aria-label="Event title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder={`Title (default: Conflict reported around ${a.watch_name})`}
            className="h-8 min-w-[260px] flex-1 rounded-control border border-border-control bg-surface px-2 text-sm"
          />
          <input
            aria-label="Note"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Why (for example: misplaced story, Florida not Russia)"
            className="h-8 min-w-[260px] flex-1 rounded-control border border-border-control bg-surface px-2 text-sm"
          />
          <Button size="sm" onClick={() => decide("confirmed")}>Confirm as event</Button>
          <Button size="sm" variant="secondary" onClick={() => decide("dismissed")}>Dismiss</Button>
        </div>
      ) : a.title || a.note ? (
        <p className="mt-1 text-sm text-faint">
          {a.title ? `Title: ${a.title}. ` : ""}
          {a.note ? `Note: ${a.note}` : ""}
        </p>
      ) : null}
      {problem ? <div className="mt-2"><Alert tone="error">{problem}</Alert></div> : null}
    </div>
  );
}

/** One series of daily shares: thin bars from the baseline, a native tooltip on each day. */
function WatchRow({ w }: { w: NewsWatch }) {
  const last = w.days.at(-1);
  const max = Math.max(...w.days.map((d) => d.share_pm), 0.001);
  const bar = 4;
  const gap = 2;
  const height = 28;
  return (
    <tr className="border-b border-border/60">
      <td className="py-1.5 pr-3 text-text">{w.name}</td>
      <td className="num py-1.5 pr-3 text-right text-muted">{w.radius_km} km</td>
      <td className="num py-1.5 pr-3 text-right text-muted">{last ? `${last.mentions} (${last.share_pm.toFixed(2)})` : "–"}</td>
      <td className="py-1.5">
        {w.days.length ? (
          <svg width={w.days.length * (bar + gap)} height={height} role="img" aria-label={`${w.name}: daily share of news mentions`}>
            {w.days.map((d, i) => {
              const h = Math.max(1, (d.share_pm / max) * height);
              return (
                <rect key={d.day} x={i * (bar + gap)} y={height - h} width={bar} height={h} rx={1} className="fill-accent">
                  <title>{`${formatDate(d.day)}: ${d.mentions} mentions, ${d.share_pm.toFixed(2)} per 1,000`}</title>
                </rect>
              );
            })}
          </svg>
        ) : (
          <span className="text-xs text-faint">not counted yet</span>
        )}
      </td>
    </tr>
  );
}
