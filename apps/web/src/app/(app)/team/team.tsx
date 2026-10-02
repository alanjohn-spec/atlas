// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { useState } from "react";
import { useCan, useMe } from "@/components/me-context";
import { ResourceView } from "@/components/resource-view";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, messageOf, type Schemas } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

type Role = Schemas["Role"];
const ROLES: { value: Role; label: string; hint: string }[] = [
  { value: "viewer", label: "Viewer", hint: "reads everything, changes nothing" },
  { value: "analyst", label: "Analyst", hint: "also asks questions, exports, keeps watchlists" },
  { value: "admin", label: "Admin", hint: "also manages people and API keys" },
  { value: "owner", label: "Owner", hint: "also renames or closes the organization" },
];

export function Team() {
  const me = useMe();
  const can = useCan();
  const members = useResource(() => api.GET("/api/v1/organizations/current/members"));
  const manage = can("members:manage");

  return (
    <>
      <PageHeader question="Who is in this organization?" subtitle={`${me.organization.name} · your role: ${me.role}`} />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
        <Panel title="Members">
          <ResourceView resource={members}>
            {(rows, reload) => <MemberTable rows={rows} manage={manage} reload={reload} />}
          </ResourceView>
        </Panel>
        {can("invitations:manage") ? <Invitations /> : (
          <Panel title="Invitations">
            <p className="text-base text-muted">Ask an admin or owner of {me.organization.name} to invite people.</p>
          </Panel>
        )}
      </div>
    </>
  );
}

function MemberTable({ rows, manage, reload }: { rows: Schemas["MemberOut"][]; manage: boolean; reload: () => void }) {
  const me = useMe();
  const [error, setError] = useState<string | null>(null);

  async function changeRole(userId: string, role: Role) {
    setError(null);
    const { error: err } = await api.PATCH("/api/v1/organizations/current/members/{user_id}", {
      params: { path: { user_id: userId } },
      body: { role },
    });
    if (err) setError(messageOf(err));
    reload();
  }

  async function remove(userId: string, email: string) {
    if (!window.confirm(`Remove ${email} from ${me.organization.name}?`)) return;
    setError(null);
    const { error: err } = await api.DELETE("/api/v1/organizations/current/members/{user_id}", {
      params: { path: { user_id: userId } },
    });
    if (err) setError(messageOf(err));
    reload();
  }

  return (
    <div className="space-y-3">
      {error ? <Alert tone="error">{error}</Alert> : null}
      <table className="w-full text-base">
        <thead>
          <tr className="text-left text-sm text-faint">
            <th className="pb-2 font-medium">Person</th>
            <th className="pb-2 font-medium">Role</th>
            <th className="hidden pb-2 font-medium sm:table-cell">Joined</th>
            {manage ? <th className="pb-2" aria-label="Actions" /> : null}
          </tr>
        </thead>
        <tbody>
          {rows.map((m) => (
            <tr key={m.user_id} className="border-t border-border">
              <td className="py-2.5 pr-3">
                <div className="font-medium text-text">{m.name || m.email}{m.user_id === me.user.id ? <span className="ml-1 text-faint">(you)</span> : null}</div>
                {m.name ? <div className="text-sm text-muted">{m.email}</div> : null}
              </td>
              <td className="py-2.5 pr-3">
                {manage ? (
                  <Select aria-label={`Role for ${m.email}`} value={m.role} onChange={(e) => changeRole(m.user_id, e.target.value as Role)} className="h-8 w-32">
                    {ROLES.filter((r) => r.value !== "owner" || me.role === "owner" || m.role === "owner").map((r) => (
                      <option key={r.value} value={r.value}>{r.label}</option>
                    ))}
                  </Select>
                ) : (
                  <span className="capitalize text-muted">{m.role}</span>
                )}
              </td>
              <td className="hidden py-2.5 pr-3 text-muted sm:table-cell">{formatDate(m.joined_at)}</td>
              {manage ? (
                <td className="py-2.5 text-right">
                  <Button size="sm" variant="quiet" onClick={() => remove(m.user_id, m.email)}>Remove</Button>
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="space-y-0.5 pt-2 text-sm text-faint">
        {ROLES.map((r) => (
          <li key={r.value}><span className="font-medium text-muted">{r.label}</span>: {r.hint}</li>
        ))}
      </ul>
    </div>
  );
}

function Invitations() {
  const invitations = useResource(() => api.GET("/api/v1/organizations/current/invitations"));
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<"admin" | "analyst" | "viewer">("analyst");
  const [status, setStatus] = useState<{ tone: "error" | "success"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  async function invite(e: React.FormEvent, reload: () => void) {
    e.preventDefault();
    setBusy(true);
    const { error } = await api.POST("/api/v1/organizations/current/invitations", { body: { email, role } });
    setBusy(false);
    if (error) return setStatus({ tone: "error", text: messageOf(error) });
    setStatus({ tone: "success", text: `Invited ${email}. They join when they sign in with that address.` });
    setEmail("");
    reload();
  }

  async function revoke(id: string, reload: () => void) {
    const { error } = await api.DELETE("/api/v1/organizations/current/invitations/{invitation_id}", {
      params: { path: { invitation_id: id } },
    });
    if (error) setStatus({ tone: "error", text: messageOf(error) });
    reload();
  }

  return (
    <Panel title="Invitations">
      <ResourceView resource={invitations} rows={2}>
        {(rows, reload) => (
          <div className="space-y-4">
            <form onSubmit={(e) => invite(e, reload)} className="space-y-3">
              <div>
                <Label htmlFor="invite-email">Email</Label>
                <Input id="invite-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="colleague@company.com" />
              </div>
              <div>
                <Label htmlFor="invite-role">Role</Label>
                <Select id="invite-role" value={role} onChange={(e) => setRole(e.target.value as typeof role)}>
                  <option value="viewer">Viewer</option>
                  <option value="analyst">Analyst</option>
                  <option value="admin">Admin</option>
                </Select>
              </div>
              <Button type="submit" variant="primary" disabled={busy}>Send invitation</Button>
            </form>
            {status ? <Alert tone={status.tone}>{status.text}</Alert> : null}
            <div>
              <h3 className="mb-2 text-sm font-medium text-faint">Pending</h3>
              {rows.length === 0 ? (
                <p className="text-base text-muted">No pending invitations.</p>
              ) : (
                <ul className="divide-y divide-border">
                  {rows.map((i) => (
                    <li key={i.id} className="flex items-center justify-between gap-2 py-2">
                      <div className="min-w-0">
                        <div className="truncate text-base text-text">{i.email}</div>
                        <div className="text-sm text-muted"><span className="capitalize">{i.role}</span> · expires {formatDate(i.expires_at)}</div>
                      </div>
                      <Button size="sm" variant="quiet" onClick={() => revoke(i.id, reload)}>Revoke</Button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        )}
      </ResourceView>
    </Panel>
  );
}
