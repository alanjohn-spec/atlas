// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
import { redirect } from "next/navigation";

export default function AdminIndex() {
  redirect("/admin/pipelines");
}
