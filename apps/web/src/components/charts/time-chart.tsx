// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { LineChart } from "echarts/charts";
import { GridComponent, MarkAreaComponent, MarkPointComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

echarts.use([LineChart, GridComponent, TooltipComponent, MarkAreaComponent, MarkPointComponent, CanvasRenderer]);

function token(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export type Band = { low: number; high: number; label: string };

/** One series over time (ADR-0003): thin line, recessive grid, crosshair tooltip, an optional
 * "normal range" band and the flagged period marked and labelled. One axis, always. */
export function TimeChart({ points, highlight, band, unit, label, format, onPick }: {
  points: [string, number][];
  highlight: { date: string; direction: string; text: string } | null;
  band: Band | null;
  unit: string;
  label: string;
  format: (v: number) => string;
  /** Called with the period under the pointer when the chart is clicked (opens its trail). */
  onPick?: (period: string) => void;
}) {
  const el = useRef<HTMLDivElement>(null);
  const pick = useRef(onPick);
  useEffect(() => {
    pick.current = onPick;
  }, [onPick]);
  useEffect(() => {
    if (!el.current) return;
    const chart = echarts.init(el.current, undefined, { renderer: "canvas" });
    const draw = () => {
      const text = token("--text-muted");
      const grid = token("--mark-grid");
      const line = token("--mark-line");
      const mark = highlight?.direction === "down" ? token("--mark-down") : token("--mark-up");
      chart.setOption(
        {
          animation: false,
          grid: { left: 8, right: 24, top: 32, bottom: 8, containLabel: true },
          tooltip: {
            trigger: "axis",
            axisPointer: { type: "line", lineStyle: { color: token("--border-strong") } },
            backgroundColor: token("--surface"),
            borderColor: token("--border"),
            textStyle: { color: token("--text"), fontSize: 12 },
            valueFormatter: (v: unknown) => (typeof v === "number" ? format(v) : String(v)),
          },
          xAxis: {
            type: "time",
            axisLine: { lineStyle: { color: grid } },
            axisLabel: { color: text, fontSize: 11, hideOverlap: true },
            splitLine: { show: false },
          },
          yAxis: {
            type: "value",
            scale: true,
            name: unit,
            nameTextStyle: { color: text, fontSize: 11, align: "left" },
            // The axis title carries the unit; tick labels are plain numbers.
            axisLabel: { color: text, fontSize: 11, formatter: (v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 2 }) },
            splitLine: { lineStyle: { color: grid } },
          },
          series: [
            {
              type: "line",
              name: label,
              data: points,
              showSymbol: false,
              lineStyle: { width: 2, color: line },
              itemStyle: { color: line },
              markArea: band
                ? { silent: true, itemStyle: { color: token("--mark-band") }, label: { show: true, position: "insideTopLeft", color: text, fontSize: 11, formatter: band.label },
                    data: [[{ yAxis: band.low }, { yAxis: band.high }]] }
                : undefined,
              markPoint: highlight
                ? { symbol: "circle", symbolSize: 12, itemStyle: { color: mark, borderColor: token("--surface"), borderWidth: 2 },
                    label: { show: true, position: "top", color: token("--text"), fontSize: 11, formatter: highlight.text },
                    data: [{ coord: [highlight.date, points.find((p) => p[0] === highlight.date)?.[1] ?? 0] }] }
                : undefined,
            },
          ],
        },
        true,
      );
    };
    draw();
    // Click anywhere on the plot: the nearest period in time opens its source trail.
    chart.getZr().on("click", (e: { offsetX: number; offsetY: number }) => {
      if (!pick.current || !points.length) return;
      const [x] = chart.convertFromPixel({ seriesIndex: 0 }, [e.offsetX, e.offsetY]) as number[];
      let best = points[0][0];
      let gap = Infinity;
      for (const [d] of points) {
        const g = Math.abs(new Date(d).getTime() - x);
        if (g < gap) {
          gap = g;
          best = d;
        }
      }
      pick.current(best);
    });
    const resize = new ResizeObserver(() => chart.resize());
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
  }, [points, highlight, band, unit, label, format]);
  return (
    <div
      ref={el}
      className={`h-72 w-full ${onPick ? "cursor-pointer" : ""}`}
      role="img"
      aria-label={`${label}: ${points.length} values${onPick ? ". Click a point to see where its value comes from." : ""}`}
    />
  );
}
