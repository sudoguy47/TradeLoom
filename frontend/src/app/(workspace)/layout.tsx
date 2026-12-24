import AppShell from "@/components/AppShell";

/**
 * Workspace layout: the sidebar/header chrome lives here so Next.js preserves
 * it across client-side navigations (layouts do not remount). Previously each
 * page rendered its own <AppShell>, so every nav rebuilt the shell, refetched
 * badge counts, and flashed like a page reload. Route-group keeps URLs intact.
 * Pages still containing <AppShell> wrappers pass through via ShellContext.
 */
export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
