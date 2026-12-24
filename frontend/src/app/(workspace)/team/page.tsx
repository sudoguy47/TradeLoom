"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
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

interface RoleOption {
  value: string;
  label: string;
  description: string;
  rank: number;
}

const ROLE_OPTIONS: RoleOption[] = [
  { value: "owner", label: "Owner", description: "Everything, incl. org settings, roles and retention", rank: 5 },
  { value: "admin", label: "Admin", description: "Manage users and audits; org settings", rank: 4 },
  { value: "commercial_manager", label: "Commercial Manager", description: "Create audits, upload docs, approve corrections", rank: 3 },
  { value: "auditor", label: "Auditor", description: "Review extraction, findings, comments, reports", rank: 2 },
  { value: "viewer", label: "Viewer", description: "Read-only access to audits and reports", rank: 1 },
];

const roleLabel = (r: string) => ROLE_OPTIONS.find((o) => o.value === r)?.label ?? r;
const ROLE_RANK: Record<string, number> = Object.fromEntries(
  ROLE_OPTIONS.map((o) => [o.value, o.rank])
);

const CONTROL_STATES =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent active:border-accent disabled:cursor-not-allowed disabled:opacity-50 motion-reduce:transition-none";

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

  const managerCount = useMemo(
    () => members.filter((m) => (ROLE_RANK[m.role] ?? 0) >= 4).length,
    [members]
  );
  const selectedRole = ROLE_OPTIONS.find((o) => o.value === role);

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
    // Optimistic: reflect the new role immediately, roll back on failure,
    // and only then reconcile with the server list.
    const previous = members;
    setMembers(members.map((m) => (m.id === member.id ? { ...m, role: newRole } : m)));
    try {
      await api.patch(`/api/v1/team/${member.id}`, { role: newRole });
      await load();
    } catch (err) {
      setMembers(previous);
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
      <div className="mx-auto max-w-[1200px] px-4 py-6 sm:px-6 sm:py-8">
        {/* Header — identity left, derived counts right */}
        <header className="flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between">
          <div className="min-w-0">
            <p className="label">Organization / Access</p>
            <h1 className="mt-2 text-2xl font-semibold tracking-[-0.045em] text-ink">Team</h1>
            <p className="mt-2 max-w-[65ch] text-[13px] leading-[1.55] text-muted">
              Organization members, roles and access. Authorization is enforced on the backend.
            </p>
          </div>
          <dl className="flex shrink-0 items-center gap-6 sm:gap-8" aria-label="Team summary">
            <div>
              <dt className="label">Members</dt>
              <dd className="tabular mt-1.5 text-xl font-semibold leading-none text-ink">{members.length}</dd>
            </div>
            <div>
              <dt className="label">Managers</dt>
              <dd className="tabular mt-1.5 text-xl font-semibold leading-none text-ink">{managerCount}</dd>
            </div>
            <div>
              <dt className="label">Your role</dt>
              <dd className="mt-1.5 text-[13px] font-medium leading-none text-ink">{roleLabel(myRole)}</dd>
            </div>
          </dl>
        </header>

        {error && (
          <p role="alert" className="mt-6 rounded-md border border-danger/40 bg-danger/10 px-4 py-2.5 text-xs text-danger">
            {error}
          </p>
        )}

        <div className="mt-6 grid grid-cols-1 gap-4 xl:grid-cols-12">
          {/* Member roster — primary column */}
          <section className="card min-w-0 overflow-hidden xl:col-span-8" aria-labelledby="members-heading">
            <div className="flex items-center justify-between gap-4 border-b border-line px-4 py-3">
              <div className="min-w-0">
                <h2 id="members-heading" className="text-[13px] font-medium text-ink">Members</h2>
                <p className="mt-0.5 truncate text-xs text-muted">
                  Access scoped to {user?.organization?.name ?? "your organization"}
                </p>
              </div>
              <span className="chip tone-neutral tabular">{members.length} total</span>
            </div>

            {loading ? (
              <div className="flex justify-center py-16"><Spinner className="h-7 w-7" /></div>
            ) : members.length === 0 ? (
              <div className="px-4 py-16 text-center">
                <p className="text-[13px] font-medium text-ink">No members yet</p>
                <p className="mt-1 text-xs text-muted">Invite a teammate to start collaborating on examinations.</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[560px]">
                  <caption className="sr-only">Organization members and their access roles</caption>
                  <thead className="bg-surface-elevated/40">
                    <tr>
                      <th scope="col" className="th">Member</th>
                      <th scope="col" className="th">Role</th>
                      <th scope="col" className="th">Joined</th>
                      {isAdmin && <th scope="col" className="th text-right">Actions</th>}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {members.map((m) => {
                      const initials = m.full_name.split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase();
                      const isMe = m.user_id === user?.id;
                      return (
                        <tr key={m.id} className="transition-colors duration-150 hover:bg-white/[0.03] motion-reduce:transition-none">
                          <td className="td">
                            <span className="flex items-center gap-3">
                              <span aria-hidden="true" className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent/15 text-xs font-semibold text-ink ring-1 ring-inset ring-accent/25">
                                {initials}
                              </span>
                              <span className="min-w-0">
                                <span className="flex items-center gap-2">
                                  <span className="truncate text-[13px] font-medium text-ink">{m.full_name}</span>
                                  {isMe && <span className="chip tone-accent">You</span>}
                                </span>
                                <span className="block truncate text-xs text-muted">{m.email}</span>
                              </span>
                            </span>
                          </td>
                          <td className="td">
                            {isOwner && !isMe ? (
                              <select
                                id={`role-${m.user_id}`}
                                name={`role-${m.user_id}`}
                                value={m.role}
                                aria-label={`Role for ${m.email}`}
                                onChange={(e) => changeRole(m, e.target.value)}
                                className={`input h-8 w-40 text-xs ${CONTROL_STATES}`}
                              >
                                {ROLE_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                              </select>
                            ) : (
                              <span className="chip tone-neutral">{roleLabel(m.role)}</span>
                            )}
                          </td>
                          <td className="td tabular whitespace-nowrap text-xs text-muted">
                            {m.created_at
                              ? new Date(m.created_at).toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" })
                              : "—"}
                          </td>
                          {isAdmin && (
                            <td className="td text-right">
                              {!isMe && (
                                <button
                                  className={`icon-btn ml-auto hover:border-danger/40 hover:bg-danger/10 hover:text-danger active:translate-y-px disabled:cursor-not-allowed disabled:opacity-50 motion-reduce:transition-none ${CONTROL_STATES}`}
                                  title="Remove from organization"
                                  aria-label={`Remove ${m.email}`}
                                  onClick={() => removeMember(m)}
                                >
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
          </section>

          {/* Invite — secondary column */}
          <section className="min-w-0 xl:col-span-4" aria-labelledby="invite-heading">
            {isAdmin ? (
              <form onSubmit={invite} className="card p-4">
                <h2 id="invite-heading" className="text-[13px] font-medium text-ink">Invite member</h2>
                <p className="mt-1.5 max-w-[48ch] text-xs leading-[1.5] text-muted">
                  New users get an account with a one-time temporary password. Existing TradeLoom users are added directly.
                </p>

                <div className="mt-5 space-y-4">
                  <div>
                    <label htmlFor="invite-email" className="label mb-1.5 block">Email</label>
                    <input
                      id="invite-email"
                      name="email"
                      type="email"
                      required
                      value={email}
                      aria-label="Invite email"
                      onChange={(e) => setEmail(e.target.value)}
                      className={`input h-10 ${CONTROL_STATES}`}
                      placeholder="colleague@company.com"
                    />
                  </div>
                  <div>
                    <label htmlFor="invite-name" className="label mb-1.5 block">
                      Full name <span className="normal-case tracking-normal text-muted">(new users)</span>
                    </label>
                    <input
                      id="invite-name"
                      name="full_name"
                      value={fullName}
                      aria-label="Invitee full name"
                      onChange={(e) => setFullName(e.target.value)}
                      className={`input h-10 ${CONTROL_STATES}`}
                      placeholder="Nusrat Jahan"
                    />
                  </div>
                  <div>
                    <label htmlFor="invite-role" className="label mb-1.5 block">Role</label>
                    <select
                      id="invite-role"
                      name="role"
                      value={role}
                      aria-label="Invite role"
                      onChange={(e) => setRole(e.target.value)}
                      className={`input h-10 ${CONTROL_STATES}`}
                    >
                      {ROLE_OPTIONS.filter((o) => o.value !== "owner" || isOwner).map((o) => (
                        <option key={o.value} value={o.value}>{o.label}</option>
                      ))}
                    </select>
                    {selectedRole && (
                      <p className="mt-1.5 max-w-[48ch] text-xs leading-[1.5] text-muted">{selectedRole.description}</p>
                    )}
                  </div>
                  <button
                    type="submit"
                    disabled={inviting}
                    className={`btn-primary h-10 w-full text-[13px] active:translate-y-px disabled:cursor-not-allowed disabled:opacity-50 motion-reduce:transition-none ${CONTROL_STATES}`}
                  >
                    {inviting ? <Spinner className="h-4 w-4 text-white" /> : <><Icons.plus width={16} height={16} /> Send invite</>}
                  </button>
                </div>

                {inviteResult && (
                  <div role="status" className="mt-5 border-t border-line pt-4 text-xs leading-relaxed">
                    <p className="font-medium text-ok">Invited {inviteResult.email}</p>
                    {inviteResult.temporary_password && (
                      <p className="mt-1.5 text-muted">
                        Temporary password (shown once):
                        <code className="mt-1.5 block select-all rounded-md bg-surface-elevated px-2 py-1.5 font-mono text-xs text-ok ring-1 ring-inset ring-ok/30">
                          {inviteResult.temporary_password}
                        </code>
                      </p>
                    )}
                    {inviteResult.note && <p className="mt-1.5 text-muted">{inviteResult.note}</p>}
                  </div>
                )}
              </form>
            ) : (
              <div className="card p-4">
                <h2 id="invite-heading" className="text-[13px] font-medium text-ink">Invitations</h2>
                <p className="mt-2 max-w-[48ch] text-xs leading-[1.55] text-muted">
                  Only organization Admins and Owners can invite members or change roles. Contact your admin if you need another teammate added.
                </p>
              </div>
            )}
          </section>

          {/* Role reference — full-width hairline grid, least → most access */}
          <section className="min-w-0 border-t border-line pt-5 xl:col-span-12" aria-labelledby="permissions-heading">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="permissions-heading" className="text-[13px] font-medium text-ink">Role permissions</h2>
              <p className="text-xs text-muted">Ordered from least to most access</p>
            </div>
            <ol className="mt-4 grid grid-cols-1 gap-x-6 sm:grid-cols-2 lg:grid-cols-3">
              {[...ROLE_OPTIONS].reverse().map((o, i) => (
                <li key={o.value} className="flex gap-3 border-t border-line py-3">
                  <span className="tabular text-xs font-medium text-muted">{String(i + 1).padStart(2, "0")}</span>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-medium text-ink">{o.label}</span>
                      {o.value === myRole && <span className="chip tone-accent">Your role</span>}
                    </div>
                    <p className="mt-0.5 max-w-[48ch] text-xs leading-[1.5] text-muted">{o.description}</p>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        </div>
      </div>
    </AppShell>
  );
}
