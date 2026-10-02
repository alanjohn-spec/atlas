// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import { Pipelines } from "./pipelines";

export const metadata: Metadata = { title: "Pipelines" };

export default function PipelinesPage() {
  return <Pipelines />;
}
