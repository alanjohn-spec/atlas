// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import { DataHealth } from "./data-health";

export const metadata: Metadata = { title: "Data health" };

export default function DataHealthPage() {
  return <DataHealth />;
}
