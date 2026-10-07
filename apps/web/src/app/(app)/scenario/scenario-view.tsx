// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import Link from "next/link";
import { ReplayTable } from "@/components/replay-table";
import { ScenarioPanel } from "@/components/scenario-panel";
import { PageHeader } from "@/components/ui/page-header";

/** "What if?" — the scenario engine through the curated links, who it reaches, and how it did on
 * past events. */
export function ScenarioView() {
  return (
    <>
      <PageHeader
        question="What if?"
        subtitle={<>Close a chokepoint or start a supply shock, and follow it through supply, the crude price and fuel prices to the countries, states, companies and households that pay. Every step runs through the cited links on <Link href="/impact" className="text-accent underline underline-offset-2">Why</Link>; every size is a 10th–90th percentile range.</>}
      />
      <div className="space-y-5">
        <ScenarioPanel />
        <div id="replays" className="scroll-mt-16">
          <ReplayTable />
        </div>
      </div>
    </>
  );
}
