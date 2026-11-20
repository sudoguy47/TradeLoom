"use client";

import React from "react";
import Link from "next/link";
import { TradeLoomSymbol } from "@/components/TradeLoomLogo";

interface RestrictedDocsNoticeProps {
  message: string;
  scheduledStart: string | null;
  scheduledEnd: string | null;
  isPublic: boolean;
  onRefresh: () => void;
  loading: boolean;
}

export function RestrictedDocsNotice({
  message,
  scheduledStart,
  scheduledEnd,
  isPublic,
  onRefresh,
  loading,
}: RestrictedDocsNoticeProps) {
  const formatDate = (isoString: string | null) => {
    if (!isoString) return "Unscheduled";
    try {
      const d = new Date(isoString);
      return d.toLocaleDateString("en-US", {
        month: "long",
        day: "numeric",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        timeZoneName: "short",
      });
    } catch {
      return isoString;
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-canvas px-4 py-12 text-ink">
      <div className="w-full max-w-lg rounded-xl border border-line bg-surface p-6 sm:p-8 shadow-lg">
        {/* Header Icon */}
        <div className="flex items-center justify-between border-b border-line pb-5">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-[#16A6A0]/30 bg-[#0e171b] p-1.5 shadow-sm">
              <TradeLoomSymbol size={24} />
            </div>
            <div>
              <h1 className="text-[17px] font-semibold tracking-tight text-ink">
                TradeLoom Documentation & Pitch Deck
              </h1>
              <p className="text-[11px] font-mono uppercase tracking-widest text-muted">
                Access Control & Availability
              </p>
            </div>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-warning/30 bg-warning/10 px-2.5 py-0.5 text-[11px] font-mono font-medium text-warning">
            <span className="h-1.5 w-1.5 rounded-full bg-warning animate-pulse" />
            Scheduled
          </span>
        </div>

        {/* Status Notice */}
        <div className="mt-6 rounded-lg border border-line bg-surface-elevated p-4">
          <p className="text-[13px] font-medium leading-relaxed text-ink/90">
            {message || "Documentation is currently restricted according to the administrative schedule."}
          </p>

          <div className="mt-4 space-y-2 border-t border-line/60 pt-3 text-[12px] font-mono">
            <div className="flex items-center justify-between">
              <span className="text-muted">Public Schedule Window:</span>
              <span className="text-ink">
                {isPublic ? "Active Window" : "Administrator Embargo"}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted">Scheduled Opens:</span>
              <span className="text-ink tabular-nums">{formatDate(scheduledStart)}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-muted">Scheduled Closes:</span>
              <span className="text-ink tabular-nums">{formatDate(scheduledEnd)}</span>
            </div>
          </div>
        </div>

        {/* Hackathon / Judging note */}
        <div className="mt-5 text-[12px] leading-relaxed text-muted">
          <p>
            <strong className="text-ink font-medium">Evaluation Notice:</strong> This portal contains the confidential YC-style pitch deck, full technical whitepaper, and live system telemetry. Public access is synchronized with judging and investor review periods (default window: June 10 – June 14, 2026).
          </p>
        </div>

        {/* Action Controls */}
        <div className="mt-6 flex flex-col sm:flex-row items-center gap-3">
          <Link
            href="/login?redirect=/docs"
            className="w-full sm:flex-1 rounded-md bg-accent px-4 py-2.5 text-center text-[13px] font-medium text-white transition-colors hover:bg-accent-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
          >
            Admin Sign In to Preview
          </Link>

          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="w-full sm:w-auto rounded-md border border-line bg-surface px-4 py-2.5 text-[13px] font-medium text-ink transition-colors hover:bg-white/5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50"
          >
            {loading ? "Checking..." : "Refresh Status"}
          </button>
        </div>

        <div className="mt-6 border-t border-line/60 pt-4 text-center">
          <Link
            href="/dashboard"
            className="text-[12px] text-muted hover:text-ink transition-colors"
          >
            Return to TradeLoom Application &rarr;
          </Link>
        </div>
      </div>
    </div>
  );
}