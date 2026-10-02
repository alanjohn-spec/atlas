// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { createContext, useContext } from "react";
import type { Me } from "@/lib/server";

const MeContext = createContext<Me | null>(null);
export const MeProvider = MeContext.Provider;

export function useMe(): Me {
  const me = useContext(MeContext);
  if (!me) throw new Error("useMe() outside the signed-in app");
  return me;
}

export function useCan(): (permission: Me["permissions"][number]) => boolean {
  const me = useMe();
  return (permission) => me.permissions.includes(permission);
}
