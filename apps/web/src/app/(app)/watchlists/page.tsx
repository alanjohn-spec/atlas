// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import { Bell } from "lucide-react";
import type { Metadata } from "next";
import { NotYet } from "@/components/not-yet";

export const metadata: Metadata = { title: "Watchlists" };

export default function WatchlistsPage() {
  return (
    <NotYet question="What should I monitor?" icon={<Bell size={18} />}>
      Watch any place, metric or signal and get an email when it moves unusually. You will be able to create one in two clicks from any signal.
    </NotYet>
  );
}
