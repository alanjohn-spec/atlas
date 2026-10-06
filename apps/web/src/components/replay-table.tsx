// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ResourceView } from "@/components/resource-view";
import { Panel } from "@/components/ui/panel";
import { api } from "@/lib/api";
import { useResource } from "@/lib/use-resource";

const pct = (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;
const VERDICT: Record<string, string> = {
  inside: "Inside the range",
  "inside, within normal movement": "Inside, within normal movement",
  above: "Above the range",
  below: "Below the range",
  "not replayed": "Not replayed",
  "no price data": "No price data",
};

/** How the engine did on past events: predicted Brent range against what happened. */
export function ReplayTable() {
  const data = useResource(() => api.GET("/api/v1/impact/replays"));
  return (
    <Panel title="How the engine did on past events">
      <ResourceView resource={data} rows={4}>
        {(rows) => (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-wider text-faint">
                  <th className="py-1 pr-3 font-semibold">Event</th>
                  <th className="py-1 pr-3 font-semibold">Brent, actual</th>
                  <th className="py-1 pr-3 font-semibold">Engine, 10th-90th</th>
                  <th className="py-1 font-semibold">Result and why</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border align-top">
                {rows.map((r) => (
                  <tr key={r.replay.id}>
                    <td className="py-2 pr-3">
                      <span className="text-text">{r.replay.name}</span>
                      <span className="block text-xs text-muted">{r.replay.input_note}</span>
                    </td>
                    <td className="num py-2 pr-3 text-text">
                      {r.actual_pct === null ? "—" : pct(r.actual_pct)}
                      {r.brent_before !== null && r.brent_after !== null ? (
                        <span className="block text-xs text-muted">${r.brent_before.toFixed(0)} → ${r.brent_after.toFixed(0)}</span>
                      ) : null}
                    </td>
                    <td className="num py-2 pr-3 text-text">
                      {r.predicted ? `${pct(r.predicted.p10)} to ${pct(r.predicted.p90)}` : "—"}
                      {r.normal_move_pct !== null ? <span className="block text-xs text-muted">normal move ±{r.normal_move_pct.toFixed(1)}%</span> : null}
                    </td>
                    <td className="py-2">
                      <span className="font-medium text-text">{VERDICT[r.verdict] ?? r.verdict}</span>
                      <span className="block text-xs text-muted">{r.replay.reading}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mt-2 text-xs text-faint">
              Each replay feeds the engine the observed physical input and OPEC&apos;s spare capacity that month (EIA), and compares its range with EIA&apos;s Brent spot price over the event. Other news moves prices too, so a result just outside the range but within Brent&apos;s normal move over the same horizon (the median in the two years before) is marked as such. Misses are kept: they show what the engine does not model.
            </p>
          </div>
        )}
      </ResourceView>
    </Panel>
  );
}
