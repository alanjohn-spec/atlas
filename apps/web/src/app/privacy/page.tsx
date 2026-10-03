// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import { LegalPlaceholder } from "@/components/legal-placeholder";

export const metadata: Metadata = { title: "Privacy (placeholder)" };

export default function PrivacyPage() {
  return (
    <LegalPlaceholder title="Privacy">
      <p>What ATLAS stores about you today: your name and email from Google sign-in, your organization and role, your sessions, an audit log of account and data actions (with IP address and browser), usage counts for your plan, and the questions you ask with their answers.</p>
      <p>What it does not do: it does not sell data, run advertising trackers, or send your questions to an AI provider. Ask currently runs on an offline engine; using an external model provider will be disclosed here first.</p>
      <p>Questions about your data: alan.john@flowtogen.com.</p>
    </LegalPlaceholder>
  );
}
