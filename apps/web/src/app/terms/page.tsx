// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import { LegalPlaceholder } from "@/components/legal-placeholder";

export const metadata: Metadata = { title: "Terms (placeholder)" };

export default function TermsPage() {
  return (
    <LegalPlaceholder title="Terms of use">
      <p>ATLAS is an analysis tool for commodity markets. It is not investment advice, and nothing in it is a recommendation to buy or sell anything.</p>
      <p>Data comes from public and licensed sources, each named with its licence beside the data. Some sources do not allow their raw values to be redistributed; ATLAS refuses those exports and says why.</p>
      <p>Statistical relationships describe the past and do not show cause. Curated cause-and-effect links cite their evidence. Answers from Ask are built only from ATLAS data and are checked before they are shown, but they can be incomplete.</p>
      <p>Data is published daily, weekly or monthly by its sources; ATLAS is not a real-time service.</p>
    </LegalPlaceholder>
  );
}
