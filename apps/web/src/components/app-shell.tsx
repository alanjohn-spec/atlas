// © 2026 Alan John. All rights reserved.
// ATLAS — proprietary and confidential.
// Unauthorized copying or distribution of this file is prohibited.
"use client";

import * as Menu from "@radix-ui/react-dropdown-menu";
import { Activity, Bell, ChartLine, Check, ChevronDown, FlaskConical, Gauge, Keyboard, LogOut, Map as MapIcon, MessageSquareText, Network, Search } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { Me } from "@/lib/server";
import { CommandPalette } from "./command-palette";
import { Freshness } from "./freshness";
import { MeProvider } from "./me-context";
import { Shortcuts } from "./shortcuts";
import { setTheme, useTheme, type ThemeChoice } from "./theme";
import { Wordmark } from "./wordmark";

// In the order of the product's flow (the Overview's boxes): what changed, where, why, what if.
// `phone`: kept in the bottom bar on a phone, where eight do not fit.
const NAV = [
  { href: "/overview", label: "Overview", icon: Gauge, key: "g o", phone: true },
  { href: "/changes", label: "Changes", icon: Activity, key: "g n", phone: true },
  { href: "/explore", label: "Map", icon: MapIcon, key: "g e", phone: true },
  { href: "/impact", label: "Why", icon: Network, key: "g i", phone: true },
  { href: "/scenario", label: "What if", icon: FlaskConical, key: "g s", phone: true },
  { href: "/compare", label: "Compare", icon: ChartLine, key: "g c", phone: false },
  { href: "/ask", label: "Ask", icon: MessageSquareText, key: null, phone: false },
  { href: "/watchlists", label: "Watchlists", icon: Bell, key: "g w", phone: true },
] as const;
const PHONE_NAV = NAV.filter((n) => n.phone);

const ACCOUNT_LINKS = [
  { href: "/data-health", label: "Data health" },
  { href: "/settings", label: "Settings" },
  { href: "/team", label: "Team" },
  { href: "/usage", label: "Usage", permission: "usage:read" },
  { href: "/api-access", label: "API access", permission: "api_keys:manage" },
  { href: "/terms", label: "Terms" },
  { href: "/privacy", label: "Privacy" },
] as const;

const item =
  "flex cursor-default select-none items-center gap-2 rounded-[4px] px-2 py-1.5 text-base text-text outline-none data-[highlighted]:bg-surface-2";

export function AppShell({ me, children }: { me: Me; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const theme = useTheme();
  const [searchOpen, setSearchOpen] = useState(false);
  const can = (p?: string) => !p || me.permissions.includes(p as Me["permissions"][number]);
  const fullBleed = pathname.startsWith("/explore");

  async function signOut() {
    await api.POST("/api/v1/auth/logout");
    router.replace("/sign-in");
  }

  async function switchOrg(orgId: string) {
    const { error } = await api.POST("/api/v1/me/active-organization", { body: { org_id: orgId } });
    if (!error) router.refresh();
  }

  return (
    <MeProvider value={me}>
      <div className="min-h-dvh pb-14 sm:pb-0">
        <header className="sticky top-0 z-20 border-b border-border bg-bg/95 backdrop-blur">
          <div className={cn("flex h-11 items-center gap-5 px-4", fullBleed ? "" : "mx-auto max-w-[1320px]")}>
            <Link href="/overview" className="shrink-0 text-text" aria-label="ATLAS home">
              <Wordmark />
            </Link>
            <nav aria-label="Main" className="hidden h-full min-w-0 items-stretch overflow-x-auto [scrollbar-width:none] sm:flex">
              {NAV.map(({ href, label, key }) => {
                const active = pathname.startsWith(href);
                return (
                  <Link
                    key={href}
                    href={href}
                    aria-current={active ? "page" : undefined}
                    title={key ? `${label} (${key})` : label}
                    className={cn(
                      "flex items-center whitespace-nowrap border-b-2 px-2.5 text-sm font-medium uppercase tracking-[0.08em] transition-colors xl:px-3",
                      active ? "border-accent text-text" : "border-transparent text-faint hover:text-text",
                    )}
                  >
                    {label}
                  </Link>
                );
              })}
            </nav>
            <div className="ml-auto flex shrink-0 items-center gap-2">
              <Freshness />
              <button
                type="button"
                onClick={() => setSearchOpen(true)}
                aria-label="Search (Ctrl or Command K)"
                className="flex h-7 items-center gap-2 rounded-control border border-border px-2 text-sm text-muted hover:border-border-strong hover:text-text"
              >
                <Search size={13} aria-hidden /> <span className="hidden md:inline">Search</span>
                <kbd className="hidden md:inline">⌘K</kbd>
              </button>
              <Menu.Root>
                <Menu.Trigger className="flex h-8 items-center gap-2 rounded-control px-1.5 text-text hover:bg-surface-2" aria-label="Account menu">
                  <Avatar me={me} />
                  <span className="hidden max-w-[140px] truncate text-sm text-muted md:inline">{me.organization.name}</span>
                  <ChevronDown size={13} aria-hidden className="text-faint" />
                </Menu.Trigger>
                <Menu.Portal>
                  <Menu.Content align="end" sideOffset={6} className="z-50 w-72 rounded-panel border border-border bg-surface p-1.5 shadow-[var(--shadow-1)]">
                    <div className="px-2 py-2">
                      <div className="truncate text-base font-medium text-text">{me.user.name || me.user.email}</div>
                      {me.user.name ? <div className="truncate text-sm text-muted">{me.user.email}</div> : null}
                      <div className="mt-1 text-sm text-muted">
                        {me.organization.name} · <span className="capitalize">{me.role}</span>
                      </div>
                    </div>
                    {me.memberships.length > 1 ? (
                      <>
                        <Menu.Separator className="my-1 h-px bg-border" />
                        <Menu.Label className="px-2 pt-1 text-xs font-medium uppercase tracking-wider text-faint">Switch organization</Menu.Label>
                        {me.memberships.map((m) => (
                          <Menu.Item key={m.org_id} className={item} onSelect={() => switchOrg(m.org_id)}>
                            <span className="w-4">{m.org_id === me.organization.id ? <Check size={14} aria-hidden /> : null}</span>
                            <span className="truncate">{m.org_name}</span>
                            <span className="ml-auto text-xs capitalize text-faint">{m.role}</span>
                          </Menu.Item>
                        ))}
                      </>
                    ) : null}
                    <Menu.Separator className="my-1 h-px bg-border" />
                    {ACCOUNT_LINKS.filter((l) => can("permission" in l ? l.permission : undefined)).map((l) => (
                      <Menu.Item key={l.href} asChild className={item}>
                        <Link href={l.href}>{l.label}</Link>
                      </Menu.Item>
                    ))}
                    {me.user.is_operator ? (
                      <Menu.Item asChild className={item}>
                        <Link href="/admin/pipelines">Admin</Link>
                      </Menu.Item>
                    ) : null}
                    <Menu.Separator className="my-1 h-px bg-border" />
                    <Menu.Label className="px-2 pt-1 text-xs font-medium uppercase tracking-wider text-faint">Theme</Menu.Label>
                    <Menu.RadioGroup value={theme} onValueChange={(v) => setTheme(v as ThemeChoice)}>
                      {(["dark", "light", "system"] as const).map((t) => (
                        <Menu.RadioItem key={t} value={t} className={item}>
                          <span className="w-4">
                            <Menu.ItemIndicator>
                              <Check size={14} aria-hidden />
                            </Menu.ItemIndicator>
                          </span>
                          <span className="capitalize">{t}</span>
                        </Menu.RadioItem>
                      ))}
                    </Menu.RadioGroup>
                    <Menu.Separator className="my-1 h-px bg-border" />
                    <Menu.Item className={item} onSelect={() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "?" }))}>
                      <Keyboard size={14} aria-hidden /> Keyboard shortcuts <kbd className="ml-auto">?</kbd>
                    </Menu.Item>
                    <Menu.Item className={item} onSelect={signOut}>
                      <LogOut size={14} aria-hidden /> Sign out
                    </Menu.Item>
                  </Menu.Content>
                </Menu.Portal>
              </Menu.Root>
            </div>
          </div>
        </header>

        <CommandPalette open={searchOpen} onOpenChange={setSearchOpen} />
        <Shortcuts />
        {/* Explore is full-bleed (Part 2); every other screen sits in the reading column. */}
        <main id="main" className={fullBleed ? "" : "mx-auto max-w-[1320px] px-4 py-6"}>
          {children}
        </main>

        <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-20 grid border-t border-border bg-surface sm:hidden" style={{ gridTemplateColumns: `repeat(${PHONE_NAV.length}, minmax(0, 1fr))` }}>
          {PHONE_NAV.map(({ href, label, icon: Icon }) => {
            const active = pathname.startsWith(href);
            return (
              <Link key={href} href={href} aria-current={active ? "page" : undefined} className={cn("flex flex-col items-center gap-0.5 py-2 text-xs", active ? "text-accent" : "text-muted")}>
                <Icon size={18} aria-hidden />
                {label}
              </Link>
            );
          })}
        </nav>
      </div>
    </MeProvider>
  );
}

function Avatar({ me }: { me: Me }) {
  const initial = (me.user.name || me.user.email).trim().charAt(0).toUpperCase();
  if (me.user.avatar_url) {
    // eslint-disable-next-line @next/next/no-img-element -- remote avatar, sized and decorative
    return <img src={me.user.avatar_url} alt="" width={24} height={24} className="h-6 w-6 rounded-full" referrerPolicy="no-referrer" />;
  }
  return (
    <span aria-hidden className="flex h-6 w-6 items-center justify-center rounded-full bg-accent-soft text-xs font-semibold text-accent">
      {initial}
    </span>
  );
}
