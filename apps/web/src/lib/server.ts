// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import "server-only";

import { cookies } from "next/headers";
import type { components } from "./api-schema";

export type Me = components["schemas"]["MeOut"];
export type Providers = components["schemas"]["Providers"];

const API_ORIGIN = process.env.ATLAS_API_ORIGIN ?? "http://localhost:8100";

async function serverGet<T>(path: string): Promise<{ status: number; data: T | null }> {
  const jar = await cookies();
  const response = await fetch(`${API_ORIGIN}${path}`, {
    headers: { cookie: jar.toString() },
    cache: "no-store",
  });
  return { status: response.status, data: response.ok ? ((await response.json()) as T) : null };
}

/** The signed-in person, or null when there is no valid session. */
export async function getMe(): Promise<Me | null> {
  const { data } = await serverGet<Me>("/api/v1/me");
  return data;
}

export async function getProviders(): Promise<Providers> {
  const { data } = await serverGet<Providers>("/api/v1/auth/providers");
  return data ?? { google: false, dev: false };
}
