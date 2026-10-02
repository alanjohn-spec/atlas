// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import { Suspense } from "react";
import { ImpactView } from "./impact-view";

export const metadata: Metadata = { title: "Impact" };

export default function Page() {
  return (
    <Suspense>
      <ImpactView />
    </Suspense>
  );
}
