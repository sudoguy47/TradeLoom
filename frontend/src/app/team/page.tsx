"use client";

import { FormEvent, useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { Spinner } from "@/components/ConfidenceBar";
import { Icons } from "@/components/Icons";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface Member {
  id: string;
  user_id: string;
  role: string;
  email: string;
  full_name: string;
  created_at: string | null;
}

const ROLE_OPTIONS = [
  { value: "owner", label: "Owner" },
  { value: "admin", label: "Admin" },
  { value: "commercial_manager", label: "Commercial Manager" },
  { value: "auditor", label: "Auditor" },
  { value: "viewer", label: "Viewer" },
];

const roleLabel = (r: string) => ROLE_OPTIONS.find((o) => o.value === r)?.label ?? r;
const ROLE_RANK: Record<string, number> = { viewer: 1, auditor: 2, commercial_manager: 3, admin: 4, owner: 5 };

export default function TeamPage() {
  const { user } = useAuth();
  const myRole = user?.organization?.role ?? "viewer";
  const isAdmin = (ROLE_RANK[myRole] ?? 0) >= 4;
  const isOwner = myRole === "owner";

  const [members, setMembers] = useState<Member[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState("auditor");
  const [inviting, setInviting] = useState(false);
  const [inviteResult, setInviteResult] = useState<{ email: string; temporary_password?: string; note?: string } | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.get<{ items: Member[] }>("/api/v1/team");
      setMembers(res.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load team.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  async function invite(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setInviteResult(null);
    setInviting(true);
    try {
      const res = await api.post<{ email: string; temporary_password?: string; note?: string }>(
        "/api/v1/team/invite", { email: email.trim(), full_name: fullName.trim(), role }
      );
      setInviteResult(res);
      setEmail("");
      setFullName("");
      setRole("auditor");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invite failed.");
    } finally {
      setInviting(false);
    }
  }

  async function changeRole(member: Member, newRole: string) {
    setError(null);
    try {
      await api.patch(`/api/v1/team/${member.id}`, { role: newRole });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Role change failed.");
    }
  }

  async function removeMember(member: Member) {
    if (!window.confirm(`Remove ${member.email} from the organization?`)) return;
    setError(null);
    try {
      await api.delete(`/api/v1/team/${member.id}`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Remove failed.");
    }
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6">
        <div className="mb-5">
          <h1 className="text-[22px] font-bold tracking-tight text-ink">Team</h1>
          <p className="mt-0.5 text-[12px] text-muted">Organization members, roles and access. Authorization is enforced on the backend.</p>
        </div>

        {error && <p className="mb-4 rounded-lg border border-[#eb5757]/30 bg-[#eb5757]/10 px-4 py-2.5 text-[12px] text-[#f0a3a3]">{error}</p>}

        <div className="grid grid-cols-1 gap-5 xl:grid-cols-5">
          {/* Members table */}
          <div className="xl:col-span-3">
            <div className="card overflow-hidden">
              <div className="border-b border-line px-5 py-4">
                <h2 className="text-[14px] font-bold text-ink">Members ({members.length})</h2>
              </div>
              {loading ? (
                <div className="flex justify-center py-14"><Spinner className="h-7 w-7" /></div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[560px]">
                    <thead className="bg-surface-elevated/[0.03]">
                      <tr>
                        <th className="th">Member</th>
                        <th className="th">Role</th>
                        <th className="th">Joined</th>
                        {isAdmin && <th className="th text-right">Actions</th>}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/5">
                      {members.map((m) => {
                        const initials = m.full_name.split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase();
                        const isMe = m.user_id === user?.id;
                        return (
                          <tr key={m.id} className="transition hover:bg-white/[0.04]">
                            <td className="td">
                              <span className="flex items-center gap-2.5">
                                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent/15 text-[11px] font-bold text-[#a8b1f0]">{initials}</span>
                                <span className="min-w-0">
                                  <span className="block truncate text-[13px] font-semibold text-ink">
                                    {m.full_name}{isMe && <span className="ml-1.5 text-[10px] font-semibold uppercase text-[#8f9ae6]">You</span>}
                                  </span>
                                  <span className="block truncate text-[11px] text-muted">{m.email}</span>
                                </span>
                              </span>
                            </td>
                            <td className="td">
                              {isOwner && !isMe ? (
                                <select value={m.role} onChange={(e) => changeRole(m, e.target.value)}
                                  aria-label={`Role for ${m.email}`} className="input h-8 w-44 text-[12px]">
                                  {ROLE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                                </select>
                              ) : (
                                <span className="text-[12px] font-medium text-muted">{roleLabel(m.role)}</span>
                              )}
                            </td>
                            <td className="td whitespace-nowrap text-muted">{m.created_at ? new Date(m.created_at).toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" }) : "—"}</td>
                            {isAdmin && (
                              <td className="td text-right">
                                {!isMe && (
                                  <button className="icon-btn ml-auto" title="Remove from organization" aria-label={`Remove ${m.email}`} onClick={() => removeMember(m)}>
                                    <Icons.trash width={15} height={15} />
                                  </button>
                                )}
                              </td>
                            )}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div className="card mt-4 p-5">
              <h3 className="text-[13px] font-bold text-ink">Role permissions</h3>
              <dl className="mt-2 grid grid-cols-1 gap-2 text-[11px] leading-5 text-muted sm:grid-cols-2">
                {[
                  ["Owner", "Everything, incl. org settings, roles and retention"],
                  ["Admin", "Manage users and audits; org settings"],
                  ["Commercial Manager", "Create audits, upload docs, approve corrections"],
                  ["Auditor", "Review extraction, findings, comments, reports"],
                  ["Viewer", "Read-only access to audits and reports"],
                ].map(([r, d]) => (
                  <div key={r as string} className="rounded-lg bg-surface-elevated px-3 py-2"><dt className="font-semibold text-ink/80">{r as string}</dt><dd>{d as string}</dd></div>
                ))}
              </dl>
            </div>
          </div>

          {/* Invite form */}
          <div className="xl:col-span-2">
            {isAdmin ? (
              <form onSubmit={invite} className="card p-6">
                <h2 className="text-[14px] font-bold text-ink">Invite member</h2>
                <p className="mt-1 text-[11px] text-muted">New users get an account with a one-time temporary password. Existing TradeLoom users are added directly.</p>
                <div className="mt-4 space-y-4">
                  <div>
                    <label htmlFor="invite-email" className="label mb-1.5 block">Email</label>
                    <input id="invite-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="input h-10" placeholder="colleague@company.com" />
                  </div>
                  <div>
                    <label htmlFor="invite-name" className="label mb-1.5 block">Full name <span className="normal-case text-muted">(new users)</span></label>
                    <input id="invite-name" value={fullName} onChange={(e) => setFullName(e.target.value)} className="input h-10" placeholder="Nusrat Jahan" />
                  </div>
                  <div>
                    <label htmlFor="invite-role" className="label mb-1.5 block">Role</label>
                    <select id="invite-role" value={role} onChange={(e) => setRole(e.target.value)} className="input h-10">
                      {ROLE_OPTIONS.filter((o) => o.value !== "owner" || isOwner).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                    </select>
                  </div>
                  <button type="submit" disabled={inviting} className="btn-primary h-10 w-full text-[13px]">
                    {inviting ? <Spinner className="h-4 w-4 text-white" /> : <><Icons.plus width={16} height={16} /> Send invite</>}
                  </button>
                </div>

                {inviteResult && (
                  <div role="status" className="mt-4 rounded-xl border border-[#4cb782]/30 bg-[#4cb782]/10 p-4 text-[12px] leading-6 text-[#7fd3a5]">
                    <p className="font-bold">Invited {inviteResult.email}</p>
                    {inviteResult.temporary_password && (
                      <p className="mt-1">Temporary password (shown once):<br /><code className="mt-1 inline-block select-all rounded-md bg-surface-elevated px-2 py-1 font-mono text-[13px] text-[#7fd3a5] ring-1 ring-inset ring-[#4cb782]/30">{inviteResult.temporary_password}</code></p>
                    )}
                    {inviteResult.note && <p className="mt-1 text-[11px] text-[#7fd3a5]/80">{inviteResult.note}</p>}
                  </div>
                )}
              </form>
            ) : (
              <div className="card p-6 text-[12px] leading-6 text-muted">
                <h2 className="text-[14px] font-bold text-ink">Invitations</h2>
                <p className="mt-2">Only organization Admins and Owners can invite members or change roles. Contact your admin if you need another teammate added.</p>
              </div>
            )}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
