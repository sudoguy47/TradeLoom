"use client";

import React, { useState } from "react";
import Image from "next/image";

export interface TeamMember {
  id: string;
  name: string;
  role: string;
  email: string;
  avatar_url?: string;
  bio: string;
}

interface TeamSectionProps {
  teamName?: string;
  description?: string;
  members: TeamMember[];
}

function MemberCard({ member }: { member: TeamMember }) {
  const [imageError, setImageError] = useState(false);
  const [copied, setCopied] = useState(false);

  const getInitials = (name: string) => {
    return name
      .split(" ")
      .map((part) => part[0])
      .slice(0, 2)
      .join("")
      .toUpperCase();
  };

  const handleCopyEmail = (e: React.MouseEvent) => {
    e.preventDefault();
    if (navigator.clipboard) {
      navigator.clipboard.writeText(member.email);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  return (
    <div className="group relative flex flex-col justify-between rounded-lg border border-line bg-surface p-5 transition-all duration-150 ease-unslop hover:border-line-elevated hover:bg-surface-elevated hover:shadow-md">
      <div>
        {/* Profile picture frame - consistent dimensions, aspect ratio, frame styling */}
        <div className="flex items-center gap-4">
          <div className="relative h-16 w-16 shrink-0 overflow-hidden rounded-lg border border-white/10 bg-[#161719] shadow-sm">
            {member.avatar_url && !imageError ? (
              <img
                src={member.avatar_url}
                alt={member.name}
                width={64}
                height={64}
                onError={() => setImageError(true)}
                className="h-full w-full object-cover transition-transform duration-150 group-hover:scale-105"
              />
            ) : (
              <div className="flex h-full w-full items-center justify-center bg-accent/15 text-[15px] font-bold text-[#a8b1f0]">
                {getInitials(member.name)}
              </div>
            )}
          </div>

          <div className="min-w-0 flex-1">
            <h3 className="truncate text-[15px] font-semibold tracking-[-0.015em] text-ink">
              {member.name}
            </h3>
            <p className="mt-0.5 truncate text-[12px] font-medium text-[#16a6a0]">
              {member.role}
            </p>
            <div className="mt-1 flex items-center gap-1.5">
              <a
                href={`mailto:${member.email}`}
                className="group/link flex items-center gap-1 text-[11px] font-mono text-muted hover:text-ink transition-colors"
                title={`Send email to ${member.email}`}
              >
                <svg
                  className="h-3 w-3 shrink-0 text-muted group-hover/link:text-accent"
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                  strokeWidth="1.8"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"
                  />
                </svg>
                <span className="truncate max-w-[130px] sm:max-w-[160px]">{member.email}</span>
              </a>
              <button
                type="button"
                onClick={handleCopyEmail}
                className="rounded px-1 py-0.5 text-[10px] text-muted hover:bg-white/5 hover:text-ink transition-colors"
                title="Copy email to clipboard"
              >
                {copied ? "Copied" : "Copy"}
              </button>
            </div>
          </div>
        </div>

        {/* Bio */}
        <p className="mt-4 text-[12.5px] leading-relaxed text-muted">
          {member.bio}
        </p>
      </div>

      <div className="mt-4 pt-3 border-t border-line/60 flex items-center justify-between text-[11px] text-muted/70">
        <span className="uppercase tracking-wider font-mono text-[9px] text-[#36b98a]">Verified Core Team</span>
        <span className="font-mono text-[10px]">TradeLoom ID #{member.id}</span>
      </div>
    </div>
  );
}

const DEFAULT_FALLBACK_MEMBERS: TeamMember[] = [
  {
    id: "founder-1",
    name: "Shreyas Chowhan",
    role: "Founder, Lead Architect & Full-Stack AI Engineer",
    email: "shreyaschowhan47@gmail.com",
    avatar_url: "/avatars/shreyas.svg",
    bio: "Founder and lead architect of TradeLoom. Architected the dual-brain deterministic compliance engine, evidence-grounded AI diagnostic investigation workflows, and full-stack high-performance trade finance examination platform.",
  },
];

export function TeamSection({ teamName, description, members }: TeamSectionProps) {
  const activeMembers = members && members.length > 0 ? members : DEFAULT_FALLBACK_MEMBERS;

  return (
    <section id="team" className="scroll-mt-24">
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-2 border-b border-line pb-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="rounded bg-accent/15 px-2 py-0.5 text-[10px] font-mono font-semibold uppercase tracking-wider text-[#a8b1f0]">
              Team Showcase
            </span>
            <span className="text-[11px] font-mono text-muted">YC Pitch Deck · Section 10</span>
          </div>
          <h2 className="mt-2 text-2xl font-semibold tracking-[-0.03em] text-ink">
            {teamName || "TradeLoom Founder & Engineering Leadership"}
          </h2>
          <p className="mt-1 text-[13px] text-muted max-w-2xl">
            {description ||
              "Architected and engineered by Shreyas Chowhan — combining deterministic trade compliance verification, production AI agents, and high-performance financial systems."}
          </p>
        </div>
        <div className="shrink-0 text-right">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface-elevated px-3 py-1 text-[11px] font-mono text-muted">
            <span className="h-1.5 w-1.5 rounded-full bg-[#36b98a]" />
            {activeMembers.length === 1 ? "Founder & Lead Architect" : `${activeMembers.length} Core Contributors`}
          </span>
        </div>
      </div>

      {/* Uniform Grid Layout */}
      <div className={`mt-6 ${activeMembers.length === 1 ? "max-w-xl" : "grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"}`}>
        {activeMembers.map((member) => (
          <MemberCard key={member.id} member={member} />
        ))}
      </div>
    </section>
  );
}