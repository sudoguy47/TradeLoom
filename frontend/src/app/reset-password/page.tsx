"use client";

import Link from "next/link";
import { FormEvent, Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { Icons } from "@/components/Icons";
import { TradeLoomSymbol } from "@/components/TradeLoomLogo";
import { Spinner } from "@/components/ConfidenceBar";

function ResetPasswordForm() {
  const token = useSearchParams().get("token") ?? "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      await api.post("/api/v1/auth/reset-password", { token, new_password: password });
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reset failed.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="w-full max-w-[400px]">
      <Link href="/login" className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-line bg-surface-elevated p-1.5 shadow-card">
          <TradeLoomSymbol size={24} />
        </div>
        <span className="text-[16px] font-semibold tracking-[-0.02em]">TradeLoom</span>
      </Link>

      <h1 className="mt-10 text-[24px] font-semibold tracking-[-0.03em]">Set a new password</h1>
      <p className="mt-1.5 text-[13px] leading-5 text-muted">
        Minimum 8 characters. All existing sessions will be signed out after the change.
      </p>

      {done ? (
        <div role="status" className="mt-7 flex items-start gap-2 rounded-md border border-ok/30 bg-ok/10 px-3 py-2.5 text-[13px] leading-5 text-[#7fd3a5]">
          <Icons.check width={15} height={15} className="mt-0.5 shrink-0" />
          <span>
            Password updated.{" "}
            <Link href="/login" className="font-medium underline underline-offset-4">Sign in with your new password</Link>
          </span>
        </div>
      ) : (
        <form onSubmit={onSubmit} className="mt-7 space-y-4">
          <div>
            <label htmlFor="newPassword" className="label mb-2 block">New password</label>
            <input
              id="newPassword"
              type="password"
              autoComplete="new-password"
              autoFocus
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="input h-11"
            />
          </div>
          <div>
            <label htmlFor="confirmPassword" className="label mb-2 block">Confirm new password</label>
            <input
              id="confirmPassword"
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              className="input h-11"
            />
          </div>
          {error && (
            <div role="alert" className="flex items-start gap-2 rounded-md border border-danger/30 bg-danger/10 px-3 py-2.5 text-[13px] leading-5 text-[#f0a3a3]">
              <Icons.alert width={15} height={15} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}
          <button type="submit" disabled={submitting || !token} className="btn-primary h-11 w-full text-[14px]">
            {submitting ? (
              <>
                <Spinner className="h-4 w-4 text-white" /> Updating…
              </>
            ) : (
              "Update password"
            )}
          </button>
          {!token && (
            <p className="text-[12px] leading-5 text-muted">
              This page needs a reset link from your email.{" "}
              <Link href="/forgot-password" className="font-medium text-[#a8b1f0] underline-offset-4 hover:underline">
                Request a new one
              </Link>
            </p>
          )}
        </form>
      )}
    </div>
  );
}

export default function ResetPasswordPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-5 py-10 text-ink">
      <Suspense fallback={<Spinner className="h-8 w-8" />}>
        <ResetPasswordForm />
      </Suspense>
    </div>
  );
}
