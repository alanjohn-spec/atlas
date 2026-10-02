// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import { Download } from "lucide-react";
import { useState } from "react";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api";

type Fetched = { data?: Blob; error?: unknown; response: Response };

/** Downloads a CSV export. When the plan or a licence does not allow it, the API's plain-language
 * reason is shown instead (for example, PPAC's terms do not allow redistribution). */
export function CsvButton({ fetch, fallbackName, label = "Export CSV", size }: {
  fetch: () => Promise<Fetched>;
  fallbackName: string;
  label?: string;
  size?: "sm";
}) {
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const download = async () => {
    setBusy(true);
    setProblem(null);
    const { data, error, response } = await fetch();
    setBusy(false);
    if (error || !data) {
      setProblem(messageOf(error));
      return;
    }
    const name = /filename="([^"]+)"/.exec(response.headers.get("content-disposition") ?? "")?.[1] ?? fallbackName;
    const url = URL.createObjectURL(data);
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <div className="relative flex flex-col items-end">
      <Button variant="secondary" size={size} onClick={download} disabled={busy}>
        <Download size={14} aria-hidden /> {label}
      </Button>
      {problem ? (
        <div className="absolute right-0 top-full z-20 mt-2 w-80 shadow-[var(--shadow-1)]" role="status">
          <Alert tone="info">{problem}</Alert>
        </div>
      ) : null}
    </div>
  );
}
