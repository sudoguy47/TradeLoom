"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import { getToken } from "@/lib/api";
import { Icons } from "@/components/Icons";
import { TradeLoomSymbol } from "@/components/TradeLoomLogo";
import { Spinner } from "@/components/ConfidenceBar";

export default function RegisterPage() {
  const { user, register } = useAuth();
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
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
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    setSubmitting(true);
    try {
      await register(fullName.trim(), email.trim(), password, orgName.trim());
      router.replace("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed.");
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4 py-10">
      <div className="w-full max-w-[440px]">
        <Link href="/login" className="mb-6 inline-flex items-center gap-1.5 text-[12px] font-medium text-muted hover:text-[#a8b1f0]">
          <Icons.chevronRight width={14} height={14} className="rotate-180" />
          Back to sign in
        </Link>

        <div className="card p-7">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#16A6A0]/30 bg-[#0e171b] p-1.5 shadow-sm">
              <TradeLoomSymbol size={24} />
            </div>
            <div>
              <h1 className="text-[18px] font-bold tracking-tight text-ink">Create your workspace</h1>
              <p className="text-[11px] text-muted">You become the organization owner.</p>
            </div>
          </div>

          <form onSubmit={onSubmit} className="mt-6 space-y-4">
            <div>
              <label htmlFor="fullName" className="label mb-1.5 block">Full name</label>
              <input id="fullName" required value={fullName} onChange={(e) => setFullName(e.target.value)}
                className="input h-10" placeholder="Nusrat Jahan" autoComplete="name" />
            </div>
            <div>
              <label htmlFor="orgName" className="label mb-1.5 block">Organization / Company</label>
              <input id="orgName" required value={orgName} onChange={(e) => setOrgName(e.target.value)}
                className="input h-10" placeholder="Apex Garments Ltd" autoComplete="organization" />
            </div>
            <div>
              <label htmlFor="email" className="label mb-1.5 block">Work email</label>
              <input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)}
                className="input h-10" placeholder="you@company.com" autoComplete="email" />
            </div>
            <div>
              <label htmlFor="password" className="label mb-1.5 block">Password</label>
              <input id="password" type="password" required value={password} onChange={(e) => setPassword(e.target.value)}
                className="input h-10" placeholder="Minimum 8 characters" autoComplete="new-password" />
            </div>

            {error && (
              <div role="alert" className="flex items-start gap-2 rounded-lg border border-[#eb5757]/30 bg-[#eb5757]/10 px-3 py-2.5 text-[12px] leading-5 text-[#f0a3a3]">
                <Icons.alert width={15} height={15} className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <button type="submit" disabled={submitting} className="btn-primary h-11 w-full text-[14px]">
              {submitting ? <Spinner className="h-4 w-4 text-white" /> : "Create organization"}
            </button>
          </form>

          <p className="mt-5 border-t border-line pt-4 text-[11px] leading-5 text-muted">
            By creating a workspace you accept that uploaded documents are processed by TradeLoom&apos;s
            extraction pipeline. See Settings → Data &amp; retention once signed in.
          </p>
        </div>
      </div>
    </div>
  );
}
