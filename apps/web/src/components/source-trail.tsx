// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { ExternalLink, X } from "lucide-react";
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { DemoBadge } from "@/components/ui/badge";
import { api, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useResource } from "@/lib/use-resource";
import { ResourceView } from "./resource-view";

type Target = { seriesId: string; period: string; label?: string };
const TrailContext = createContext<(t: Target) => void>(() => undefined);

/** Every number opens its source trail (Slice 6 gate): published figure, conversion, raw file
 * and row, pipeline run, revisions, licence. Wrap a page once; open from anywhere inside. */
export function SourceTrailProvider({ children }: { children: ReactNode }) {
  const [target, setTarget] = useState<Target | null>(null);
  const open = useCallback((t: Target) => setTarget(t), []);
  return (
    <TrailContext.Provider value={open}>
      {children}
      <Dialog.Root open={target !== null} onOpenChange={(o) => (o ? null : setTarget(null))}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/40" />
          <Dialog.Content className="fixed right-0 top-0 z-50 flex h-full w-[min(480px,100vw)] flex-col overflow-y-auto border-l border-border bg-surface p-5 shadow-[var(--shadow-2)] focus:outline-none">
            <div className="mb-4 flex items-start justify-between gap-3">
              <div>
                <Dialog.Title className="text-lg font-semibold text-text">Where this number comes from</Dialog.Title>
                <Dialog.Description className="text-sm text-muted">{target?.label ?? "Value"} · {target?.period}</Dialog.Description>
              </div>
              <Dialog.Close className="rounded-control p-1 text-muted hover:bg-surface-2" aria-label="Close">
                <X size={16} aria-hidden />
              </Dialog.Close>
            </div>
            {target ? <Trail key={`${target.seriesId}:${target.period}`} target={target} /> : null}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </TrailContext.Provider>
  );
}

export function useSourceTrail(): (t: Target) => void {
  return useContext(TrailContext);
}

/** A number that opens its trail. Renders as a quiet underlined button. */
export function TracedValue({ seriesId, period, label, children, className }: Target & { children: ReactNode; className?: string }) {
  const open = useSourceTrail();
  return (
    <button
      type="button"
      onClick={() => open({ seriesId, period, label })}
      title="Where this number comes from"
      className={`num underline decoration-dotted decoration-1 underline-offset-4 hover:decoration-solid ${className ?? ""}`}
    >
      {children}
    </button>
  );
}

function Trail({ target }: { target: Target }) {
  const lineage = useResource(() =>
    api.GET("/api/v1/series/{series_id}/observations/{period}/lineage", {
      params: { path: { series_id: target.seriesId, period: target.period } },
    }),
  );
  return <ResourceView resource={lineage} rows={6}>{(e) => <Steps l={e.data} meta={e.meta} />}</ResourceView>;
}

function n(v: number): string {
  return v.toLocaleString("en-US", { maximumFractionDigits: 4 });
}

function Steps({ l, meta }: { l: Schemas["Lineage"]; meta: Schemas["DataMeta"] }) {
  const source = meta.sources[0];
  const converted = l.original_value != null && (l.original_unit !== l.unit || l.original_value !== l.value);
  const steps = useMemo(
    () => [
      {
        title: `Published by ${source?.publisher ?? source?.name ?? "the source"}`,
        body: (
          <>
            <p>
              Fetched {formatDateTime(l.artifact_retrieved_at)} from{" "}
              {/^https?:\/\/\S+$/.test(l.artifact_source_url) ? (
                <a className="break-all text-accent underline underline-offset-2" href={l.artifact_source_url} target="_blank" rel="noreferrer">
                  {l.artifact_source_url} <ExternalLink size={11} className="inline" aria-hidden />
                </a>
              ) : (
                // A request that is not a plain link (for example a form POST) is shown as text.
                <span className="break-all text-text">{l.artifact_source_url}</span>
              )}
            </p>
            <p className="text-faint">Raw file kept as published (SHA-256 <span className="num">{l.artifact_sha256.slice(0, 16)}…</span>), at {l.raw_locator}.</p>
          </>
        ),
      },
      {
        title: "As published",
        body: (
          <p>
            <span className="num text-text">{l.original_value != null ? n(l.original_value) : "—"} {l.original_unit}</span>
            {converted ? (
              <>
                {" "}→ converted to <span className="num text-text">{n(l.value ?? 0)} {l.unit}</span> with the cited factor
              </>
            ) : (
              " — no conversion"
            )}
            {l.approximate ? " (approximate)" : ""}
          </p>
        ),
      },
      {
        title: "Loaded and checked",
        body: (
          <p>
            Pipeline run <span className="num">{l.run_id.slice(0, 8)}</span> on {formatDateTime(l.run_started_at)} (code {l.run_code_version}): schema, unit, range and
            duplicate checks passed before publishing. Known to ATLAS since {formatDateTime(l.known_at)}.
          </p>
        ),
      },
      {
        title: l.revisions.length > 1 ? `Revised ${l.revisions.length - 1} time${l.revisions.length > 2 ? "s" : ""}` : "Not revised",
        body:
          l.revisions.length > 1 ? (
            <ul className="space-y-0.5">
              {l.revisions.map((r) => (
                <li key={r.revision} className="num">
                  revision {r.revision}: {r.value != null ? n(r.value) : "—"} {r.revision === l.revision ? "(current)" : ""}
                </li>
              ))}
            </ul>
          ) : (
            <p>This is the first value the source published for this period.</p>
          ),
      },
      {
        title: "Licence",
        body: source ? (
          <p className="flex flex-wrap items-center gap-2">
            {source.attribution}
            {source.is_demo ? <DemoBadge /> : null}
            {source.licence_url ? (
              <a className="text-accent underline underline-offset-2" href={source.licence_url} target="_blank" rel="noreferrer">
                terms
              </a>
            ) : null}
          </p>
        ) : (
          <p>—</p>
        ),
      },
    ],
    [l, source, converted],
  );
  return (
    <>
      <p className="mb-5 text-2xl text-text">
        <span className="num">{l.value != null ? n(l.value) : "—"}</span> <span className="text-md text-muted">{l.unit}</span>
      </p>
      <ol className="relative space-y-5 border-l border-border pl-5">
        {steps.map((s, i) => (
          <li key={s.title} className="relative text-sm text-muted">
            <span aria-hidden className="absolute -left-[27px] top-0.5 flex h-3.5 w-3.5 items-center justify-center rounded-full border border-border-strong bg-surface text-[9px] text-faint">
              {i + 1}
            </span>
            <h3 className="mb-1 font-medium text-text">{s.title}</h3>
            {s.body}
          </li>
        ))}
      </ol>
    </>
  );
}
