"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, KeyboardEvent, useEffect, useState } from "react";
import { useAuth } from "@/lib/auth";
import { getToken } from "@/lib/api";
import { Icons } from "@/components/Icons";
import { TradeLoomLogo } from "@/components/TradeLoomLogo";
import { Spinner } from "@/components/ConfidenceBar";

const DEMO_EMAIL = "demo@tradeloom.app";
const DEMO_PASSWORD = "Demo@1234";
const THEME_KEY = "tradeloom_login_theme";

/*
 * Sign-in — editorial layout with a light/dark toggle (top-right).
 * Light (default): paper #f6f5f0, ink #111318 (17.0:1), brand teal #0e7a76 (4.7:1).
 * Dark: canvas #08090a, ink #f7f8f8 (18.7:1), logo teal #16A6A0 (6.6:1), muted #9297a1 (6.8:1).
 * Preference persists in localStorage; logic unchanged: POST /auth/login, demo fill, register link.
 */
export default function LoginPage() {
  const { user, login, completeMfa } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [mfaCode, setMfaCode] = useState("");
  const [dark, setDark] = useState(false);

  useEffect(() => {
    if (getToken() && user) router.replace("/dashboard");
  }, [user, router]);

  useEffect(() => {
    if (window.localStorage.getItem(THEME_KEY) === "dark") setDark(true);
  }, []);

  function toggleTheme() {
    setDark((v) => {
      const next = !v;
      window.localStorage.setItem(THEME_KEY, next ? "dark" : "light");
      return next;
    });
  }

  function fillDemo() {
    setEmail(DEMO_EMAIL);
    setPassword(DEMO_PASSWORD);
    setError(null);
  }

  function trackCapsLock(e: KeyboardEvent<HTMLInputElement>) {
    setCapsLock(e.nativeEvent.getModifierState?.("CapsLock") ?? false);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await login(email.trim(), password);
      if (res.mfa_required) {
        setMfaToken(res.mfa_token);
        setSubmitting(false);
        return;
      }
      router.replace("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed.");
      setSubmitting(false);
    }
  }

  async function onMfaSubmit(e: FormEvent) {
    e.preventDefault();
    if (!mfaToken) return;
    setError(null);
    setSubmitting(true);
    try {
      await completeMfa(mfaToken, mfaCode.trim());
      router.replace("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed.");
      setSubmitting(false);
    }
  }

  const underlineField = dark
    ? "border-b border-white/25 transition-colors duration-150 ease-unslop focus-within:border-[#f7f8f8] motion-reduce:transition-none"
    : "border-b border-[#9ba0a8] transition-colors duration-150 ease-unslop focus-within:border-[#111318] motion-reduce:transition-none";
  const textInput = dark
    ? "h-11 w-full bg-transparent text-[15px] text-[#f7f8f8] placeholder-[#7d828b] outline-none focus-visible:outline-none"
    : "h-11 w-full bg-transparent text-[15px] text-[#111318] placeholder-[#9ba0a8] outline-none focus-visible:outline-none";
  const labelClass = `mb-5 block text-[13px] ${dark ? "text-[#9297a1]" : "text-[#62666f]"}`;
  const accentClass = dark ? "text-[#16A6A0]" : "text-[#0e7a76]";

  return (
    <div
      className={`flex min-h-screen flex-col px-6 transition-colors duration-150 ease-unslop motion-reduce:transition-none sm:px-12 lg:px-20 xl:px-24 ${
        dark ? "bg-[#08090a] text-[#f7f8f8]" : "bg-[#f6f5f0] text-[#111318]"
      }`}
    >
      <header className="flex items-start justify-between gap-4 pt-8 sm:pt-10">
        <TradeLoomLogo
          width={212}
          textColor={dark ? "#f7f8f8" : "#111318"}
          aria-label="TradeLoom"
          className="shrink-0"
        />
        <button
          type="button"
          onClick={toggleTheme}
          aria-pressed={dark}
          aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
          className={`inline-flex h-9 shrink-0 items-center gap-2 rounded-md border px-3 text-[12.5px] font-medium transition-colors duration-150 ease-unslop motion-reduce:transition-none ${
            dark
              ? "border-white/20 text-[#f7f8f8] hover:bg-white/5"
              : "border-[#111318]/25 text-[#111318] hover:bg-[#111318]/5"
          }`}
        >
          {dark ? <Icons.sun width={15} height={15} /> : <Icons.moon width={15} height={15} />}
          {dark ? "Light mode" : "Dark mode"}
        </button>
      </header>

      <div className="grid flex-1 gap-16 pt-14 md:grid-cols-2 md:gap-12 lg:pt-20 xl:gap-20">
        {/* Brand statement */}
        <div>
          <h1 className="serif-display text-[clamp(2.4rem,5.5vw,6.5rem)] font-medium leading-[1.04]">
            <span className="block">Every Document.</span>
            <span className={`block italic ${accentClass}`}>Every Detail.</span>
            <span className="block">Verified.</span>
          </h1>
          <p className={`mt-10 max-w-[500px] text-[15px] leading-7 ${dark ? "text-[#9297a1]" : "text-[#4c5058]"}`}>
            Intelligent document verification and compliance for global trade.
          </p>
          <p
            className={`mt-6 text-[11px] font-medium uppercase tracking-[0.18em] ${
              dark ? "text-[#9297a1]" : "text-[#62666f]"
            }`}
          >
            Verify with confidence. Trade with clarity.
          </p>
        </div>

        {/* Sign-in form */}
        <main className="md:pt-10 lg:pt-16">
          <div className={`border-t-2 pt-6 ${dark ? "border-[#f7f8f8]" : "border-[#111318]"}`}>
            <h2 className="serif-display text-[clamp(1.9rem,3vw,2.75rem)] font-medium leading-none">Sign in</h2>
          </div>

          {mfaToken ? (
            <form onSubmit={onMfaSubmit} className="mt-10 space-y-5">
              <div>
                <label htmlFor="mfaCode" className={labelClass}>
                  Verification code
                </label>
                <p className={`mb-3 text-[12px] leading-5 ${dark ? "text-[#9297a1]" : "text-[#5f636b]"}`}>
                  Enter the 6-digit code from your authenticator app, or one of your recovery codes.
                </p>
                <div className={underlineField}>
                  <input
                    id="mfaCode"
                    type="text"
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    autoFocus
                    required
                    value={mfaCode}
                    onChange={(e) => setMfaCode(e.target.value)}
                    className={textInput}
                    placeholder="123456"
                  />
                </div>
              </div>
              {error && (
                <div
                  role="alert"
                  className={`flex items-start gap-2 border px-3 py-2.5 text-[13px] leading-5 ${
                    dark
                      ? "border-[#eb5757]/30 bg-[#eb5757]/10 text-[#f0a3a3]"
                      : "border-[#912018]/25 bg-[#912018]/5 text-[#912018]"
                  }`}
                >
                  <Icons.alert width={15} height={15} className="mt-0.5 shrink-0" />
                  <span>{error}</span>
                </div>
              )}
              <button
                type="submit"
                disabled={submitting}
                className={`inline-flex h-[52px] w-full items-center justify-center gap-2 px-4 text-[15px] font-medium transition-colors duration-150 ease-unslop disabled:cursor-not-allowed disabled:opacity-60 motion-reduce:transition-none ${
                  dark
                    ? "bg-[#f7f8f8] text-[#0b0d12] hover:bg-white/85"
                    : "bg-[#0b0d12] text-white hover:bg-[#262a32]"
                }`}
              >
                {submitting ? (
                  <>
                    <Spinner className={`h-4 w-4 ${dark ? "text-[#0b0d12]" : "text-white"}`} /> Verifying…
                  </>
                ) : (
                  "Verify & sign in"
                )}
              </button>
              <button
                type="button"
                onClick={() => { setMfaToken(null); setMfaCode(""); setError(null); }}
                className={`text-[13px] font-medium underline underline-offset-4 ${dark ? "text-[#9297a1] hover:text-[#f7f8f8]" : "text-[#5f636b] hover:text-[#111318]"}`}
              >
                Back to sign in
              </button>
            </form>
          ) : (
          <form onSubmit={onSubmit} className="mt-10 space-y-9" noValidate={false}>
            <div>
              <label htmlFor="email" className={labelClass}>
                Email
              </label>
              <div className={underlineField}>
                <input
                  id="email"
                  type="email"
                  autoComplete="email"
                  autoFocus
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className={textInput}
                />
              </div>
            </div>

            <div>
              <label htmlFor="password" className={labelClass}>
                Password
              </label>
              <div className={`relative ${underlineField}`}>
                <input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  onKeyDown={trackCapsLock}
                  onKeyUp={trackCapsLock}
                  onBlur={() => setCapsLock(false)}
                  className={`${textInput} pr-16`}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-pressed={showPassword}
                  aria-controls="password"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className={`absolute bottom-2.5 right-0 flex h-8 items-center gap-1.5 text-[12px] font-medium transition-colors duration-150 ease-unslop motion-reduce:transition-none ${
                    dark ? "text-[#9297a1] hover:text-[#f7f8f8]" : "text-[#62666f] hover:text-[#111318]"
                  }`}
                >
                  {showPassword ? <Icons.eyeOff width={15} height={15} /> : <Icons.eye width={15} height={15} />}
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
              {capsLock && (
                <p
                  role="status"
                  className={`mt-2.5 flex items-center gap-1.5 text-[12px] ${dark ? "text-[#e3c878]" : "text-[#8a6108]"}`}
                >
                  <Icons.alert width={13} height={13} /> Caps Lock is on
                </p>
              )}
            </div>

            {error && (
              <div
                role="alert"
                className={`flex items-start gap-2 border px-3 py-2.5 text-[13px] leading-5 ${
                  dark
                    ? "border-[#eb5757]/30 bg-[#eb5757]/10 text-[#f0a3a3]"
                    : "border-[#912018]/25 bg-[#912018]/5 text-[#912018]"
                }`}
              >
                <Icons.alert width={15} height={15} className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <div className="grid grid-cols-2 gap-3 pt-1">
              <button
                type="submit"
                disabled={submitting}
                className={`inline-flex h-[52px] items-center justify-center gap-2 px-4 text-[15px] font-medium transition-colors duration-150 ease-unslop disabled:cursor-not-allowed disabled:opacity-60 motion-reduce:transition-none ${
                  dark
                    ? "bg-[#f7f8f8] text-[#0b0d12] hover:bg-white/85"
                    : "bg-[#0b0d12] text-white hover:bg-[#262a32]"
                }`}
              >
                {submitting ? (
                  <>
                    <Spinner className={`h-4 w-4 ${dark ? "text-[#0b0d12]" : "text-white"}`} /> Signing in…
                  </>
                ) : (
                  "Sign in"
                )}
              </button>
              <button
                type="button"
                onClick={fillDemo}
                className={`inline-flex h-[52px] items-center justify-center border bg-transparent px-4 text-[15px] font-medium transition-colors duration-150 ease-unslop disabled:cursor-not-allowed disabled:opacity-60 motion-reduce:transition-none ${
                  dark
                    ? "border-white/30 text-[#f7f8f8] hover:bg-white/5"
                    : "border-[#111318]/80 text-[#111318] hover:bg-[#111318]/5"
                }`}
              >
                Use demo account
              </button>
            </div>
          </form>
          )}

          <p className={`mt-4 text-[13px] ${dark ? "text-[#9297a1]" : "text-[#5f636b]"}`}>
            <Link
              href="/forgot-password"
              className={`font-medium underline underline-offset-4 ${
                dark ? "text-[#f7f8f8] hover:text-[#16A6A0]" : "text-[#111318] hover:text-[#0e7a76]"
              }`}
            >
              Forgot your password?
            </Link>
          </p>

          <p className={`mt-7 text-[13px] ${dark ? "text-[#9297a1]" : "text-[#5f636b]"}`}>
            New to TradeLoom?{" "}
            <Link
              href="/register"
              className={`font-medium underline underline-offset-4 ${
                dark ? "text-[#f7f8f8] hover:text-[#16A6A0]" : "text-[#111318] hover:text-[#0e7a76]"
              }`}
            >
              Create your organization
            </Link>
          </p>
        </main>
      </div>

      <footer className="pb-8 pt-16 sm:pb-10">
        <p className={`max-w-[760px] text-[12.5px] leading-5 ${dark ? "text-[#9297a1]" : "text-[#5f636b]"}`}>
          AI-assisted examination tool. It does not approve, refuse or settle any presentation. Final
          decisions rest with the authorized examiner.
        </p>
      </footer>
    </div>
  );
}
