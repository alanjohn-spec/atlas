// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import { MessageSquareText } from "lucide-react";
import type { Metadata } from "next";
import { NotYet } from "@/components/not-yet";

export const metadata: Metadata = { title: "Ask" };

export default function AskPage() {
  return (
    <NotYet question="Why, and what does it affect?" icon={<MessageSquareText size={18} />}>
      Ask a question in plain words and get an answer built only from ATLAS data, with every number cited and the calculation one click away.
    </NotYet>
  );
}
