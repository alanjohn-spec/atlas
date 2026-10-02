// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/field";
import { api, messageOf } from "@/lib/api";

/** Local development only: the API registers this route only when ATLAS_ENV=local. */
export function DevSignIn() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const { data, error: err } = await api.POST("/api/v1/auth/dev-login", { body: { email, name: "" } });
    setBusy(false);
    if (err || !data) return setError(messageOf(err));
    router.replace(data.redirect);
    router.refresh();
  }

  return (
    <form onSubmit={submit} className="rounded-panel border border-dashed border-border-strong p-4">
      <p className="mb-3 text-sm font-medium text-warn">Local development sign-in. Not available in production.</p>
      <Label htmlFor="dev-email">Email</Label>
      <div className="flex gap-2">
        <Input id="dev-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@company.com" autoComplete="email" />
        <Button type="submit" disabled={busy}>Sign in</Button>
      </div>
      {error ? <p role="alert" className="mt-2 text-sm text-bad">{error}</p> : null}
    </form>
  );
}
