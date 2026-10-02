// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useEffect } from "react";
import { isTyping } from "./shortcuts";

/** j / k move focus between elements marked data-row inside the container; Enter follows
 * the focused link natively. Keyboard-first tables (BRIEF v2). */
export function useRowNavigation(container: React.RefObject<HTMLElement | null>): void {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.metaKey || e.ctrlKey || e.altKey || isTyping(e) || (e.key !== "j" && e.key !== "k")) return;
      const rows = Array.from(container.current?.querySelectorAll<HTMLElement>("[data-row]") ?? []);
      if (!rows.length) return;
      e.preventDefault();
      const at = rows.indexOf(document.activeElement as HTMLElement);
      const next = at < 0 ? 0 : Math.min(rows.length - 1, Math.max(0, at + (e.key === "j" ? 1 : -1)));
      rows[next].focus();
      rows[next].scrollIntoView({ block: "nearest" });
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [container]);
}
