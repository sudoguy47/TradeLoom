"use client";

import { useRouter } from "next/navigation";
import { FormEvent, useState } from "react";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import { Icons } from "@/components/Icons";
import { Spinner } from "@/components/ConfidenceBar";
import { api } from "@/lib/api";
import type { AuditSummary } from "@/lib/types";

const CURRENCIES = ["USD", "EUR", "GBP", "BDT", "JPY", "CNY", "CHF", "AUD", "SGD", "HKD", "INR", "AED", "SAR"];

export default function NewAuditPage() {
  const router = useRouter();
  const [reference, setReference] = useState("");
  const [lcNumber, setLcNumber] = useState("");
  const [applicant, setApplicant] = useState("");
  const [beneficiary, setBeneficiary] = useState("");
  const [transactionType, setTransactionType] = useState<"export" | "import">("export");
  const [currency, setCurrency] = useState("USD");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const audit = await api.post<AuditSummary>("/api/v1/audits", {
        reference: reference.trim() || undefined,
        lc_number: lcNumber.trim(),
        applicant: applicant.trim(),
        beneficiary: beneficiary.trim(),
        transaction_type: transactionType,
        currency,
        description: description.trim(),
      });
      router.replace(`/audits/${audit.id}?created=1`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create audit.");
      setSubmitting(false);
    }
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-3xl px-4 py-6 sm:px-6">
        <Link href="/audits" className="mb-5 inline-flex items-center gap-1.5 text-[12px] font-medium text-muted hover:text-[#a8b1f0]">
          <Icons.chevronRight width={13} height={13} className="rotate-180" /> Back to audits
        </Link>

        <h1 className="text-[22px] font-bold tracking-tight text-ink">Create Audit</h1>
        <p className="mt-0.5 text-[12px] text-muted">
          One audit per document presentation. Reference is auto-generated if left blank; LC details can be pre-filled from the uploaded LC.
        </p>

        <form onSubmit={onSubmit} className="card mt-5 p-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label htmlFor="reference" className="label mb-1.5 block">Audit Reference <span className="font-normal normal-case text-muted">(optional)</span></label>
              <input id="reference" value={reference} onChange={(e) => setReference(e.target.value)}
                className="input" placeholder="TG-202611-0001" maxLength={60} />
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="lcNumber" className="label mb-1.5 block">LC Number</label>
              <input id="lcNumber" value={lcNumber} onChange={(e) => setLcNumber(e.target.value)}
                className="input font-mono" placeholder="LC-2026-00117" maxLength={120} />
            </div>
            <div>
              <label htmlFor="applicant" className="label mb-1.5 block">Applicant</label>
              <input id="applicant" value={applicant} onChange={(e) => setApplicant(e.target.value)}
                className="input" placeholder="GLOBAL RETAIL GMBH" maxLength={300} />
            </div>
            <div>
              <label htmlFor="beneficiary" className="label mb-1.5 block">Beneficiary</label>
              <input id="beneficiary" value={beneficiary} onChange={(e) => setBeneficiary(e.target.value)}
                className="input" placeholder="APEX GARMENTS LTD" maxLength={300} />
            </div>
            <div>
              <label htmlFor="transactionType" className="label mb-1.5 block">Transaction Type</label>
              <div className="grid grid-cols-2 rounded-lg border border-line p-1">
                {(["export", "import"] as const).map((t) => (
                  <button key={t} type="button" onClick={() => setTransactionType(t)}
                    aria-pressed={transactionType === t}
                    className={`h-8 rounded-md text-[12px] font-semibold capitalize transition ${
                      transactionType === t ? "bg-accent text-white shadow-card" : "text-muted hover:text-ink"
                    }`}>
                    {t}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <label htmlFor="currency" className="label mb-1.5 block">Currency</label>
              <select id="currency" value={currency} onChange={(e) => setCurrency(e.target.value)} className="input">
                {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            </div>
            <div className="sm:col-span-2">
              <label htmlFor="description" className="label mb-1.5 block">Description <span className="font-normal normal-case text-muted">(optional)</span></label>
              <textarea id="description" value={description} onChange={(e) => setDescription(e.target.value)}
                className="input min-h-[72px] resize-y py-2" placeholder="Shipment of 10,000 pcs 100% cotton T-shirts to Hamburg…" maxLength={4000} />
            </div>
          </div>

          {error && (
            <div role="alert" className="mt-4 flex items-start gap-2 rounded-lg border border-[#eb5757]/30 bg-[#eb5757]/10 px-3 py-2.5 text-[12px] leading-5 text-[#f0a3a3]">
              <Icons.alert width={15} height={15} className="mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <div className="mt-5 flex items-center justify-between gap-3 border-t border-line pt-5">
            <p className="text-[11px] text-muted">You will upload the LC and documents on the next screen.</p>
            <button type="submit" disabled={submitting} className="btn-primary h-10 px-6 text-[13px]">
              {submitting ? <Spinner className="h-4 w-4 text-white" /> : <>Create audit <Icons.chevronRight width={15} height={15} /></>}
            </button>
          </div>
        </form>
      </div>
    </AppShell>
  );
}
