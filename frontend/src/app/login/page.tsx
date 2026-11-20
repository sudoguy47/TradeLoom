"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import { getToken } from "@/lib/api";
import { Icons } from "@/components/Icons";
import { TradeLoomLogo, TradeLoomSymbol } from "@/components/TradeLoomLogo";
import { Spinner } from "@/components/ConfidenceBar";

export default function LoginPage() {
  const { user, login } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (getToken() && user) router.replace("/dashboard");
  }, [user, router]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(email.trim(), password);
      router.replace("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed.");
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen bg-canvas">
      {/* Brand panel */}
      <aside className="relative hidden w-[46%] flex-col justify-between overflow-hidden bg-canvas p-10 text-white lg:flex">
        {/* Subtle pattern */}
        <div
          aria-hidden
          className="pointer-events-none absolute inset-0 opacity-[0.07]"
          style={{
            backgroundImage:
              "repeating-linear-gradient(-45deg, #ffffff 0 1px, transparent 1px 26px)",
          }}
        />
        <div className="relative">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-[#16A6A0]/30 bg-[#0e171b] p-1.5 shadow-sm">
              <TradeLoomSymbol size={28} />
            </div>
            <div>
              <p className="text-[18px] font-bold tracking-tight text-white">TradeLoom</p>
              <p className="text-[10px] font-semibold uppercase tracking-[0.22em] text-[#36B98A]">UCP-600 Audit</p>
            </div>
          </div>
        </div>

        <div className="relative max-w-md">
          <p className="text-[11px] font-semibold uppercase tracking-[0.24em] text-brand-200/70">Built for Bangladesh RMG &amp; Export</p>
          <h1 className="mt-3 text-[32px] font-bold leading-[1.15] tracking-tight text-white">
            Catch document discrepancies before the bank does.
          </h1>
          <p className="mt-4 text-[14px] leading-6 text-brand-100/80">
            Upload the LC, commercial invoice and packing list. TradeLoom extracts the fields,
            normalizes them, runs UCP 600 / ISBP checks with document-level evidence, and drafts
            your audit report — all under human review.
          </p>
          <ul className="mt-8 space-y-3 text-[13px] text-ink/80">
            {[
              "Cross-document comparison: quantity, amount, currency, parties, goods, dates",
              "Evidence-backed findings with rule references — never a black box",
              "Original documents are never altered; corrections stay drafts",
            ].map((item) => (
              <li key={item} className="flex items-start gap-2.5">
                <Icons.check width={16} height={16} className="mt-0.5 shrink-0 text-emerald-400" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>

        <div className="relative">
          <p className="text-[11px] leading-5 text-muted">
            TradeLoom is an AI-assisted examination tool. It does not approve, refuse or settle any
            presentation. Final decisions rest with the authorized examiner.
          </p>
        </div>
      </aside>

      {/* Form panel */}
      <main className="flex flex-1 items-center justify-center px-5 py-10">
        <div className="w-full max-w-[420px]">
          <div className="mb-8 flex items-center gap-3 lg:hidden">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#16A6A0]/30 bg-[#0e171b] p-1.5 shadow-sm">
              <TradeLoomSymbol size={24} />
            </div>
            <div>
              <p className="text-[16px] font-bold text-ink">TradeLoom UCP-600</p>
              <p className="text-[10px] uppercase tracking-[0.2em] text-[#36B98A]">Trade Finance Audit</p>
            </div>
          </div>

          <h2 className="text-[24px] font-bold tracking-tight text-ink">Sign in</h2>
          <p className="mt-1 text-[13px] text-muted">Access your organization&apos;s audit workspace.</p>

          <form onSubmit={onSubmit} className="mt-7 space-y-4">
            <div>
              <label htmlFor="email" className="label mb-1.5 block">Email</label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="input h-10"
                placeholder="you@company.com"
              />
            </div>
            <div>
              <label htmlFor="password" className="label mb-1.5 block">Password</label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="input h-10"
                placeholder="••••••••"
              />
            </div>

            {error && (
              <div role="alert" className="flex items-start gap-2 rounded-lg border border-[#eb5757]/30 bg-[#eb5757]/10 px-3 py-2.5 text-[12px] leading-5 text-[#f0a3a3]">
                <Icons.alert width={15} height={15} className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <button type="submit" disabled={submitting} className="btn-primary h-11 w-full text-[14px]">
              {submitting ? <Spinner className="h-4 w-4 text-white" /> : "Sign in"}
            </button>
          </form>

          <div className="mt-6 rounded-xl border border-accent/25 bg-accent/10/60 p-4">
            <p className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-[#a8b1f0]">
              <Icons.info width={13} height={13} /> Demo workspace
            </p>
            <div className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[12px] text-ink/80">
              <span className="font-medium text-muted">Owner</span>
              <code className="text-[#a8b1f0]">demo@tradeloom.app · Demo@1234</code>
              <span className="font-medium text-muted">Auditor</span>
              <code className="text-[#a8b1f0]">auditor@tradeloom.app · Demo@1234</code>
            </div>
            <button
              type="button"
              className="btn-secondary mt-3 h-8 w-full text-[12px]"
              onClick={() => { setEmail("demo@tradeloom.app"); setPassword("Demo@1234"); setError(null); }}
            >
              Fill demo credentials
            </button>
          </div>

          <p className="mt-6 text-center text-[13px] text-muted">
            New to TradeLoom?{" "}
            <Link href="/register" className="font-semibold text-[#a8b1f0] hover:text-[#a8b1f0] hover:underline">
              Create your organization
            </Link>
          </p>
        </div>
      </main>
    </div>
  );
}
