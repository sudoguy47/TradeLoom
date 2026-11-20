"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "@/lib/auth";
import { useTour } from "./TourGuide";
import { Icons } from "./Icons";
import { TradeLoomSymbol } from "./TradeLoomLogo";
import { Spinner } from "./ConfidenceBar";
import { api } from "@/lib/api";
import type { AuditSummary, ListResponse } from "@/lib/types";

const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: Icons.dashboard, hint: "Analytics & KPIs" },
  { href: "/audits", label: "Audits", icon: Icons.audits, hint: "LC examinations" },
  { href: "/documents", label: "Documents", icon: Icons.documents, hint: "Uploaded evidence" },
  { href: "/reports", label: "Reports", icon: Icons.reports, hint: "PDF & JSON outputs" },
  { href: "/team", label: "Team", icon: Icons.team, hint: "Roles & invites" },
  { href: "/settings", label: "Settings", icon: Icons.settings, hint: "Org & AI integration" },
  { href: "/docs", label: "Docs & Pitch Deck", icon: Icons.fileText, hint: "YC deck & architecture" },
];

export default function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const { startTour } = useTour();
  const pathname = usePathname();
  const router = useRouter();
  const [navOpen, setNavOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);

  useEffect(() => {
    setNavOpen(false);
  }, [pathname]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      } else if (e.key === "Escape") {
        setPaletteOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (loading || !user) {
    return (
      <div className="flex h-screen items-center justify-center bg-canvas">
        <Spinner className="h-8 w-8" />
      </div>
    );
  }

  const role = user.organization?.role ?? "auditor";
  const roleLabel = role.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());

  const nav = (
    <nav className="flex h-full flex-col" aria-label="Primary navigation">
      {/* Brand */}
      <Link href="/dashboard" className="flex items-center gap-3 border-b border-line px-5 py-4 transition hover:opacity-90">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[#16A6A0]/30 bg-[#0e171b] p-1 shadow-sm">
          <TradeLoomSymbol size={22} />
        </div>
        <div className="leading-tight">
          <p className="text-[15px] font-semibold tracking-[-0.02em] text-ink">TradeLoom</p>
          <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-[#36B98A]">UCP-600 Audit</p>
        </div>
      </Link>

      {/* Nav links */}
      <div className="flex-1 overflow-y-auto px-3 py-4" data-tour="sidebar-nav">
        <p className="px-3 pb-2 text-[10px] font-medium uppercase tracking-[0.2em] text-muted/80">Workspace</p>
        <ul className="space-y-0.5">
          {NAV.map((item) => {
            const active = pathname === item.href || pathname.startsWith(item.href + "/");
            const Icon = item.icon;
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  data-tour={item.href === "/settings" ? "nav-settings-link" : undefined}
                  aria-current={active ? "page" : undefined}
                  className={`group flex items-center gap-3 rounded-md px-3 py-2 text-[13px] font-medium transition-colors duration-150 ease-unslop focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent motion-reduce:transition-none ${
                    active
                      ? "bg-accent/15 text-[#a8b1f0]"
                      : "text-muted hover:bg-white/5 hover:text-ink"
                  }`}
                >
                  <Icon width={17} height={17} className={`shrink-0 ${active ? "text-accent" : "text-muted group-hover:text-ink"}`} />
                  <span className="flex-1">{item.label}</span>
                  {active && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-accent" />}
                </Link>
              </li>
            );
          })}
        </ul>

        <div className="mt-6 rounded-md border border-line bg-surface px-3 py-3" data-tour="sidebar-ruleset">
          <p className="text-[10px] font-medium uppercase tracking-[0.18em] text-muted/80">Ruleset</p>
          <p className="mt-1.5 text-[11px] font-medium leading-snug text-ink/85">
            UCP 600 (2007) + ISBP 821 (2013) — MVP subset v1.0.0
          </p>
          <p className="mt-2 text-[10px] leading-snug text-muted">
            AI-assisted findings. Human review is required before any bank presentation.
          </p>
        </div>
      </div>

      {/* User card */}
      <div className="border-t border-line px-4 py-3.5">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-accent/20 text-[12px] font-semibold text-[#a8b1f0]">
            {user.full_name.split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase()}
          </div>
          <div className="min-w-0 flex-1 leading-tight">
            <p className="truncate text-[12px] font-medium text-ink">{user.full_name}</p>
            <p className="truncate text-[10px] text-muted">{roleLabel}</p>
          </div>
          <button
            onClick={logout}
            title="Sign out"
            className="rounded-md p-2 text-muted transition-colors duration-150 hover:bg-interactive hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
            aria-label="Sign out"
          >
            <svg viewBox="0 0 24 24" width={16} height={16} fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
              <path d="m16 17 5-5-5-5" />
              <path d="M21 12H9" />
            </svg>
          </button>
        </div>
      </div>
    </nav>
  );

  return (
    <div className="flex h-screen overflow-hidden bg-canvas">
      {/* Desktop sidebar */}
      <aside className="hidden w-60 shrink-0 border-r border-line bg-canvas lg:block">{nav}</aside>

      {/* Mobile sidebar */}
      {navOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={() => setNavOpen(false)} />
          <aside className="absolute left-0 top-0 h-full w-64 border-r border-line bg-canvas">{nav}</aside>
        </div>
      )}

      {/* Command palette */}
      {paletteOpen && <CommandPalette onClose={() => setPaletteOpen(false)} />}

      {/* Main column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-surface px-4 sm:px-6">
          <button className="icon-btn lg:hidden" onClick={() => setNavOpen(true)} aria-label="Open navigation">
            <Icons.menu width={18} height={18} />
          </button>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[12px] text-muted">
              <span className="font-medium text-ink/80">{user.organization?.name}</span>
              <span className="mx-2 text-muted/50">/</span>
              Trade Finance Document Auditing
            </p>
          </div>
          <button
            onClick={() => setPaletteOpen(true)}
            className="hidden h-8 items-center gap-2 rounded-md border border-line bg-surface-elevated px-2.5 text-[12px] text-muted transition-colors hover:border-white/20 hover:text-ink md:inline-flex"
            aria-label="Open command palette"
          >
            <Icons.search width={14} height={14} />
            <span>Search…</span>
            <kbd className="rounded border border-line bg-interactive px-1.5 py-0.5 font-mono text-[10px] text-muted">⌘K</kbd>
          </button>
          {/* Interactive Product Tour Button */}
          <button
            onClick={startTour}
            className="h-8 items-center gap-1.5 rounded-md border border-line bg-surface-elevated px-2.5 text-[12px] font-medium text-muted hover:border-accent/50 hover:text-ink transition-colors inline-flex"
            title="Start Interactive Product Tour (Esc to exit)"
            aria-label="Start interactive product tour"
          >
            <Icons.sparkles width={13} height={13} className="text-accent" />
            <span className="hidden sm:inline">Product Tour</span>
          </button>
          <Link href="/audits/new" className="btn-primary h-8 text-[12px]" data-tour="new-audit-header">
            <Icons.plus width={15} height={15} />
            <span className="hidden sm:inline">New Audit</span>
          </Link>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}

function CommandPalette({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<AuditSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  const navMatches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return NAV;
    return NAV.filter((n) => `${n.label} ${n.hint}`.toLowerCase().includes(q));
  }, [query]);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) {
      setResults([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    const handle = setTimeout(() => {
      api
        .get<ListResponse<AuditSummary>>(`/api/v1/audits?search=${encodeURIComponent(q)}&page_size=6`)
        .then((res) => setResults(res.items))
        .catch(() => setResults([]))
        .finally(() => setLoading(false));
    }, 180);
    return () => clearTimeout(handle);
  }, [query]);

  const flat = useMemo(
    () => [
      ...navMatches.map((n) => ({ kind: "nav" as const, id: n.href, label: n.label, hint: n.hint, href: n.href })),
      ...results.map((a) => ({
        kind: "audit" as const,
        id: a.id,
        label: a.reference,
        hint: [a.lc_number, a.beneficiary].filter(Boolean).join(" · ") || "Audit",
        href: `/audits/${a.id}`,
      })),
    ],
    [navMatches, results]
  );

  useEffect(() => {
    setActive(0);
  }, [flat.length]);

  const go = useCallback(
    (href: string) => {
      onClose();
      router.push(href);
    },
    [onClose, router]
  );

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Command palette">
      <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={onClose} />
      <div className="absolute left-1/2 top-[14vh] w-[min(560px,calc(100vw-2rem))] -translate-x-1/2 overflow-hidden rounded-lg border border-line bg-surface-elevated shadow-overlay">
        <div className="flex items-center gap-3 border-b border-line px-4">
          <Icons.search width={17} height={17} className="shrink-0 text-muted" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(i + 1, flat.length - 1)); }
              else if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(i - 1, 0)); }
              else if (e.key === "Enter" && flat[active]) go(flat[active].href);
            }}
            placeholder="Search audits, pages, LC references…"
            aria-label="Search audits and navigation"
            className="h-[52px] w-full bg-transparent py-4 text-[14px] text-ink outline-none placeholder-muted"
          />
          {loading && <Spinner className="h-4 w-4 shrink-0" />}
          <kbd className="shrink-0 rounded border border-line bg-interactive px-1.5 py-0.5 font-mono text-[10px] text-muted">ESC</kbd>
        </div>
        <div ref={listRef} className="max-h-[52vh] overflow-y-auto p-2" role="listbox" aria-label="Results">
          {flat.length === 0 ? (
            <p className="px-3 py-6 text-center text-[12px] text-muted">No matches{query.trim() ? ` for “${query.trim()}”` : ""}.</p>
          ) : (
            flat.map((item, i) => (
              <button
                key={`${item.kind}-${item.id}`}
                role="option"
                aria-selected={i === active}
                onClick={() => go(item.href)}
                onMouseEnter={() => setActive(i)}
                className={`flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-left transition-colors duration-100 ${
                  i === active ? "bg-accent/15 text-ink" : "text-muted"
                }`}
              >
                {item.kind === "nav" ? (
                  <Icons.chevronRight width={14} height={14} className="shrink-0 text-accent" aria-hidden="true" />
                ) : (
                  <Icons.audits width={14} height={14} className="shrink-0 text-info" aria-hidden="true" />
                )}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[13px] font-medium">{item.label}</span>
                  <span className="block truncate text-[11px] text-muted">{item.hint}</span>
                </span>
                <span className="shrink-0 text-[10px] font-medium uppercase tracking-wider text-muted/70">{item.kind === "nav" ? "Page" : "Audit"}</span>
              </button>
            ))
          )}
        </div>
        <div className="flex items-center gap-4 border-t border-line px-4 py-2 text-[10px] text-muted">
          <span><kbd className="rounded border border-line bg-interactive px-1 font-mono">↑↓</kbd> navigate</span>
          <span><kbd className="rounded border border-line bg-interactive px-1 font-mono">↵</kbd> open</span>
          <span className="ml-auto">{results.length} audit{results.length === 1 ? "" : "s"} matched</span>
        </div>
      </div>
    </div>
  );
}
