// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { ArrowRight, ChevronRight, Clock } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type Schemas } from "@/lib/api";
import type { paths } from "@/lib/api-schema";
import { cn } from "@/lib/cn";
import { formatCount } from "@/lib/format";
import { useResource, type Resource } from "@/lib/use-resource";

// The feed as Changes shows it by default, so the counts match what "All changes" opens.
const FEED = { region: "both" as const, commodity: "all" as const, range: "30d" as const, limit: 10 };
// The benchmark scenario is the What if page's default, so its numbers match what a click opens.
const BENCHMARK = { closed: ["hormuz" as const], closure: 1, months: 1, start: "2026-02-01" };
const BEFORE_CRISIS = 70.9; // EIA Brent spot, February 2026 average (as on What if)

const loadDatasets = () => api.GET("/api/v1/datasets");
const loadReplays = () => api.GET("/api/v1/impact/replays");
type Datasets = NonNullable<Awaited<ReturnType<typeof loadDatasets>>["data"]>;
type Replays = NonNullable<Awaited<ReturnType<typeof loadReplays>>["data"]>;

/** What ATLAS is, how its parts connect, and where each one lives: every box carries live numbers
 * from the same endpoints as the page it opens, so a figure here is the figure there. */
export function Overview() {
  const datasets = useResource(loadDatasets);
  const signals = useResource(() => api.GET("/api/v1/signals", { params: { query: FEED } }));
  const layers = useResource(() => api.GET("/api/v1/map/layers"));
  const graph = useResource(() => api.GET("/api/v1/impact/graph"));
  const replays = useResource(loadReplays);
  const scenario = useResource(() => api.GET("/api/v1/impact/scenario", { params: { query: BENCHMARK } }));

  const sets = ready(datasets);
  const clusters = ready(signals)?.data;
  // A layer the viewer cannot see (personal-use data is operator-only) shows a dash, not a
  // placeholder that never fills.
  const layer = (id: string) => {
    const all = ready(layers)?.data;
    if (all === undefined) return undefined;
    const found = all.find((l) => l.id === id);
    return found ? formatCount(found.count) : "—";
  };
  const g = ready(graph);
  const sc = ready(scenario);
  const flagged = clusters?.flatMap((c) => c.signals);
  const places = sc?.places;
  const kinds = (k: string) => places?.filter((p) => p.kind === k).length ?? 0;
  // Producers and India's oil marketing companies the benchmark reaches (their own filings);
  // refiners are sized only when a refinery stops, which the benchmark does not.
  const energyCount = new Set(sc?.energy?.hits.filter((h) => h.usd_m_month).map((h) => h.id)).size;
  const demo = ready(layers)?.data.reduce((n, l) => n + l.demo_count, 0) ?? 0;

  return (
    <div className="space-y-10 pb-6">
      <header className="max-w-3xl pt-2">
        <p className="text-xs font-semibold uppercase tracking-wider text-accent">ATLAS · energy causation map</p>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight text-text sm:text-3xl">From an event to who pays</h1>
        <p className="mt-3 text-md text-muted">
          ATLAS follows an energy disruption, such as a closed strait, a refinery outage or an OPEC+ cut,
          through the physical network to crude and fuel prices, and on to the countries, states,
          companies and households that pay. Every link is cited and every size is a range.
        </p>
      </header>

      <section aria-labelledby="today-title">
        <SectionTitle id="today-title" hint="Live">Today</SectionTitle>
        <div className="grid gap-4 lg:grid-cols-2">
          <TodayCard
            title="What changed in the last 30 days"
            link={{ href: "/changes", label: "All changes" }}
          >
            {clusters === undefined ? (
              <Lines n={3} />
            ) : clusters.length === 0 ? (
              <p className="text-base text-muted">Nothing unusual in the last 30 days.</p>
            ) : (
              <>
                <ul className="space-y-2.5">
                  {clusters.slice(0, 3).map((c) => (
                    <li key={c.signals[0]!.id} className="flex gap-2 text-base">
                      <span className={cn("mt-2 h-1.5 w-1.5 shrink-0 rounded-full", c.signals.some((s) => s.severity === "high") ? "bg-warn" : "bg-idle")} aria-hidden />
                      <Link href={`/signals/${c.signals[0]!.id}`} className="text-text underline-offset-2 hover:underline">{c.headline}</Link>
                    </li>
                  ))}
                </ul>
                <p className="mt-3 text-sm text-faint">
                  The top <span className="num">{formatCount(flagged!.length)}</span> unusual moves, <span className="num">{flagged!.filter((s) => s.severity === "high").length}</span> of them high, in <span className="num">{clusters.filter((c) => c.signals.length > 1).length}</span> stories of related moves.
                </p>
              </>
            )}
          </TodayCard>
          <TodayCard
            title="Benchmark: the Strait of Hormuz closed for a month"
            link={{ href: "/scenario", label: "Run it yourself" }}
          >
            {scenario.state === "error" ? (
              <p className="text-base text-muted">The scenario did not load. <Link href="/scenario" className="text-accent underline underline-offset-2">Open What if</Link>.</p>
            ) : sc === undefined ? (
              <Lines n={3} />
            ) : (
              <Benchmark sc={sc} />
            )}
          </TodayCard>
        </div>
      </section>

      <section aria-labelledby="how-title">
        <SectionTitle id="how-title" hint="Each step opens where its details live">How ATLAS works</SectionTitle>
        <ol className="grid gap-4 md:grid-cols-2 xl:grid-cols-5 xl:gap-6">
          <Step
            n={1}
            question="What changed?"
            module="Changes"
            arrow
            text="Reads public datasets as they update and flags moves unusual for each series' own history, grouping related moves into one story."
            stats={[
              ["Datasets", sets && formatCount(sets.length)],
              ["On time", sets && `${formatCount(sets.filter((d) => d.status === "fresh").length)} of ${formatCount(sets.length)}`],
              ["Top unusual moves, 30 days", flagged && formatCount(flagged.length)],
            ]}
            links={[{ href: "/changes", label: "See what changed" }, { href: "/watchlists", label: "Watch a market" }]}
          />
          <Step
            n={2}
            question="Where is it happening?"
            module="Map"
            arrow
            text="The physical network oil and gas moves through, with the sea routes between places and what a closure does to them."
            stats={[
              ["Chokepoints", layer("chokepoint")],
              ["Refineries", layer("refinery")],
              ["LNG terminals", layer("lng_terminal")],
              ["Pipelines", layer("pipeline")],
              ["Oil and gas fields", layer("oil_gas_field")],
            ]}
            note={demo ? `Includes ${formatCount(demo)} demo places, marked on the map.` : undefined}
            links={[{ href: "/explore", label: "Open the map" }]}
          />
          <Step
            n={3}
            question="Why?"
            module="Why"
            arrow
            text="Curated cause-and-effect links, each with a quote from its source, timing and confidence. Statistical co-movement is never shown as cause."
            stats={[
              ["Cited links", g && formatCount(g.edges.length)],
              ["Factors", g && formatCount(g.nodes.length)],
              ["Rules version", g && (g.rules_version ?? "—")],
            ]}
            links={[{ href: "/impact?node=crude_benchmarks", label: "What the crude price affects" }, { href: "/impact", label: "All the links" }]}
          />
          <Step
            n={4}
            question="What if?"
            module="What if"
            arrow
            text="Close a chokepoint or start a supply shock. The engine runs 2,000 draws through lost supply, stocks, spare capacity and reserves to the crude price, and through lost LNG to the gas and fertiliser prices."
            stats={[
              ["Chokepoints to close", "4"],
              ["Producers to cut", sc && formatCount(sc.producers.length)],
              ["Pipelines to stop", sc && formatCount(sc.pipelines.length)],
              ["Refineries to stop", sc && formatCount(sc.refineries.length)],
            ]}
            note="Also OPEC+ cuts, Gulf Coast hurricanes, fuel export bans and strategic reserve releases."
            links={[{ href: "/scenario", label: "Run a scenario" }]}
          />
          <Step
            n={5}
            question="Who pays?"
            module="What if · ranking"
            text="One ranked list of everyone a scenario reaches, by dollars a month or as a share of GDP or revenue, or the whole story for one place."
            stats={[
              ["Ranked in the benchmark", sc?.ranking && formatCount(sc.ranking.rows.length)],
              ["Countries", places && formatCount(kinds("country"))],
              ["US and Indian states", places && formatCount(kinds("state"))],
              ["Companies", places && formatCount(kinds("company"))],
            ]}
            note={
              energyCount
                ? `Includes ${formatCount(energyCount)} oil producers and Indian fuel retailers, sized from their own filings; refiners are sized when a refinery stops.`
                : undefined
            }
            links={[{ href: "/scenario#ranked-title", label: "Who is hit most" }, { href: "/scenario#one-place-title", label: "Pick one place" }]}
          />
        </ol>

        <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <Trust replays={replays} sets={sets} />
          <Box>
            <h3 className="text-md font-semibold text-text">Tools</h3>
            <ul className="mt-3 space-y-3 text-base">
              <Tool href="/compare" name="Compare">Up to six series on one chart, each set to 100 at a common start.</Tool>
              <Tool href="/ask" name="Ask">Ask a question; answers come only from ATLAS data, every number cited.</Tool>
              <Tool href="/watchlists" name="Watchlists">Follow markets and places, and get an alert when they move.</Tool>
            </ul>
          </Box>
        </div>
      </section>

      <Playbooks hormuz={sc} />

      <section aria-labelledby="next-title">
        <SectionTitle id="next-title" hint="Being built">Coming next</SectionTitle>
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {COMING.map(([name, text]) => (
            <li key={name} className="rounded-panel border border-dashed border-border-strong p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-text">{name}</span>
                <Badge><Clock size={11} className="mr-1" aria-hidden />Coming soon</Badge>
              </div>
              <p className="mt-1.5 text-sm text-muted">{text}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

const COMING: [string, string][] = [
  ["Subsidies and export bans", "What a held pump price costs each budget (IMF data), and export bans as events."],
  ["Sized substitutes", "Ethanol, electric cars and coal-for-gas switching, now shown by direction, sized once a cited size exists."],
];

function ready<T>(r: Resource<T>): T | undefined {
  return r.state === "ready" ? r.data : undefined;
}

const pct = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(0)}%`;
const share = (v: number) => (v >= 10 ? v.toFixed(0) : v.toFixed(1));

function Benchmark({ sc }: { sc: Schemas["ScenarioOut"] }) {
  const brent = sc.result.steps.find((s) => s.node === "crude_benchmarks" && s.stage === "market")?.value;
  const lost = sc.result.steps.find((s) => s.node === "world_oil_supply" && s.stage === "physical")?.value;
  const worst = (sc.ranking?.rows ?? [])
    .filter((r) => r.side === "loses" && r.burden_pct && r.kind !== "group")
    .sort((a, b) => b.burden_pct![1] - a.burden_pct![1])
    .slice(0, 3);
  return (
    <>
      <p className="text-sm text-faint">From February 2026 prices (Brent ${BEFORE_CRISIS}), 10th to 90th percentile.</p>
      <dl className="mt-3 grid gap-3 sm:grid-cols-2">
        <div>
          <dt className="text-xs text-faint">Brent</dt>
          <dd className="num text-xl font-semibold text-text">{brent ? `${pct(brent.p10)} to ${pct(brent.p90)}` : "—"}</dd>
        </div>
        <div>
          <dt className="text-xs text-faint">Oil that cannot reach the market</dt>
          <dd className="num text-xl font-semibold text-text">{lost ? `${lost.p10.toFixed(1)}–${lost.p90.toFixed(1)}` : "—"} <span className="text-sm font-normal text-muted">million b/d</span></dd>
        </div>
      </dl>
      {worst.length ? (
        <div className="mt-3">
          <div className="text-xs text-faint">Hit hardest, as a share of a month of GDP or revenue</div>
          <ul className="mt-1 space-y-0.5 text-base">
            {worst.map((r) => (
              <li key={`${r.kind}-${r.name}`} className="flex justify-between gap-3">
                <span className="text-text">{r.name}</span>
                <span className="num text-muted">{share(r.burden_pct![0])}–{share(r.burden_pct![1])}%</span>
              </li>
            ))}
          </ul>
          <Link href="/scenario?by=burden#ranked-title" className="mt-2 inline-block text-sm text-accent underline underline-offset-2">See all {formatCount(sc.ranking!.rows.length)} ranked</Link>
        </div>
      ) : null}
    </>
  );
}

// The playbooks: a ready-made closure for each chokepoint ATLAS can close, from the month before
// the 2026 crisis, so they compare with each other and with the benchmark. Hormuz reuses the
// benchmark's reply.
const PLAYBOOKS = [
  { closed: "hormuz", name: "Strait of Hormuz" },
  { closed: "bab_el_mandeb", name: "Bab el-Mandeb" },
  { closed: "malacca", name: "Malacca Strait" },
  { closed: "suez", name: "Suez Canal" },
] as const;

function Playbooks({ hormuz }: { hormuz: Schemas["ScenarioOut"] | undefined }) {
  return (
    <section aria-labelledby="playbooks-title">
      <SectionTitle id="playbooks-title" hint="Each for a month, from February 2026 prices">Event playbooks</SectionTitle>
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {PLAYBOOKS.map((p) => (
          <Playbook
            key={p.closed}
            name={p.name}
            query={{ ...BENCHMARK, closed: [p.closed] }}
            href={`/scenario?closed=${p.closed}`}
            preset={p.closed === "hormuz" ? hormuz : undefined}
          />
        ))}
        {(hormuz?.lng_terminals ?? []).slice(0, 2).map((t) => (
          <Playbook
            key={t.id}
            name={`${t.name.split(",")[0]} (LNG export)`}
            query={{ ...BENCHMARK, closed: [], lng_terminal: t.id }}
            href={`/scenario?lng_terminal=${t.id}`}
          />
        ))}
      </ul>
    </section>
  );
}

type ScenarioQuery = NonNullable<paths["/api/v1/impact/scenario"]["get"]["parameters"]["query"]>;

function Playbook({ name, query, href, preset }: { name: string; query: ScenarioQuery; href: string; preset?: Schemas["ScenarioOut"] }) {
  const fetched = useResource(() =>
    preset || query.closed?.[0] === "hormuz"
      ? Promise.resolve({ data: undefined })
      : api.GET("/api/v1/impact/scenario", { params: { query } }),
  );
  const sc = preset ?? ready(fetched);
  const failed = !preset && fetched.state === "error";
  const step = (node: string) => sc?.result.steps.find((s) => s.node === node)?.value;
  const brent = step("crude_benchmarks");
  const gas = step("lng_gas_price");
  const tankers = step("tanker_demand");
  const worst = (sc?.ranking?.rows ?? [])
    .filter((r) => r.side === "loses" && r.burden_pct && r.kind === "country")
    .sort((a, b) => b.burden_pct![1] - a.burden_pct![1])[0];
  return (
    <li className="rounded-panel border border-border p-3">
      <div className="font-medium text-text">{name}</div>
      {failed ? (
        <p className="mt-1.5 text-sm text-muted">The scenario did not load.</p>
      ) : sc === undefined ? (
        <Lines n={3} />
      ) : (
        <dl className="mt-1.5 space-y-0.5 text-sm">
          <Row label="Brent" value={brent ? `${pct(brent.p10)} to ${pct(brent.p90)}` : "—"} />
          <Row label="Gas (TTF, JKM)" value={gas ? `${pct(gas.p10)} to ${pct(gas.p90)}` : "not moved"} />
          <Row label="Tanker-days" value={tankers ? pct(tankers.p50) : "—"} />
          <Row label="Hardest hit" value={worst ? `${worst.name}, ${share(worst.burden_pct![1])}% of GDP` : "—"} />
        </dl>
      )}
      <Link href={href} className="mt-2 inline-flex items-center gap-1 text-sm text-accent underline-offset-2 hover:underline">
        Open it <ArrowRight size={13} aria-hidden />
      </Link>
    </li>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-faint">{label}</dt>
      <dd className="num text-right text-text">{value}</dd>
    </div>
  );
}

function Trust({ replays, sets }: { replays: Resource<Replays>; sets: Datasets | undefined }) {
  const rs = ready(replays);
  const scored = rs?.filter((r) => r.verdict !== "not replayed") ?? [];
  const inside = scored.filter((r) => r.verdict === "inside").length;
  return (
    <Box>
      <h3 className="text-md font-semibold text-text">Can you trust it?</h3>
      <p className="mt-1 text-base text-muted">
        The engine is run on past events and scored against the Brent price that followed. Misses are kept and explained, not tuned away.
      </p>
      {rs === undefined ? (
        <Lines n={2} />
      ) : (
        <>
          <p className="mt-3 text-base text-text">
            <span className="num font-semibold">{inside} of {scored.length}</span> past events inside the predicted range
          </p>
          <ul className="mt-2 flex flex-wrap gap-1.5">
            {rs.map((r) => (
              <li key={r.replay.id}>
                <Badge tone={r.verdict === "inside" ? "ok" : r.verdict === "not replayed" ? "idle" : "warn"}>
                  {r.replay.name}: {r.verdict}
                </Badge>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="mt-3 text-sm text-faint">
        {sets ? `${formatCount(sets.length)} datasets, each with its source and licence. ` : ""}Every figure opens its source trail.
      </p>
      <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1">
        <Go href="/scenario#replays">Past events</Go>
        <Go href="/data-health">Data health and sources</Go>
      </div>
    </Box>
  );
}

function Step({ n, question, module, text, stats, links, note, arrow }: {
  n: number;
  question: string;
  module: string;
  text: string;
  stats: [string, string | undefined | null | 0][];
  links: { href: string; label: string }[];
  note?: string;
  arrow?: boolean;
}) {
  return (
    <li className="relative flex">
      <Box className="flex w-full flex-col">
        <div className="flex items-center gap-2">
          <span className="num flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-accent-soft text-sm font-semibold text-accent">{n}</span>
          <span className="text-xs font-semibold uppercase tracking-wider text-faint">{module}</span>
        </div>
        <h3 className="mt-2 text-lg font-semibold text-text">{question}</h3>
        <p className="mt-1 text-sm text-muted">{text}</p>
        <dl className="mt-3 space-y-1 border-t border-border pt-3">
          {stats.map(([k, v]) => (
            <div key={k} className="flex items-baseline justify-between gap-3 text-sm">
              <dt className="text-faint">{k}</dt>
              <dd className="num text-right text-text">{v ?? <Skeleton className="h-3.5 w-10" />}</dd>
            </div>
          ))}
        </dl>
        {note ? <p className="mt-2 text-xs text-faint">{note}</p> : null}
        <div className="mt-auto flex flex-col gap-1 pt-3">
          {links.map((l) => (
            <Go key={l.href} href={l.href}>{l.label}</Go>
          ))}
        </div>
      </Box>
      {arrow ? (
        <ChevronRight size={18} aria-hidden className="absolute -right-[21px] top-1/2 hidden -translate-y-1/2 text-faint xl:block" />
      ) : null}
    </li>
  );
}

function TodayCard({ title, link, children }: { title: string; link: { href: string; label: string }; children: ReactNode }) {
  return (
    <Box className="flex flex-col">
      <h3 className="text-md font-semibold text-text">{title}</h3>
      <div className="mt-2 flex-1">{children}</div>
      <div className="mt-3 border-t border-border pt-2">
        <Go href={link.href}>{link.label}</Go>
      </div>
    </Box>
  );
}

function Tool({ href, name, children }: { href: string; name: string; children: ReactNode }) {
  return (
    <li>
      <Link href={href} className="font-medium text-accent underline-offset-2 hover:underline">{name}</Link>
      <span className="text-muted"> — {children}</span>
    </li>
  );
}

function Go({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="inline-flex items-center gap-1 text-sm font-medium text-accent underline-offset-2 hover:underline">
      {children} <ArrowRight size={13} aria-hidden />
    </Link>
  );
}

function Box({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("rounded-panel border border-border bg-surface p-4", className)}>{children}</div>;
}

function SectionTitle({ id, hint, children }: { id: string; hint: string; children: ReactNode }) {
  return (
    <div className="mb-3 flex items-baseline gap-3">
      <h2 id={id} className="text-lg font-semibold tracking-tight text-text">{children}</h2>
      <span className="text-sm text-faint">{hint}</span>
    </div>
  );
}

function Lines({ n }: { n: number }) {
  return (
    <div role="status" aria-label="Loading" className="mt-2 space-y-2">
      {Array.from({ length: n }, (_, i) => (
        <Skeleton key={i} className="h-4 w-full" />
      ))}
    </div>
  );
}
