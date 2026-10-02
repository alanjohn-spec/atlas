// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { GraphChart } from "echarts/charts";
import { TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useMemo, useRef } from "react";
import type { Schemas } from "@/lib/api";

echarts.use([GraphChart, TooltipComponent, CanvasRenderer]);

type Graph = Schemas["ImpactGraph"];

function token(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** The neighbourhood of one factor: what may drive it (left) and what it may affect (right),
 * two steps each way. Solid arrows are documented, dashed ones hypotheses. A ring marks a factor
 * where ATLAS flagged something in the last 90 days. Click a factor to recentre. */
export function EgoGraph({ graph, center, onSelect }: { graph: Graph; center: string; onSelect: (id: string) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const select = useRef(onSelect);
  useEffect(() => {
    select.current = onSelect;
  }, [onSelect]);

  const layout = useMemo(() => {
    const column = new Map<string, number>([[center, 0]]);
    const walk = (sign: 1 | -1) => {
      let frontier = [center];
      for (let step = 1; step <= 2; step++) {
        const next: string[] = [];
        for (const id of frontier) {
          for (const e of graph.edges) {
            const [from, to] = sign === 1 ? [e.from_node, e.to_node] : [e.to_node, e.from_node];
            if (from === id && !column.has(to)) {
              column.set(to, sign * step);
              next.push(to);
            }
          }
        }
        frontier = next;
      }
    };
    walk(1);
    walk(-1);
    const byColumn = new Map<number, string[]>();
    for (const [id, c] of column) byColumn.set(c, [...(byColumn.get(c) ?? []), id]);
    const pos = new Map<string, [number, number]>();
    for (const [c, ids] of byColumn) {
      ids.sort();
      ids.forEach((id, i) => pos.set(id, [c * 260, (i - (ids.length - 1) / 2) * 64]));
    }
    const edges = graph.edges.filter((e) => pos.has(e.from_node) && pos.has(e.to_node) && column.get(e.to_node)! - column.get(e.from_node)! === 1);
    const tallest = Math.max(...[...byColumn.values()].map((ids) => ids.length));
    return { pos, edges, height: Math.min(520, Math.max(200, tallest * 64 + 80)) };
  }, [graph, center]);

  useEffect(() => {
    if (!el.current) return;
    const chart = echarts.init(el.current, undefined, { renderer: "canvas" });
    const nodes = new Map(graph.nodes.map((n) => [n.id, n]));
    const draw = () => {
      const text = token("--text");
      const muted = token("--text-muted");
      chart.setOption(
        {
          animation: false,
          tooltip: {
            backgroundColor: token("--surface"),
            borderColor: token("--border"),
            textStyle: { color: text, fontSize: 12 },
            extraCssText: "max-width: 360px; white-space: normal;",
            formatter: (p: { dataType: string; data: { tip?: string } }) => p.data.tip ?? "",
          },
          series: [
            {
              type: "graph",
              layout: "none",
              roam: true,
              edgeSymbol: ["none", "arrow"],
              edgeSymbolSize: 8,
              label: { show: true, position: "bottom", color: text, fontSize: 11, width: 150, overflow: "break" },
              data: [...layout.pos].map(([id, [x, y]]) => {
                const n = nodes.get(id);
                const flagged = Boolean(n?.latest_signal);
                const isCenter = id === center;
                return {
                  id,
                  name: n?.name ?? id,
                  x,
                  y,
                  symbolSize: isCenter ? 22 : 14,
                  itemStyle: {
                    color: isCenter ? token("--accent") : n && n.series_ids.length ? token("--mark-line") : token("--surface-2"),
                    borderColor: flagged ? token("--warn") : token("--border-strong"),
                    borderWidth: flagged ? 3 : 1,
                  },
                  tip: `<b>${n?.name ?? id}</b><br/>${n?.series_ids.length ? `${n.series_ids.length} series in ATLAS` : "No data in ATLAS yet"}${
                    n?.latest_signal ? `<br/>Flagged: ${n.latest_signal.headline}` : ""
                  }`,
                };
              }),
              links: layout.edges.map((e) => ({
                source: e.from_node,
                target: e.to_node,
                lineStyle: {
                  color: muted,
                  width: e.strength === "strong" ? 2 : 1.2,
                  type: e.relationship_class === "CAUSAL_HYPOTHESIS" ? "dashed" : "solid",
                  curveness: 0.08,
                },
                tip: `${e.sentence}<br/><span style="opacity:.75">${e.direction_text}; ${e.timing_text}</span>`,
              })),
            },
          ],
        },
        true,
      );
    };
    draw();
    chart.on("click", (p) => {
      const data = p.data as { id?: string } | undefined;
      if (p.dataType === "node" && data?.id) select.current(data.id);
    });
    const resize = new ResizeObserver(() => chart.resize());
    resize.observe(el.current);
    const theme = new MutationObserver(draw);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      resize.disconnect();
      theme.disconnect();
      chart.dispose();
    };
  }, [graph, center, layout]);

  return <div ref={el} style={{ height: layout.height }} className="w-full" role="img" aria-label="Factors that may drive, and may be affected by, the selected factor. The same information is listed below." />;
}
