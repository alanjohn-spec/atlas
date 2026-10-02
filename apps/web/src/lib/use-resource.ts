// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useCallback, useEffect, useState } from "react";
import { messageOf } from "./api";

export type Resource<T> =
  | { state: "loading" }
  | { state: "error"; message: string; retry: () => void }
  | { state: "ready"; data: T; reload: () => void };

/** Load once, expose loading / error-with-retry / ready states (every screen designs all three). */
export function useResource<T>(load: () => Promise<{ data?: T; error?: unknown }>): Resource<T> {
  const [result, setResult] = useState<{ data?: T; error?: unknown } | null>(null);
  const [nonce, setNonce] = useState(0);
  const reload = useCallback(() => setNonce((n) => n + 1), []);

  useEffect(() => {
    let live = true;
    load().then(
      (r) => live && setResult(r),
      (e: unknown) => live && setResult({ error: e }),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `load` is a stable inline loader; nonce drives reloads
  }, [nonce]);

  if (result === null) return { state: "loading" };
  if (result.error !== undefined || result.data === undefined) {
    return {
      state: "error",
      message: messageOf(result.error),
      retry: () => {
        setResult(null);
        reload();
      },
    };
  }
  return { state: "ready", data: result.data, reload };
}
