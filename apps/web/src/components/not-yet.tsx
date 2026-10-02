// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { ReactNode } from "react";
import { Badge } from "./ui/badge";
import { EmptyState } from "./ui/empty-state";
import { PageHeader } from "./ui/page-header";

/** A labelled, honest placeholder for a destination that exists in the navigation but is
 * not built yet: it says what it will do, and links nowhere (no dead ends). */
export function NotYet({ question, icon, children }: { question: string; icon: ReactNode; children: ReactNode }) {
  return (
    <>
      <PageHeader question={question} controls={<Badge tone="neutral">Not yet available</Badge>} />
      <EmptyState icon={icon} title="Coming in a later beta release">
        {children}
      </EmptyState>
    </>
  );
}
