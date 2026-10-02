// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import { Team } from "./team";

export const metadata: Metadata = { title: "Team" };

export default function TeamPage() {
  return <Team />;
}
