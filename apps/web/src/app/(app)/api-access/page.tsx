// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import type { Metadata } from "next";
import { ApiAccess } from "./api-access";

export const metadata: Metadata = { title: "API access" };

export default function ApiAccessPage() {
  return <ApiAccess />;
}
