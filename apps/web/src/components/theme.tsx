// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useSyncExternalStore } from "react";

/** Dark is the default (BRIEF v2); Light and System are the viewer's choice. */
export type ThemeChoice = "dark" | "light" | "system";
const KEY = "atlas-theme";
const listeners = new Set<() => void>();

function read(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "system" ? v : "dark";
  } catch {
    return "dark";
  }
}

function apply(choice: ThemeChoice): void {
  const light = choice === "light" || (choice === "system" && window.matchMedia("(prefers-color-scheme: light)").matches);
  document.documentElement.dataset.theme = light ? "light" : "dark";
}

export function setTheme(choice: ThemeChoice): void {
  try {
    localStorage.setItem(KEY, choice);
  } catch {
    /* storage blocked: the choice applies to this page view only */
  }
  apply(choice);
  listeners.forEach((l) => l());
}

export function useTheme(): ThemeChoice {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      const media = window.matchMedia("(prefers-color-scheme: light)");
      const onChange = () => {
        if (read() === "system") apply("system");
        cb();
      };
      media.addEventListener("change", onChange);
      return () => {
        listeners.delete(cb);
        media.removeEventListener("change", onChange);
      };
    },
    read,
    () => "dark",
  );
}
