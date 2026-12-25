"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { Spinner } from "@/components/ConfidenceBar";
import { Icons } from "@/components/Icons";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type {
  ListResponse,
  NotificationDeliveryItem,
  NotificationIntegrationStatus,
  NotificationPreferenceData,
} from "@/lib/types";

const ROLE_RANK: Record<string, number> = {
  viewer: 1,
  auditor: 2,
  commercial_manager: 3,
  admin: 4,
  owner: 5,
};

export default function NotificationsPage() {
  const { user } = useAuth();
  const rank = ROLE_RANK[user?.organization?.role ?? "viewer"] ?? 1;
  const isAdmin = rank >= 4;
  const canTest = rank >= 2 && (user?.organization?.role ?? "") !== "commercial_manager" ? true : isAdmin;

  const [statusData, setStatusData] = useState<NotificationIntegrationStatus | null>(null);
  const [pref, setPref] = useState<NotificationPreferenceData | null>(null);
  const [logs, setLogs] = useState<NotificationDeliveryItem[]>([]);
  const [channelFilter, setChannelFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testingWebhook, setTestingWebhook] = useState(false);
  const [testingEmail, setTestingEmail] = useState(false);
  const [switchingEmailProvider, setSwitchingEmailProvider] = useState(false);
  const [testEmailAddr, setTestEmailAddr] = useState("");
  const [banner, setBanner] = useState<{ ok: boolean; text: string } | null>(null);
  const [recipientsInput, setRecipientsInput] = useState("");

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [st, pr, lg] = await Promise.all([
        api.get<NotificationIntegrationStatus>("/api/v1/notifications/status"),
        api.get<NotificationPreferenceData>(`/api/v1/notifications/preferences?scope=${isAdmin ? "org" : "user"}`),
        api.get<ListResponse<NotificationDeliveryItem>>(
          `/api/v1/notifications?page=1&page_size=25${channelFilter ? `&channel=${encodeURIComponent(channelFilter)}` : ""}`
        ),
      ]);
      setStatusData(st);
      setPref(pr);
      setRecipientsInput((pr.recipient_emails ?? []).join(", "));
      setLogs(lg.items);
    } catch (err) {
      setBanner({ ok: false, text: err instanceof Error ? err.message : "Failed to load notifications." });
    } finally {
      setLoading(false);
    }
  }, [channelFilter, isAdmin]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function savePreferences(e: FormEvent) {
    e.preventDefault();
    if (!pref) return;
    setSaving(true);
    setBanner(null);
    try {
      const recipients = recipientsInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const updated = await api.put<NotificationPreferenceData>("/api/v1/notifications/preferences", {
        scope: isAdmin ? "org" : "user",
        email_enabled: pref.email_enabled,
        webhook_enabled: pref.webhook_enabled,
        event_subscriptions: pref.event_subscriptions,
        severity_threshold: pref.severity_threshold,
        delivery_mode: pref.delivery_mode,
        recipient_emails: recipients,
        quiet_hours_start: pref.quiet_hours_start,
        quiet_hours_end: pref.quiet_hours_end,
      });
      setPref(updated);
      setBanner({ ok: true, text: "Notification preferences saved." });
    } catch (err) {
      setBanner({ ok: false, text: err instanceof Error ? err.message : "Could not save preferences." });
    } finally {
      setSaving(false);
    }
  }

  async function runWebhookTest() {
    setTestingWebhook(true);
    setBanner(null);
    try {
      const res = await api.post<{ ok: boolean; status?: string; message?: string; delivery?: NotificationDeliveryItem }>(
        "/api/v1/notifications/test",
        {}
      );
      if (res.ok) {
        setBanner({ ok: true, text: "Test n8n webhook delivered successfully." });
      } else {
        setBanner({
          ok: false,
          text: res.message || res.delivery?.error_message || `Webhook test returned ${res.delivery?.status ?? res.status ?? "failed"}.`,
        });
      }
      await loadAll();
    } catch (err) {
      setBanner({ ok: false, text: err instanceof Error ? err.message : "Webhook test failed." });
    } finally {
      setTestingWebhook(false);
    }
  }

  async function runEmailTest() {
    setTestingEmail(true);
    setBanner(null);
    try {
      const res = await api.post<{ ok: boolean; status?: string; message?: string; delivery?: NotificationDeliveryItem }>(
        "/api/v1/notifications/test-email",
        testEmailAddr.trim() ? { recipient: testEmailAddr.trim() } : {}
      );
      if (res.ok) {
        setBanner({ ok: true, text: `Test email sent to ${res.delivery?.recipient || "authorized address"}.` });
      } else {
        setBanner({
          ok: false,
          text: res.message || res.delivery?.error_message || `Email test returned ${res.delivery?.status ?? res.status ?? "failed"}.`,
        });
      }
      await loadAll();
    } catch (err) {
      setBanner({ ok: false, text: err instanceof Error ? err.message : "Email test failed." });
    } finally {
      setTestingEmail(false);
    }
  }

  async function switchEmailProvider(next: "smtp" | "resend") {
    if (switchingEmailProvider) return;
    setSwitchingEmailProvider(true);
    setBanner(null);
    try {
      const res = await api.put<{ ok: boolean; provider: string; configured: boolean }>(
        "/api/v1/notifications/email-provider",
        { provider: next }
      );
      setBanner({
        ok: true,
        text: res.configured
          ? `Email delivery switched to ${res.provider.toUpperCase()} for this organization.`
          : `Email delivery switched to ${res.provider.toUpperCase()}, but its server credentials are not configured yet (see deployment env).`,
      });
    } catch (err) {
      setBanner({ ok: false, text: err instanceof Error ? err.message : "Could not switch email provider." });
    } finally {
      setSwitchingEmailProvider(false);
      await loadAll();
    }
  }

  function toggleEvent(ev: string) {
    if (!pref) return;
    const exists = pref.event_subscriptions.includes(ev);
    setPref({
      ...pref,
      event_subscriptions: exists
        ? pref.event_subscriptions.filter((x) => x !== ev)
        : [...pref.event_subscriptions, ev],
    });
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-[22px] font-bold tracking-tight text-ink">Notifications & Automation</h1>
            <p className="mt-1 text-[13px] text-muted">
              Manage n8n HMAC webhook automation, SMTP/Resend email notifications, event subscriptions, and delivery logs.
            </p>
          </div>
          <button onClick={loadAll} className="btn-secondary h-9 text-[12px]" type="button">
            <Icons.refresh width={14} height={14} /> Refresh
          </button>
        </div>

        {banner && (
          <div
            role="status"
            className={`rounded-xl border px-4 py-3 text-[13px] ${
              banner.ok
                ? "border-[#4cb782]/30 bg-[#4cb782]/10 text-[#7fd3a5]"
                : "border-[#eb5757]/30 bg-[#eb5757]/10 text-[#f0a3a3]"
            }`}
          >
            {banner.text}
          </div>
        )}

        {loading ? (
          <div className="flex justify-center py-12"><Spinner className="h-7 w-7" /></div>
        ) : (
          <>
            {/* Connection Status + Test Controls */}
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <section className="card p-5">
                <div className="flex items-center justify-between">
                  <h2 className="text-[14px] font-semibold text-ink">n8n Webhook Integration</h2>
                  <span className={`chip ${statusData?.webhook.configured ? "tone-ok" : "tone-warn"}`}>
                    {statusData?.webhook.configured ? "Configured" : "Not configured"}
                  </span>
                </div>
                <p className="mt-2 text-[12px] text-muted">
                  Signed HMAC-SHA256 webhooks with up to {statusData?.webhook.max_retries ?? 3} exponential retries.
                  Zero raw document text or financial amounts are ever transmitted.
                </p>
                {canTest && (
                  <div className="mt-4">
                    <button
                      type="button"
                      onClick={runWebhookTest}
                      disabled={testingWebhook}
                      className="btn-secondary h-9 text-[12px]"
                    >
                      {testingWebhook ? <Spinner className="h-4 w-4" /> : "Test webhook"}
                    </button>
                  </div>
                )}
              </section>

              <section className="card p-5">
                <div className="flex items-center justify-between">
                  <h2 className="text-[14px] font-semibold text-ink">Email Delivery ({statusData?.email.provider?.toUpperCase() || "SMTP"})</h2>
                  <span className={`chip ${statusData?.email.configured ? "tone-ok" : "tone-warn"}`}>
                    {statusData?.email.configured ? "Configured" : "Not configured"}
                  </span>
                </div>
                <p className="mt-2 text-[12px] text-muted">
                  Sends sanitized audit completion, critical finding, approval, and failure alerts strictly to authorized organization recipients.
                </p>
                <div className="mt-4">
                  <p className="label mb-2">Delivery method (this organization)</p>
                  <div className="flex flex-wrap gap-2" role="group" aria-label="Email delivery method">
                    {(["smtp", "resend"] as const).map((p) => {
                      const active = (statusData?.email.provider ?? "smtp").toLowerCase() === p;
                      const ready = p === "smtp" ? statusData?.email.smtp_configured : statusData?.email.resend_configured;
                      return (
                        <button
                          key={p}
                          type="button"
                          disabled={!isAdmin || switchingEmailProvider}
                          aria-pressed={active}
                          onClick={() => switchEmailProvider(p)}
                          className={`${active ? "btn-primary" : "btn-secondary"} h-9 text-[12px] uppercase disabled:opacity-50`}
                        >
                          {p}
                          {ready === true ? " · ready" : ready === false ? " · not configured" : ""}
                        </button>
                      );
                    })}
                  </div>
                  <p className="mt-2 text-[11px] text-muted">
                    {isAdmin
                      ? "Credentials stay in the server environment (SMTP host / RESEND_API_KEY); this switch only chooses the method."
                      : "Only organization admins can change the delivery method."}
                    {(statusData?.email.org_provider ?? "") === "" && statusData?.email.env_provider
                      ? ` Currently following the server default (${statusData.email.env_provider.toUpperCase()}).`
                      : ""}
                  </p>
                </div>
                {canTest && (
                  <div className="mt-4 flex flex-wrap items-center gap-2">
                    <input
                      type="email"
                      value={testEmailAddr}
                      onChange={(e) => setTestEmailAddr(e.target.value)}
                      placeholder={user?.email || "Authorized member email"}
                      className="input h-9 max-w-[240px] text-[12px]"
                    />
                    <button
                      type="button"
                      onClick={runEmailTest}
                      disabled={testingEmail}
                      className="btn-secondary h-9 text-[12px]"
                    >
                      {testingEmail ? <Spinner className="h-4 w-4" /> : "Test email"}
                    </button>
                  </div>
                )}
              </section>
            </div>

            {/* Preferences */}
            {pref && (
              <section className="card p-6">
                <h2 className="text-[15px] font-semibold text-ink">
                  {isAdmin ? "Organization Notification Policy" : "My Notification Preferences"}
                </h2>
                <form onSubmit={savePreferences} className="mt-4 space-y-4">
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                    <label className="flex items-center gap-2.5 text-[13px] text-ink">
                      <input
                        type="checkbox"
                        checked={pref.email_enabled}
                        onChange={(e) => setPref({ ...pref, email_enabled: e.target.checked })}
                      />
                      Email notifications enabled
                    </label>
                    <label className="flex items-center gap-2.5 text-[13px] text-ink">
                      <input
                        type="checkbox"
                        checked={pref.webhook_enabled}
                        onChange={(e) => setPref({ ...pref, webhook_enabled: e.target.checked })}
                      />
                      n8n webhooks enabled
                    </label>
                    <div>
                      <label className="label mb-1 block">Severity Threshold</label>
                      <select
                        className="input h-9 text-[12px]"
                        value={pref.severity_threshold}
                        onChange={(e) =>
                          setPref({ ...pref, severity_threshold: e.target.value as NotificationPreferenceData["severity_threshold"] })
                        }
                      >
                        <option value="low">Low &amp; above (All)</option>
                        <option value="medium">Medium &amp; above</option>
                        <option value="high">High &amp; Critical</option>
                        <option value="critical">Critical only</option>
                      </select>
                    </div>
                    <div>
                      <label className="label mb-1 block">Delivery Mode</label>
                      <select
                        className="input h-9 text-[12px]"
                        value={pref.delivery_mode}
                        onChange={(e) =>
                          setPref({ ...pref, delivery_mode: e.target.value as NotificationPreferenceData["delivery_mode"] })
                        }
                      >
                        <option value="immediate">Immediate</option>
                        <option value="digest">Digest (Critical immediate)</option>
                      </select>
                    </div>
                  </div>

                  {isAdmin && (
                    <div>
                      <label className="label mb-1 block">Authorized Recipient Emails (comma-separated)</label>
                      <input
                        className="input h-9 text-[12px]"
                        value={recipientsInput}
                        onChange={(e) => setRecipientsInput(e.target.value)}
                        placeholder="compliance@company.com, ops@company.com"
                      />
                    </div>
                  )}

                  <div>
                    <p className="label mb-2">Subscribed Events</p>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 md:grid-cols-3">
                      {(statusData?.supported_events ?? []).map((ev) => (
                        <label key={ev} className="flex items-center gap-2 rounded-md border border-line bg-surface-elevated px-3 py-1.5 text-[12px] font-mono text-ink/90">
                          <input
                            type="checkbox"
                            checked={pref.event_subscriptions.includes(ev)}
                            onChange={() => toggleEvent(ev)}
                          />
                          {ev}
                        </label>
                      ))}
                    </div>
                  </div>

                  <button type="submit" disabled={saving} className="btn-primary h-9 text-[12px]">
                    {saving ? <Spinner className="h-4 w-4 text-white" /> : "Save notification preferences"}
                  </button>
                </form>
              </section>
            )}

            {/* Delivery History */}
            <section className="card p-6">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-[15px] font-semibold text-ink">Delivery History</h2>
                <select
                  className="input h-8 w-44 text-[12px]"
                  value={channelFilter}
                  onChange={(e) => setChannelFilter(e.target.value)}
                >
                  <option value="">All channels</option>
                  <option value="in_app">In-App</option>
                  <option value="n8n_webhook">n8n Webhook</option>
                  <option value="email">Email</option>
                </select>
              </div>
              {logs.length === 0 ? (
                <p className="mt-4 text-[13px] text-muted">No notification deliveries recorded yet.</p>
              ) : (
                <div className="mt-4 overflow-x-auto">
                  <table className="w-full text-left text-[12px]">
                    <thead>
                      <tr className="border-b border-line text-[11px] uppercase tracking-wider text-muted">
                        <th className="py-2 pr-3">Event</th>
                        <th className="py-2 pr-3">Channel</th>
                        <th className="py-2 pr-3">Status</th>
                        <th className="py-2 pr-3">Target</th>
                        <th className="py-2 pr-3">Attempts</th>
                        <th className="py-2 pr-3">Ack</th>
                        <th className="py-2">Error</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {logs.map((item) => (
                        <tr key={item.id}>
                          <td className="py-2.5 pr-3 font-mono text-ink">{item.event_type}</td>
                          <td className="py-2.5 pr-3 text-muted">{item.channel}</td>
                          <td className="py-2.5 pr-3">
                            <span
                              className={`chip ${
                                item.status === "delivered" || item.status === "acknowledged"
                                  ? "tone-ok"
                                  : item.status === "failed"
                                  ? "tone-danger"
                                  : "tone-warn"
                              }`}
                            >
                              {item.status}
                            </span>
                          </td>
                          <td className="py-2.5 pr-3 text-muted">{item.recipient || item.endpoint_url || "—"}</td>
                          <td className="py-2.5 pr-3 text-muted">{item.attempts}</td>
                          <td className="py-2.5 pr-3 text-muted">
                            {item.acknowledged_at ? "Acked" : item.channel === "in_app" && item.status === "pending" ? (
                              <button
                                type="button"
                                className="btn-secondary h-7 px-2 text-[11px]"
                                onClick={async () => {
                                  try {
                                    await api.post(`/api/v1/notifications/${item.id}/read`, {});
                                    await loadAll();
                                  } catch {
                                    await loadAll();
                                  }
                                }}
                              >
                                Mark read
                              </button>
                            ) : "—"}
                          </td>
                          <td className="py-2.5 text-[#f0a3a3]">{item.error_message || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </AppShell>
  );
}
