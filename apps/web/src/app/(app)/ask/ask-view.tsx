// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Bookmark, BookmarkCheck, ChevronDown, Loader2, Send } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ResourceView } from "@/components/resource-view";
import { Alert } from "@/components/ui/alert";
import { Badge, DemoBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { api, messageOf, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";

type Investigation = Schemas["Investigation"];
type ToolLog = Schemas["ToolCallLog"];

const SUGGESTED = [
  "What changed in India this month?",
  "Why are India LPG imports low?",
  "What does US crude stocks affect?",
  "What moves with WTI?",
  "What is the latest Henry Hub price?",
];

const TOOL_LABEL: Record<string, string> = {
  search_series: "Found the series",
  search_entities: "Looked up the place",
  query_observations: "Read the latest values",
  calculate_change: "Calculated the change",
  calculate_anomaly: "Checked whether it is unusual",
  find_related_series: "Looked for historical relationships",
  find_causal_paths: "Followed curated cause-and-effect links",
  find_nearby_entities: "Searched nearby",
  find_events: "Checked events",
  get_signals: "Read what changed",
  get_source: "Read the source and licence",
};

/** Ask (Part 7): answers built only from ATLAS tools, every number cited, saved for later. */
export function AskView() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const openId = params.get("id");
  const [question, setQuestion] = useState("");
  const [stages, setStages] = useState<string[]>([]);
  const [tools, setTools] = useState<ToolLog[]>([]);
  const [result, setResult] = useState<Investigation | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState(0);

  useEffect(() => {
    if (!openId) return;
    let live = true;
    api.GET("/api/v1/investigations/{investigation_id}", { params: { path: { investigation_id: openId } } }).then(({ data }) => {
      if (live && data) {
        setResult(data);
        setQuestion(data.question);
      }
    });
    return () => {
      live = false;
    };
  }, [openId]);

  const ask = async (q: string) => {
    if (q.trim().length < 3 || busy) return;
    setBusy(true);
    setProblem(null);
    setResult(null);
    setStages([]);
    setTools([]);
    const token = document.cookie.match(/(?:^|; )atlas_csrf=([^;]+)/)?.[1];
    try {
      const response = await fetch("/api/v1/ask/stream", {
        method: "POST",
        headers: { "content-type": "application/json", ...(token ? { "x-csrf-token": decodeURIComponent(token) } : {}) },
        body: JSON.stringify({ question: q }),
      });
      if (!response.ok || !response.body) {
        setProblem(messageOf(await response.json().catch(() => null)));
        return;
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let cut;
        while ((cut = buffer.indexOf("\n\n")) >= 0) {
          const block = buffer.slice(0, cut);
          buffer = buffer.slice(cut + 2);
          const type = /^event: (.+)$/m.exec(block)?.[1];
          const data = /^data: (.+)$/m.exec(block)?.[1];
          if (!type || !data) continue;
          const payload = JSON.parse(data);
          if (type === "stage") setStages((s) => [...s, payload.stage]);
          else if (type === "tool") setTools((t) => [...t, payload.tool]);
          else if (type === "answer") {
            setResult(payload.investigation);
            setHistory((h) => h + 1);
            router.replace(`${pathname}?id=${payload.investigation.id}`, { scroll: false });
          } else if (type === "error") setProblem(payload.message);
        }
      }
    } catch {
      setProblem("The answer could not be completed. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader question="Ask ATLAS" subtitle="Answers come only from ATLAS data. Every number is cited and checked against its source; nothing is invented." />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="space-y-5">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void ask(question);
            }}
            className="flex gap-2"
          >
            <input
              aria-label="Your question"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              maxLength={1000}
              placeholder="For example: Why are India LPG imports low?"
              className="h-10 flex-1 rounded-control border border-border-control bg-surface px-3 text-base text-text placeholder:text-faint"
            />
            <Button type="submit" disabled={busy || question.trim().length < 3}>
              {busy ? <Loader2 size={14} className="animate-spin" aria-hidden /> : <Send size={14} aria-hidden />} Ask
            </Button>
          </form>
          {!result && !busy ? (
            <div className="flex flex-wrap gap-2">
              {SUGGESTED.map((s) => (
                <button key={s} type="button" onClick={() => { setQuestion(s); void ask(s); }}
                  className="rounded-full border border-border px-3 py-1 text-sm text-muted hover:bg-surface-2 hover:text-text">
                  {s}
                </button>
              ))}
            </div>
          ) : null}
          {problem ? <Alert tone="error">{problem}</Alert> : null}
          {busy ? <Progress stages={stages} tools={tools} /> : null}
          {result ? <AnswerView inv={result} onSaved={() => setHistory((h) => h + 1)} /> : null}
        </div>
        <History key={history} activeId={result?.id ?? null} />
      </div>
    </>
  );
}

function Progress({ stages, tools }: { stages: string[]; tools: ToolLog[] }) {
  return (
    <Panel title="Working">
      <ul className="space-y-1 text-sm" aria-live="polite">
        {stages.map((s, i) => (
          <li key={`${s}-${i}`} className="text-muted">{s[0].toUpperCase() + s.slice(1)}…</li>
        ))}
        {tools.map((t, i) => (
          <li key={`${t.tool}-${i}`} className="pl-3 text-faint">
            {TOOL_LABEL[t.tool] ?? t.tool}: {t.found ? `${t.found} found` : t.note ?? "nothing found"}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function AnswerView({ inv, onSaved }: { inv: Investigation; onSaved: () => void }) {
  const [how, setHow] = useState(false);
  const [saved, setSaved] = useState(inv.saved);
  const byId = Object.fromEntries(inv.evidence.map((e) => [e.id, e]));
  const number = Object.fromEntries(inv.answer.citations.map((c) => [c.evidence_id, c.n]));
  const toggleSave = async () => {
    const { error } = await api.PATCH("/api/v1/investigations/{investigation_id}", {
      params: { path: { investigation_id: inv.id } },
      body: { saved: !saved, title: inv.question.slice(0, 200) },
    });
    if (!error) {
      setSaved(!saved);
      onSaved();
    }
  };
  return (
    <Panel
      title="Answer"
      aside={
        <span className="flex items-center gap-2">
          {inv.is_demo ? <DemoBadge /> : null}
          <button type="button" onClick={toggleSave} className="inline-flex items-center gap-1 text-xs font-medium text-accent" aria-pressed={saved}>
            {saved ? <BookmarkCheck size={13} aria-hidden /> : <Bookmark size={13} aria-hidden />} {saved ? "Saved" : "Save"}
          </button>
        </span>
      }
    >
      <p className="mb-3 text-sm text-faint">{inv.question}</p>
      <div className="space-y-2 text-md text-text">
        {inv.answer.clarify ? <p>{inv.answer.clarify}</p> : null}
        {inv.answer.segments.map((s, i) => (
          <p key={i} className={s.kind === "fact" ? "" : s.kind === "caveat" ? "text-sm italic text-muted" : "text-sm text-faint"}>
            {s.text}
            {(s.cites ?? []).filter((c) => number[c]).map((c) => (
              <a key={c} href={`#cite-${number[c]}`} className="ml-0.5 align-super text-[10px] font-semibold text-accent">[{number[c]}]</a>
            ))}
          </p>
        ))}
      </div>
      {inv.answer.citations.length ? (
        <ol className="mt-4 space-y-1 border-t border-border pt-3 text-sm">
          {inv.answer.citations.map((c) => (
            <li key={c.n} id={`cite-${c.n}`} className="flex gap-2">
              <span className="num text-faint">[{c.n}]</span>
              {c.link ? <Link href={c.link} className="text-accent underline underline-offset-2">{c.label}</Link> : <span>{c.label}</span>}
              {c.is_demo ? <DemoBadge /> : null}
            </li>
          ))}
        </ol>
      ) : null}
      <button type="button" aria-expanded={how} onClick={() => setHow((h) => !h)} className="mt-4 inline-flex items-center gap-1 text-sm font-medium text-accent">
        <ChevronDown size={14} className={how ? "rotate-180" : ""} aria-hidden /> How this was calculated
      </button>
      {how ? (
        <div className="mt-2 space-y-3 rounded-control bg-surface-2 p-3 text-sm text-muted">
          <div>
            <h3 className="mb-1 font-medium text-text">Tools used</h3>
            <ul className="space-y-0.5">
              {inv.tool_calls.map((t, i) => (
                <li key={i}><code className="text-xs">{t.tool}</code> {JSON.stringify(t.args)} → {t.found} found{t.note ? ` (${t.note})` : ""}</li>
              ))}
            </ul>
          </div>
          <div>
            <h3 className="mb-1 font-medium text-text">Checks</h3>
            <p>
              {inv.validation.numbers_grounded} of {inv.validation.numbers_checked} numbers found in the cited evidence; {inv.validation.facts_cited} of {inv.validation.facts} statements cited.{" "}
              <Badge tone={inv.validation.ok ? "ok" : "warn"}>{inv.validation.ok ? "All checks passed" : "Some statements were removed"}</Badge>
            </p>
            {inv.corrected?.length ? <p className="mt-1">Removed from an earlier draft: {inv.corrected.join("; ")}</p> : null}
          </div>
          <div>
            <h3 className="mb-1 font-medium text-text">Evidence read</h3>
            <ul className="space-y-0.5">
              {inv.answer.citations.map((c) => (
                <li key={c.n}>[{c.n}] {byId[c.evidence_id]?.text}</li>
              ))}
            </ul>
          </div>
          <p className="text-xs text-faint">Answered by {inv.provider} in {inv.latency_ms} ms on {formatDateTime(inv.created_at)}.</p>
        </div>
      ) : null}
    </Panel>
  );
}

function History({ activeId }: { activeId: string | null }) {
  const list = useResource(() => api.GET("/api/v1/investigations", { params: { query: { limit: 30 } } }));
  return (
    <aside aria-label="Your questions" className="space-y-4">
      <ResourceView resource={list} rows={4}>
        {(items) => {
          const saved = items.filter((i) => i.saved);
          const recent = items.filter((i) => !i.saved).slice(0, 10);
          return (
            <>
              {[["Saved", saved], ["Recent", recent]].map(([label, rows]) => (
                <div key={label as string}>
                  <h2 className="mb-1 text-xs font-semibold uppercase tracking-wider text-faint">{label as string}</h2>
                  {(rows as Schemas["InvestigationSummary"][]).length ? (
                    <ul>
                      {(rows as Schemas["InvestigationSummary"][]).map((i) => (
                        <li key={i.id}>
                          <Link href={`/ask?id=${i.id}`} aria-current={i.id === activeId ? "true" : undefined}
                            className={`block truncate rounded-control px-2 py-1 text-sm ${i.id === activeId ? "bg-accent-soft text-text" : "text-muted hover:bg-surface-2"}`}>
                            {i.title ?? i.question}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="px-2 text-sm text-faint">{label === "Saved" ? "Nothing saved yet." : "No questions yet."}</p>
                  )}
                </div>
              ))}
            </>
          );
        }}
      </ResourceView>
    </aside>
  );
}
