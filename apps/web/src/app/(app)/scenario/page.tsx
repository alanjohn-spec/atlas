// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import { Suspense } from "react";
import { ScenarioView } from "./scenario-view";

export const metadata: Metadata = { title: "What if" };

export default function ScenarioPage() {
  return (
    <Suspense>
      <ScenarioView />
    </Suspense>
  );
}
