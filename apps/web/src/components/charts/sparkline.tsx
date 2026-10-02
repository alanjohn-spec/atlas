// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
/** A single-series sparkline (no legend: the card title names it). The last point is the
 * signal's period, marked in the direction colour and paired with an arrow in the card. */
export function Sparkline({ values, direction, label }: { values: number[]; direction: string; label: string }) {
  if (values.length < 2) return null;
  const w = 120;
  const h = 32;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const x = (i: number) => 2 + (i / (values.length - 1)) * (w - 6);
  const y = (v: number) => h - 3 - ((v - min) / span) * (h - 6);
  const path = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const last = values.length - 1;
  const mark = direction === "down" ? "var(--mark-down)" : direction === "up" ? "var(--mark-up)" : "var(--mark-line)";
  return (
    <svg viewBox={`0 0 ${w} ${h}`} width={w} height={h} role="img" aria-label={label} className="shrink-0">
      <path d={path} fill="none" stroke="var(--mark-line)" strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" opacity={0.75} />
      <circle cx={x(last)} cy={y(values[last])} r={3.5} fill={mark} stroke="var(--surface)" strokeWidth={1.5} />
    </svg>
  );
}
