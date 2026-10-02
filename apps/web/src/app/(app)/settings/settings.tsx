// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useCan, useMe } from "@/components/me-context";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, messageOf } from "@/lib/api";

export function Settings() {
  const me = useMe();
  const can = useCan();
  const router = useRouter();
  const org = me.organization;
  const [name, setName] = useState(org.name);
  const [autoJoin, setAutoJoin] = useState(org.auto_join_domain);
  const [status, setStatus] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const owner = can("org:manage");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const { error } = await api.PATCH("/api/v1/organizations/current", { body: { name, auto_join_domain: autoJoin } });
    if (error) return setStatus({ tone: "error", text: messageOf(error) });
    setStatus({ tone: "success", text: "Saved." });
    router.refresh();
  }

  return (
    <>
      <PageHeader question="Settings" subtitle="Your profile and this organization." />
      <div className="grid max-w-3xl gap-6">
        <Panel title="Profile">
          <dl className="grid gap-2 text-base sm:grid-cols-[140px_1fr]">
            <dt className="text-muted">Name</dt>
            <dd>{me.user.name || "Not provided"}</dd>
            <dt className="text-muted">Email</dt>
            <dd>{me.user.email}</dd>
          </dl>
          <p className="mt-3 text-sm text-faint">These come from your Google account. ATLAS stores only your name, email and picture.</p>
        </Panel>
        <Panel title="Organization">
          {owner ? (
            <form onSubmit={save} className="space-y-4">
              <div>
                <Label htmlFor="org-name">Name</Label>
                <Input id="org-name" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
              </div>
              {org.primary_domain ? (
                <label className="flex items-start gap-2 text-base">
                  <input type="checkbox" className="mt-1" checked={autoJoin} onChange={(e) => setAutoJoin(e.target.checked)} />
                  <span>
                    Let anyone who signs in with an <strong>@{org.primary_domain}</strong> address join as an analyst
                    <span className="block text-sm text-muted">Off by default. When off, people join only by invitation.</span>
                  </span>
                </label>
              ) : null}
              <Button type="submit" variant="primary">Save</Button>
              {status ? <Alert tone={status.tone}>{status.text}</Alert> : null}
            </form>
          ) : (
            <p className="text-base text-muted">{org.name}. Only an owner can change organization settings.</p>
          )}
        </Panel>
      </div>
    </>
  );
}
