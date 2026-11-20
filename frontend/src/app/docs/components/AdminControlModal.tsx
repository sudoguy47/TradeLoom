"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";

interface DocsConfig {
  id?: string;
  is_public: boolean;
  scheduled_start: string | null;
  scheduled_end: string | null;
  allow_admin_preview: boolean;
  updated_at?: string | null;
}

interface AdminControlModalProps {
  isOpen: boolean;
  onClose: () => void;
  config: DocsConfig;
  onConfigUpdated: (newConfig: DocsConfig) => void;
}

export function AdminControlModal({
  isOpen,
  onClose,
  config,
  onConfigUpdated,
}: AdminControlModalProps) {
  const [isPublic, setIsPublic] = useState(config.is_public);
  const [allowAdminPreview, setAllowAdminPreview] = useState(config.allow_admin_preview ?? true);

  // Format ISO strings to YYYY-MM-DDTHH:mm for datetime-local input
  const toLocalInput = (iso: string | null) => {
    if (!iso) return "";
    try {
      const d = new Date(iso);
      const pad = (n: number) => String(n).padStart(2, "0");
      return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
    } catch {
      return "";
    }
  };

  const [startDate, setStartDate] = useState(toLocalInput(config.scheduled_start));
  const [endDate, setEndDate] = useState(toLocalInput(config.scheduled_end));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  if (!isOpen) return null;

  const handlePreset = (type: "default_hackathon" | "live_now" | "private_embargo") => {
    setError(null);
    setSuccess(null);
    if (type === "default_hackathon") {
      setIsPublic(true);
      setStartDate("2026-06-10T00:00");
      setEndDate("2026-06-14T23:59");
    } else if (type === "live_now") {
      setIsPublic(true);
      setStartDate("2026-01-01T00:00");
      setEndDate("2030-12-31T23:59");
    } else if (type === "private_embargo") {
      setIsPublic(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setSuccess(null);

    try {
      const payload: Record<string, any> = {
        is_public: isPublic,
        allow_admin_preview: allowAdminPreview,
        scheduled_start: startDate ? new Date(startDate).toISOString() : null,
        scheduled_end: endDate ? new Date(endDate).toISOString() : null,
      };

      const res = await api.put<{ status: string; message: string; config: DocsConfig }>(
        "/api/v1/docs/config",
        payload
      );

      setSuccess("Documentation configuration successfully saved!");
      onConfigUpdated(res.config);
      setTimeout(() => {
        onClose();
      }, 1200);
    } catch (err: any) {
      setError(err?.message || "Failed to update documentation configuration.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="relative w-full max-w-xl rounded-xl border border-line bg-surface p-6 shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-line pb-4">
          <div>
            <h2 className="text-[17px] font-semibold text-ink">
              Documentation Access Control & Scheduling
            </h2>
            <p className="text-[12px] text-muted">
              Configure public visibility, judging availability windows, and admin overrides.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1.5 text-muted hover:bg-white/5 hover:text-ink transition-colors"
          >
            <svg className="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {error && (
          <div className="mt-4 rounded-md border border-danger/30 bg-danger/10 px-3 py-2 text-[12px] text-danger">
            {error}
          </div>
        )}

        {success && (
          <div className="mt-4 rounded-md border border-success/30 bg-success/10 px-3 py-2 text-[12px] text-success">
            {success}
          </div>
        )}

        {/* Quick Presets */}
        <div className="mt-4">
          <label className="text-[11px] font-mono uppercase tracking-wider text-muted">
            Quick Configuration Presets
          </label>
          <div className="mt-2 grid grid-cols-1 sm:grid-cols-3 gap-2">
            <button
              type="button"
              onClick={() => handlePreset("default_hackathon")}
              className="rounded-md border border-line bg-surface-elevated px-2.5 py-2 text-left text-[11px] hover:border-line-elevated transition-colors"
            >
              <div className="font-semibold text-ink">Judging Window</div>
              <div className="text-[10px] text-muted">June 10 - June 14</div>
            </button>
            <button
              type="button"
              onClick={() => handlePreset("live_now")}
              className="rounded-md border border-line bg-surface-elevated px-2.5 py-2 text-left text-[11px] hover:border-line-elevated transition-colors"
            >
              <div className="font-semibold text-ink">Publish Live Now</div>
              <div className="text-[10px] text-muted">Always accessible</div>
            </button>
            <button
              type="button"
              onClick={() => handlePreset("private_embargo")}
              className="rounded-md border border-line bg-surface-elevated px-2.5 py-2 text-left text-[11px] hover:border-line-elevated transition-colors"
            >
              <div className="font-semibold text-ink">Private Embargo</div>
              <div className="text-[10px] text-muted">Admin-only view</div>
            </button>
          </div>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {/* Public Toggle */}
          <div className="flex items-center justify-between rounded-lg border border-line bg-surface-elevated p-3.5">
            <div>
              <div className="text-[13px] font-medium text-ink">Public Visibility Toggle</div>
              <div className="text-[11px] text-muted">
                When disabled, non-admins see the restricted access screen.
              </div>
            </div>
            <label className="relative inline-flex cursor-pointer items-center">
              <input
                type="checkbox"
                checked={isPublic}
                onChange={(e) => setIsPublic(e.target.checked)}
                className="peer sr-only"
              />
              <div className="peer h-5 w-9 rounded-full bg-white/10 after:absolute after:left-[2px] after:top-[2px] after:h-4 after:w-4 after:rounded-full after:bg-white after:transition-all after:content-[''] peer-checked:bg-accent peer-checked:after:translate-x-full peer-focus:outline-none" />
            </label>
          </div>

          {/* Admin Preview Override */}
          <div className="flex items-center justify-between rounded-lg border border-line bg-surface-elevated p-3.5">
            <div>
              <div className="text-[13px] font-medium text-ink">Admin Preview Override</div>
              <div className="text-[11px] text-muted">
                Allows logged-in admins to preview docs outside the scheduled window.
              </div>
            </div>
            <label className="relative inline-flex cursor-pointer items-center">
              <input
                type="checkbox"
                checked={allowAdminPreview}
                onChange={(e) => setAllowAdminPreview(e.target.checked)}
                className="peer sr-only"
              />
              <div className="peer h-5 w-9 rounded-full bg-white/10 after:absolute after:left-[2px] after:top-[2px] after:h-4 after:w-4 after:rounded-full after:bg-white after:transition-all after:content-[''] peer-checked:bg-accent peer-checked:after:translate-x-full peer-focus:outline-none" />
            </label>
          </div>

          {/* Date Time pickers */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-[11px] font-mono text-muted uppercase tracking-wider">
                Availability Start (UTC)
              </label>
              <input
                type="datetime-local"
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="mt-1.5 w-full rounded-md border border-line bg-surface-elevated px-3 py-2 text-[12px] font-mono text-ink focus:border-accent focus:outline-none"
              />
            </div>
            <div>
              <label className="text-[11px] font-mono text-muted uppercase tracking-wider">
                Availability End (UTC)
              </label>
              <input
                type="datetime-local"
                value={endDate}
                onChange={(e) => setEndDate(e.target.value)}
                className="mt-1.5 w-full rounded-md border border-line bg-surface-elevated px-3 py-2 text-[12px] font-mono text-ink focus:border-accent focus:outline-none"
              />
            </div>
          </div>

          {/* Actions */}
          <div className="mt-6 flex items-center justify-end gap-3 border-t border-line pt-4">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="rounded-md border border-line px-4 py-2 text-[12px] font-medium text-muted hover:bg-white/5 hover:text-ink transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-md bg-accent px-4 py-2 text-[12px] font-medium text-white hover:bg-accent-hover transition-colors disabled:opacity-50"
            >
              {saving ? "Saving Changes..." : "Save & Apply Schedule"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}