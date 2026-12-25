"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { api } from "@/lib/api";
import { Icons } from "@/components/Icons";
import { TradeLoomSymbol } from "@/components/TradeLoomLogo";
import { Spinner } from "@/components/ConfidenceBar";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      // Generic response by design (no account enumeration): always show the
      // same confirmation whether or not the email exists.
      await api.post("/api/v1/auth/forgot-password", { email: email.trim() });
    } catch {
      // Swallow transport errors behind the same generic confirmation.
    } finally {
      setSubmitting(false);
      setSent(true);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-5 py-10 text-ink">
      <div className="w-full max-w-[400px]">
        <Link href="/login" className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-line bg-surface-elevated p-1.5 shadow-card">
            <TradeLoomSymbol size={24} />
          </div>
          <span className="text-[16px] font-semibold tracking-[-0.02em]">TradeLoom</span>
        </Link>

        <h1 className="mt-10 text-[24px] font-semibold tracking-[-0.03em]">Forgot password</h1>
        <p className="mt-1.5 text-[13px] leading-5 text-muted">
          Enter your account email and we&apos;ll send you a link to reset your password. The link expires in 30 minutes.
        </p>

        {sent ? (
          <div role="status" className="mt-7 flex items-start gap-2 rounded-md border border-ok/30 bg-ok/10 px-3 py-2.5 text-[13px] leading-5 text-[#7fd3a5]">
            <Icons.check width={15} height={15} className="mt-0.5 shrink-0" />
            <span>If an account exists for that email, reset instructions have been issued.</span>
          </div>
        ) : (
          <form onSubmit={onSubmit} className="mt-7 space-y-4">
            <div>
              <label htmlFor="email" className="label mb-2 block">Email</label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                autoFocus
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="input h-11"
                placeholder="you@company.com"
              />
            </div>
            <button type="submit" disabled={submitting} className="btn-primary h-11 w-full text-[14px]">
              {submitting ? (
                <>
                  <Spinner className="h-4 w-4 text-white" /> Sending…
                </>
              ) : (
                "Send reset link"
              )}
            </button>
          </form>
        )}

        <p className="mt-6 text-[13px] text-muted">
          Remembered it?{" "}
          <Link href="/login" className="font-medium text-[#a8b1f0] underline-offset-4 hover:underline">
            Back to sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
