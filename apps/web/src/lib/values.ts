// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
/** Numbers always with units (Part 2), matching the server's wording. */
export function formatValue(value: number, unitSymbol: string): string {
  const magnitude = Math.abs(value);
  if (unitSymbol === "%") return `${value.toLocaleString("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 })}%`;
  const digits = magnitude >= 1000 ? 0 : magnitude >= 100 ? 1 : magnitude >= 1 ? 2 : 3;
  const text = value.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits });
  if (unitSymbol.startsWith("$")) return `$${text}${unitSymbol.slice(1)}`;
  return `${text} ${unitSymbol}`;
}

export const CADENCE: Record<string, string> = { daily: "Daily", weekly: "Weekly", monthly: "Monthly" };
