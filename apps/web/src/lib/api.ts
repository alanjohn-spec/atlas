// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import createClient, { type Middleware } from "openapi-fetch";
import type { components, paths } from "./api-schema";

export type Schemas = components["schemas"];

/** Echo the CSRF cookie on state-changing requests (signed double-submit, ADR-0006). */
const csrf: Middleware = {
  onRequest({ request }) {
    if (!["GET", "HEAD"].includes(request.method)) {
      const token = document.cookie.match(/(?:^|; )atlas_csrf=([^;]+)/)?.[1];
      if (token) request.headers.set("x-csrf-token", decodeURIComponent(token));
    }
    return request;
  },
};

export const api = createClient<paths>({ baseUrl: "" });
api.use(csrf);

export type ApiError = { error: { code: string; message: string; request_id: string | null } };

/** The plain-language message from our one error shape, or a generic one. */
export function messageOf(error: unknown): string {
  const e = error as Partial<ApiError> | undefined;
  return e?.error?.message ?? "Something went wrong. Please try again.";
}
