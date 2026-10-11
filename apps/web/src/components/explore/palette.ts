// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
/** Map colours, read from CSS tokens so light and dark themes stay in step.
 * Facility types are categorical here; when the time slider arrives (Slice 5) colour moves
 * to the change (blue/orange) and the type moves to the symbol shape. */
export type MapPalette = {
  water: string;
  land: string;
  border: string;
  stateBorder: string;
  text: string;
  halo: string;
  types: Record<string, string>;
  /** Gas pipelines: the LNG terminals' hue, so the gas network reads as one family. */
  gasPipeline: string;
  route: string;
};

function token(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export function readPalette(): MapPalette {
  const dark = getComputedStyle(document.documentElement).colorScheme === "dark";
  return {
    water: dark ? "#070a0e" : "#e6ebf2",
    land: dark ? "#161b24" : token("--surface") || "#ffffff",
    border: token("--border-control") || "#8a837d",
    stateBorder: token("--border-strong") || "#d6d3d1",
    text: token("--text") || "#1c1917",
    halo: token("--surface") || "#ffffff",
    route: token("--accent") || (dark ? "#8b9cff" : "#4338ca"),
    gasPipeline: dark ? "#fdba74" : "#ea580c",
    types: dark
      ? { refinery: "#e879f9", lng_terminal: "#fb923c", port: "#22d3ee", storage_hub: "#a3e635", pipeline: "#a8a29e", chokepoint: "#fde047", oil_gas_field: "#34d399" }
      : { refinery: "#a21caf", lng_terminal: "#c2410c", port: "#0e7490", storage_hub: "#4d7c0f", pipeline: "#78716c", chokepoint: "#eab308", oil_gas_field: "#047857" },
  };
}
