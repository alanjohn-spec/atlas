// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Copy, KeyRound } from "lucide-react";
import { useState } from "react";
import { useCan } from "@/components/me-context";
import { ResourceView } from "@/components/resource-view";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input, Label } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, messageOf } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

export function ApiAccess() {
  const can = useCan();
  const keys = useResource(() => api.GET("/api/v1/api-keys"));
  const plan = useResource(() => api.GET("/api/v1/entitlements"));
  const [name, setName] = useState("");
  const [secret, setSecret] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  if (!can("api_keys:manage")) {
    return (
      <>
        <PageHeader question="How do I reach ATLAS from code?" />
        <EmptyState icon={<KeyRound size={18} />} title="Only admins manage API keys">
          Ask an admin or owner of your organization to create a key for you.
        </EmptyState>
      </>
    );
  }

  async function create(e: React.FormEvent, reload: () => void) {
    e.preventDefault();
    setError(null);
    const { data, error: err } = await api.POST("/api/v1/api-keys", { body: { name, scopes: ["read"] } });
    if (err || !data) return setError(messageOf(err));
    setSecret(data.secret);
    setCopied(false);
    setName("");
    reload();
  }

  async function revoke(id: string, label: string, reload: () => void) {
    if (!window.confirm(`Revoke "${label}"? Anything using it stops working immediately.`)) return;
    const { error: err } = await api.DELETE("/api/v1/api-keys/{key_id}", { params: { path: { key_id: id } } });
    if (err) setError(messageOf(err));
    reload();
  }

  const included = plan.state === "ready" ? plan.data.entitlements.api_access : null;

  return (
    <>
      <PageHeader
        question="How do I reach ATLAS from code?"
        subtitle="Organization API keys for the REST API (and MCP, when it opens). Keys see the same data, provenance and licences as the app."
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <Panel title="Keys">
          <ResourceView resource={keys}>
            {(rows, reload) =>
              rows.length === 0 ? (
                <p className="text-base text-muted">No keys yet.</p>
              ) : (
                <ul className="divide-y divide-border">
                  {rows.map((k) => (
                    <li key={k.id} className="flex items-center justify-between gap-3 py-2.5">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-text">{k.name}</span>
                          {k.revoked_at ? <Badge tone="idle">Revoked</Badge> : <Badge tone="ok">Active</Badge>}
                        </div>
                        <div className="text-sm text-muted">
                          <code>{k.prefix}…</code> · created {formatDate(k.created_at)} ·{" "}
                          {k.last_used_at ? `last used ${formatDateTime(k.last_used_at)}` : "never used"}
                        </div>
                      </div>
                      {k.revoked_at ? null : (
                        <Button size="sm" variant="quiet" onClick={() => revoke(k.id, k.name, reload)}>Revoke</Button>
                      )}
                    </li>
                  ))}
                </ul>
              )
            }
          </ResourceView>
        </Panel>
        <Panel title="Create a key">
          {included === false ? (
            <p className="text-base text-muted">
              Your plan does not include API access. API keys are part of the Team and Enterprise plans.
            </p>
          ) : (
            <ResourceView resource={keys} rows={1}>
              {(_, reload) => (
                <form onSubmit={(e) => create(e, reload)} className="space-y-3">
                  <div>
                    <Label htmlFor="key-name">Name</Label>
                    <Input id="key-name" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Research notebook" />
                  </div>
                  <Button type="submit" variant="primary">Create key</Button>
                </form>
              )}
            </ResourceView>
          )}
          {error ? <div className="mt-3"><Alert tone="error">{error}</Alert></div> : null}
          {secret ? (
            <div className="mt-4 space-y-2 rounded-control border border-border-control p-3">
              <p className="text-sm font-medium text-text">Copy this key now. It will not be shown again.</p>
              <code className="block break-all rounded bg-surface-2 p-2 text-sm">{secret}</code>
              <Button size="sm" onClick={() => navigator.clipboard.writeText(secret).then(() => setCopied(true))}>
                <Copy size={14} aria-hidden /> {copied ? "Copied" : "Copy key"}
              </Button>
            </div>
          ) : null}
        </Panel>
      </div>
    </>
  );
}
