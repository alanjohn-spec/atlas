// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import type { ReactNode } from "react";
import type { Resource } from "@/lib/use-resource";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { RowsSkeleton } from "./ui/skeleton";

export function ResourceView<T>({ resource, rows, children }: { resource: Resource<T>; rows?: number; children: (data: T, reload: () => void) => ReactNode }) {
  if (resource.state === "loading") return <RowsSkeleton rows={rows} />;
  if (resource.state === "error") {
    return (
      <Alert tone="error" action={<Button size="sm" onClick={resource.retry}>Retry</Button>}>
        {resource.message}
      </Alert>
    );
  }
  return <>{children(resource.data, resource.reload)}</>;
}
