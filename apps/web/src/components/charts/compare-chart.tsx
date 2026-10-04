// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { LineChart } from "echarts/charts";
import { GridComponent, MarkLineComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { LabelLayout } from "echarts/features";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

echarts.use([LineChart, GridComponent, TooltipComponent, MarkLineComponent, LabelLayout, CanvasRenderer]);

function token(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export type CompareLine = {
  id: string;
  name: string;
  /** CSS custom property of the series slot, e.g. "--series-1" (the colour follows the series). */
  slot: string;
  unit: string;
  /** [period, index (start = 100), stored value] */
  points: [string, number, number][];
};

// The validated slots (tokens.css), used only if the stylesheet has not loaded the tokens, so a
// stale or blocked stylesheet can never leave the lines without a colour.
const FALLBACK: Record<string, string> = {
  "--series-1": "#3987e5",
  "--series-2": "#d95926",
  "--series-3": "#199e70",
  "--series-4": "#c98500",
  "--series-5": "#d55181",
  "--series-6": "#9085e9",
};

const n = (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: Math.abs(v) >= 100 ? 1 : 2 });

/** Several series on ONE axis, each rebased to 100 at a common start (ADR-0003: never two
 * y-axes). Thin lines, a reference line at 100, a name at the end of each line, and a crosshair
 * tooltip with each series' index and its stored value in its own unit. */
export function CompareChart({ lines, baseLabel, log = false, mode = "pct" }: {
  lines: CompareLine[];
  baseLabel: string;
  log?: boolean;
  /** "pct": axis and tooltip read as % change since the start (index 120 = +20%). */
  mode?: "pct" | "index";
}) {
  const shown = (v: number) => (mode === "pct" ? `${v >= 100 ? "+" : "−"}${Math.abs(v - 100).toFixed(Math.abs(v - 100) >= 100 ? 0 : 1)}%` : n(v));
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!el.current) return;
    const chart = echarts.init(el.current, undefined, { renderer: "canvas" });
    const draw = () => {
      const text = token("--text-muted");
      const grid = token("--mark-grid");
      const narrow = (el.current?.clientWidth ?? 800) < 640;
      const colors = Object.fromEntries(lines.map((l) => [l.id, token(l.slot) || FALLBACK[l.slot] || "#3987e5"]));
      chart.setOption(
        {
          animation: false,
          grid: { left: 8, right: narrow ? 16 : 150, top: 28, bottom: 8, containLabel: true },
          tooltip: {
            trigger: "axis",
            axisPointer: { type: "line", lineStyle: { color: token("--border-strong") } },
            backgroundColor: token("--surface"),
            borderColor: token("--border"),
            textStyle: { color: token("--text"), fontSize: 12 },
            // Each series' latest value on or before the hovered day, so monthly averages stay in
            // the tooltip between their points (the date shown says which value it is).
            formatter: (items: unknown) => {
              const first = (items as { axisValue: number }[])[0];
              if (!first) return "";
              const day = new Date(first.axisValue).toISOString().slice(0, 10);
              const rows = lines
                .map((l) => {
                  let hit: [string, number, number] | undefined;
                  let lo = 0;
                  let hi = l.points.length - 1;
                  while (lo <= hi) {
                    const mid = (lo + hi) >> 1;
                    if (l.points[mid][0] <= day) {
                      hit = l.points[mid];
                      lo = mid + 1;
                    } else hi = mid - 1;
                  }
                  return hit ? { l, p: hit } : null;
                })
                .filter((r): r is { l: CompareLine; p: [string, number, number] } => r !== null)
                .sort((a, b) => b.p[1] - a.p[1]);
              const dot = (c: string) => `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${c};margin-right:6px"></span>`;
              return (
                `<div style="margin-bottom:4px;color:${text}">${day}</div>` +
                rows
                  .map(
                    ({ l, p }) =>
                      `<div style="display:flex;gap:12px;justify-content:space-between"><span>${dot(colors[l.id])}${l.name}</span><span style="font-variant-numeric:tabular-nums"><b>${shown(p[1])}</b> <span style="color:${text}">· ${n(p[2])} ${l.unit}${p[0] !== day ? ` (${p[0]})` : ""}</span></span></div>`,
                  )
                  .join("")
              );
            },
          },
          xAxis: {
            type: "time",
            axisLine: { lineStyle: { color: grid } },
            axisLabel: { color: text, fontSize: 11, hideOverlap: true },
            splitLine: { show: false },
          },
          yAxis: {
            // Log: equal distances are equal percentage moves, so one spiking series does not
            // flatten the rest. The axis title says which scale is on.
            type: log ? "log" : "value",
            logBase: 10,
            scale: true,
            // A log axis otherwise snaps to whole powers of ten (10 to 10,000), wasting height.
            ...(log ? { min: (v: { min: number }) => v.min * 0.9, max: (v: { max: number }) => v.max * 1.1 } : {}),
            name: `${mode === "pct" ? `% change since ${baseLabel}` : `Index (${baseLabel} = 100)`}${log ? ", log scale" : ""}`,
            nameTextStyle: { color: text, fontSize: 11, align: "left" },
            axisLabel: { color: text, fontSize: 11, formatter: (v: number) => shown(v), showMinLabel: !log, showMaxLabel: !log },
            splitLine: { lineStyle: { color: grid } },
          },
          labelLayout: { moveOverlap: "shiftY" },
          series: lines.map((l, i) => ({
            id: l.id,
            type: "line",
            name: l.name,
            data: l.points,
            encode: { x: 0, y: 1 },
            showSymbol: false,
            lineStyle: { width: 2, color: colors[l.id] },
            itemStyle: { color: colors[l.id] },
            emphasis: { focus: "series" },
            endLabel: {
              show: !narrow,
              color: token("--text"),
              fontSize: 11,
              width: 140,
              overflow: "truncate",
              formatter: () => l.name,
            },
            markLine:
              i === 0
                ? {
                    silent: true,
                    symbol: "none",
                    lineStyle: { color: token("--border-strong"), type: "dashed", width: 1 },
                    label: { show: false },
                    data: [{ yAxis: 100 }],
                  }
                : undefined,
          })),
        },
        true,
      );
    };
    draw();
    const resize = new ResizeObserver(() => {
      chart.resize();
      draw();
    });
    resize.observe(el.current);
    const theme = new MutationObserver(draw);
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    media.addEventListener("change", draw);
    return () => {
      resize.disconnect();
      theme.disconnect();
      media.removeEventListener("change", draw);
      chart.dispose();
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps -- `shown` follows `mode`
  }, [lines, baseLabel, log, mode]);
  return (
    <div
      ref={el}
      className="w-full"
      // Height inline, not from a utility class: the canvas must never collapse to zero.
      style={{ height: 384 }}
      role="img"
      aria-label={`${lines.length} series rebased to 100 at ${baseLabel}: ${lines.map((l) => l.name).join(", ")}. The table below lists the values.`}
    />
  );
}
