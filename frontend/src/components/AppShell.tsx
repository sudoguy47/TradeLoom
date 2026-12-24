"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Archivo } from "next/font/google";
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "@/lib/auth";
import { useTour } from "./TourGuide";
import { Icons } from "./Icons";
import { Spinner } from "./ConfidenceBar";
import { api } from "@/lib/api";
import type { AuditSummary, DashboardData, ListResponse } from "@/lib/types";

// Archivo is used only inside the sidebar (see SidebarNav).
const archivo = Archivo({ subsets: ["latin"], weight: ["400", "500", "700"], display: "swap" });

// Groups are separated by spacing only (gapBefore = 22px). `hint` is kept for the command palette.
const NAV: { href: string; label: string; hint: string; icon: typeof Icons.dashboard; gapBefore?: boolean; pendingKey?: "audits" | "notifications" }[] = [
  { href: "/dashboard", label: "Dashboard", hint: "Analytics & KPIs", icon: Icons.dashboard },
  { href: "/audits", label: "Audits", hint: "LC examinations", icon: Icons.audits, pendingKey: "audits" },
  { href: "/documents", label: "Documents", hint: "Uploaded evidence", icon: Icons.documents },
  { href: "/reports", label: "Reports", hint: "PDF & JSON outputs", icon: Icons.reports, gapBefore: true },
  { href: "/eval-lab", label: "Eval Lab", hint: "AI benchmarks & SFT", icon: Icons.flask },
  { href: "/notifications", label: "Notifications", hint: "Email & n8n alerts", icon: Icons.bell, gapBefore: true, pendingKey: "notifications" },
  { href: "/team", label: "Team", hint: "Roles & invites", icon: Icons.team },
  { href: "/settings", label: "Settings", hint: "Org & AI integration", icon: Icons.sliders },
  { href: "/docs", label: "Docs & Pitch Deck", hint: "YC deck & architecture", icon: Icons.monitor, gapBefore: true },
];

type PendingCounts = { audits: number | null; notifications: number | null };

function SidebarNav({ userName, roleLabel, orgName, onLogout, counts }: {
  userName: string;
  roleLabel: string;
  orgName?: string;
  onLogout: () => void;
  counts: PendingCounts;
}) {
  const pathname = usePathname();
  const linkRefs = useRef(new Map<string, HTMLAnchorElement>());
  const tabRef = useRef<HTMLSpanElement>(null);
  const [tabPlaced, setTabPlaced] = useState(false);
  const activeHref = NAV.find((n) => pathname === n.href || pathname.startsWith(n.href + "/"))?.href;

  const placeTab = useCallback(() => {
    const el = activeHref ? linkRefs.current.get(activeHref) : undefined;
    if (el && tabRef.current) {
      tabRef.current.style.transform = `translateY(${el.offsetTop}px)`;
    }
  }, [activeHref]);

  useLayoutEffect(() => {
    placeTab();
    const raf = requestAnimationFrame(() => setTabPlaced(true));
    return () => cancelAnimationFrame(raf);
  }, [placeTab]);

  useEffect(() => {
    const onResize = () => placeTab();
    window.addEventListener("resize", onResize);
    document.fonts?.ready.then(() => placeTab()).catch(() => undefined);
    return () => window.removeEventListener("resize", onResize);
  }, [placeTab]);

  return (
    <nav className={`flex h-full flex-col gap-9 pb-5 pl-4 text-[#f7f8f8] ${archivo.className}`} aria-label="Primary navigation">
      <Link
        href="/dashboard"
        prefetch={true}
        className="block pr-[18px] transition-opacity hover:opacity-90 focus-visible:outline-2 focus-visible:outline-[#5e6ad2] focus-visible:outline-offset-[-4px]"
      >
        <span className="text-[23px] font-bold leading-tight">TradeLoom</span>
        <span className="block text-[12px] font-normal leading-snug text-[#9297a1]">
          UCP 600 audit{orgName ? ` for ${orgName}` : ""}
        </span>
      </Link>

      <div className="relative flex-1" data-tour="sidebar-nav">
        <span
          ref={tabRef}
          aria-hidden="true"
          className={`tl-sidebar-tab pointer-events-none absolute left-0 right-0 top-0 h-[42px] rounded-l-[21px] bg-[#08090a] ${
            tabPlaced ? "transition-transform duration-[350ms] ease-[cubic-bezier(.3,1.25,.5,1)] motion-reduce:transition-none" : ""
          } ${activeHref ? "" : "opacity-0"}`}
        />
        <ul className="relative">
          {NAV.map((item) => {
            const active = item.href === activeHref;
            const count = item.pendingKey ? counts[item.pendingKey] : null;
            const Icon = item.icon;
            return (
              <li key={item.href} className={item.gapBefore ? "mt-[22px]" : undefined}>
                <Link
                  ref={(el) => {
                    if (el) linkRefs.current.set(item.href, el);
                    else linkRefs.current.delete(item.href);
                  }}
                  href={item.href}
                  prefetch={true}
                  data-tour={item.href === "/settings" ? "nav-settings-link" : undefined}
                  aria-current={active ? "page" : undefined}
                  className={`group flex h-[42px] items-center justify-between px-[18px] text-[15px] leading-[1.4] focus-visible:outline-2 focus-visible:outline-[#5e6ad2] focus-visible:outline-offset-[-4px] ${
                    active ? "font-bold text-[#f7f8f8]" : "font-normal text-[#9297a1] hover:text-[#f7f8f8]"
                  }`}
                >
                  <span className="flex items-center gap-3">
                    <Icon width={17} height={17} aria-hidden="true" className={`shrink-0 ${active ? "text-[#f7f8f8]" : "text-[#9297a1] group-hover:text-[#f7f8f8]"}`} />
                    <span>{item.label}</span>
                  </span>
                  {typeof count === "number" && count > 0 ? (
                    <>
                      <em aria-hidden="true" className="ml-2 -rotate-3 bg-[#f4d35e] px-1.5 text-[13px] font-bold not-italic leading-[1.4] text-[#161719]">{count}</em>
                      <span className="sr-only">({count} pending)</span>
                    </>
                  ) : null}
                </Link>
              </li>
            );
          })}
        </ul>
      </div>

      <div className="flex items-center gap-3 px-[18px]">
        <div className="min-w-0 flex-1 leading-tight">
          <p className="truncate text-[15px] font-medium text-[#f7f8f8]">{userName}</p>
          <span className="block text-[12px] font-normal text-[#9297a1]">{roleLabel}</span>
        </div>
        <button
          onClick={onLogout}
          title="Sign out"
          aria-label="Sign out"
          className="shrink-0 rounded-md p-2 text-[#9297a1] transition-colors duration-150 hover:text-[#f7f8f8] focus-visible:outline-2 focus-visible:outline-[#5e6ad2] focus-visible:outline-offset-[-4px]"
        >
          <svg viewBox="0 0 24 24" width={16} height={16} fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
            <path d="m16 17 5-5-5-5" />
            <path d="M21 12H9" />
          </svg>
        </button>
      </div>
    </nav>
  );
}

const ShellContext = createContext(false);

/**
 * Persistent workspace chrome. Rendered once by the (workspace) route-group
 * layout, so the sidebar/header survive client-side navigations instead of
 * remounting — with a flash and badge refetch — on every page change. Pages
 * that still wrap themselves in <AppShell> degrade to a pass-through.
 */
export default function AppShell({ children }: { children: React.ReactNode }) {
  const nested = useContext(ShellContext);
  if (nested) return <>{children}</>;
  return (
    <ShellContext.Provider value={true}>
      <AppShellInner>{children}</AppShellInner>
    </ShellContext.Provider>
  );
}

function AppShellInner({ children }: { children: React.ReactNode }) {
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

  const [pending, setPending] = useState<PendingCounts>({ audits: null, notifications: null });

  useEffect(() => {
    if (loading || !user) return;
    let cancelled = false;
    const loadCounts = () => {
      Promise.allSettled([
        api.get<DashboardData>("/api/v1/dashboard"),
        api.get<{ total: number }>("/api/v1/notifications?status=pending&page_size=1"),
      ]).then(([dash, notif]) => {
        if (cancelled) return;
        setPending({
          audits: dash.status === "fulfilled" ? dash.value.totals.review_required : null,
          notifications: notif.status === "fulfilled" ? notif.value.total : null,
        });
      });
    };
    loadCounts();
    // The shell persists across navigations, so refresh the badges quietly on
    // an interval instead of refetching both endpoints on every route change.
    const interval = window.setInterval(() => {
      if (!document.hidden) loadCounts();
    }, 60_000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, [loading, user]);

  if (loading || !user) {
    return (
      <div className="flex h-screen items-center justify-center bg-canvas">
        <Spinner className="h-8 w-8" />
      </div>
    );
  }

  const role = user.organization?.role ?? "auditor";
  const roleLabel = role.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());

  const sidebar = (
    <SidebarNav
      userName={user.full_name}
      roleLabel={roleLabel}
      orgName={user.organization?.name}
      onLogout={logout}
      counts={pending}
    />
  );

  return (
    <div className="flex h-screen overflow-hidden bg-canvas">
      {/* Desktop sidebar */}
      <aside className="hidden w-[236px] shrink-0 bg-[#161719] lg:block">{sidebar}</aside>

      {/* Mobile sidebar */}
      {navOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/70 backdrop-blur-sm" onClick={() => setNavOpen(false)} />
          <aside className="absolute left-0 top-0 h-full w-[236px] bg-[#161719]">{sidebar}</aside>
        </div>
      )}

      {/* Command palette */}
      {paletteOpen && <CommandPalette onClose={() => setPaletteOpen(false)} />}

      {/* Main column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-surface px-4 sm:px-6">
          <button className="icon-btn lg:hidden" onClick={() => setNavOpen(true)} aria-label="Open navigation" aria-expanded={navOpen}>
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
          <Link href="/audits/new" prefetch={true} className="btn-primary h-8 text-[12px]" data-tour="new-audit-header">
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
