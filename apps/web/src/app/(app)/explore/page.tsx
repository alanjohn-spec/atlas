// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import { Map } from "lucide-react";
import type { Metadata } from "next";
import { NotYet } from "@/components/not-yet";

export const metadata: Metadata = { title: "Explore" };

export default function ExplorePage() {
  return (
    <NotYet question="Where is it happening?" icon={<Map size={18} />}>
      A map of ports, refineries, storage hubs and pipelines across the US and India, with a time slider and a side panel for each place. It arrives with the first datasets.
    </NotYet>
  );
}
