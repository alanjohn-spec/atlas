// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/cn";
import { useMe } from "./me-context";
import { EmptyState } from "./ui/empty-state";

const TABS = [
  { href: "/admin/pipelines", label: "Pipelines" },
  { href: "/admin/quarantine", label: "Quarantine" },
  { href: "/admin/licences", label: "Licences" },
  { href: "/admin/candidates", label: "Causal candidates" },
  { href: "/admin/news", label: "News watches" },
];

/** Admin is for ATLAS data operations (ADR-0007); org roles never reach it. */
export function AdminFrame({ children }: { children: React.ReactNode }) {
  const me = useMe();
  const pathname = usePathname();
  if (!me.user.is_operator) {
    return <EmptyState title="Not available">This area is for the ATLAS data operations team.</EmptyState>;
  }
  return (
    <div>
      <nav aria-label="Admin" className="mb-6 flex gap-1 border-b border-border">
        {TABS.map((t) => (
          <Link
            key={t.href}
            href={t.href}
            aria-current={pathname.startsWith(t.href) ? "page" : undefined}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-base",
              pathname.startsWith(t.href) ? "border-accent font-medium text-text" : "border-transparent text-muted hover:text-text",
            )}
          >
            {t.label}
          </Link>
        ))}
      </nav>
      {children}
    </div>
  );
}
