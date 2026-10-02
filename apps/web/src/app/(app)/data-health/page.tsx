// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import { Database } from "lucide-react";
import type { Metadata } from "next";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeader } from "@/components/ui/page-header";

export const metadata: Metadata = { title: "Data health" };

export default function DataHealthPage() {
  return (
    <>
      <PageHeader
        question="Is the data current, and where does it come from?"
        subtitle="One row per dataset: source, coverage, cadence, last update, status, licence and attribution."
      />
      <EmptyState icon={<Database size={18} />} title="No datasets connected yet">
        Datasets appear here as they are connected, each with its true cadence (daily, weekly or monthly), when it
        last updated, and the licence that allows us to show it. Nothing is shown to you until its licence is recorded.
      </EmptyState>
    </>
  );
}
