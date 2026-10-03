// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import { WatchlistsView } from "./watchlists-view";

export const metadata: Metadata = { title: "Watchlists" };

export default function WatchlistsPage() {
  return <WatchlistsView />;
}
