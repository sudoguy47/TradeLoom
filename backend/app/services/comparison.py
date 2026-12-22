# ==============================================================================
# PROPRIETARY & CONFIDENTIAL — TRADELOOM INTELLECTUAL PROPERTY
# Copyright (c) 2026 Sreyas Chowhan. All Rights Reserved.
# Strictly licensed for evaluation/judging purposes only under TradeLoom License.
# Commercial extraction, reverse engineering, or redistribution is prohibited.
# ==============================================================================
"""Deterministic cross-document comparison engine + UCP 600 / ISBP rule checks.

The rule engine is intentionally independent of any LLM (PRD §10.1).
Comparison types implemented: exact, normalized, numeric (with tolerance), date,
semantic (goods descriptions), missing-value check and cross-field logical validation.

Every check yields: result (pass | potential_discrepancy | review_required |
not_applicable | insufficient_evidence), expected/actual, difference, rule reference,
evidence references and a suggested action.
"""
from typing import Any

from ..models import (
    ComparisonResult,
    Finding,
    RuleEvaluation,
)
from .normalization import (
    normalize_date,
    normalize_goods_pair,
    normalize_lc_reference,
    normalize_name,
    similarity,
)
from .verification.context import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_NA,
    RESULT_PASS,
    RESULT_REVIEW,
    CheckOutcome,
    ComparisonContext,
    EvidenceRef,  # noqa: F401
    FieldMeta,  # noqa: F401
)
from .verification.document_rules import (
    check_coo_parties_and_country,
    check_inspection_conformity,
)
from .verification.financial_rules import (
    check_gross_vs_net_weight,
    check_invoice_amount_vs_lc,
    check_invoice_arithmetic,
    check_invoice_currency_vs_lc,
    check_quantity_invoice_vs_lc,
    check_quantity_invoice_vs_packing_list,
    parse_lc_tolerance_ratio,
)
from .verification.insurance_rules import (
    check_insurance_amount_vs_invoice,
    check_insurance_effective_date_vs_shipment,
)
from .verification.shipment_rules import (
    check_bl_clean_on_board,
    check_bl_shipped_on_board_vs_lc_latest_shipment,
    check_ports_consistency,
)


def _lc_tolerance(ctx: ComparisonContext):
    return parse_lc_tolerance_ratio(ctx)


def check_goods_desc_invoice_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    if "lc" not in ctx.docs or "commercial_invoice" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both LC and Commercial Invoice.")
    inv, lc = ctx.get("commercial_invoice", "goods_description"), ctx.get("lc", "goods_description")
    if not inv or not lc:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Compare goods descriptions manually.")
    ev = ctx.ev("commercial_invoice", "goods_description") + ctx.ev("lc", "goods_description")
    ratio = normalize_goods_pair(inv.raw, lc.raw)
    if ratio >= 0.70:
        return CheckOutcome(RESULT_PASS, lc.raw, inv.raw, f"semantic match {ratio:.2f}", evidence=ev)
    if ratio >= 0.45:
        return CheckOutcome(
            RESULT_REVIEW, lc.raw, inv.raw, f"semantic similarity {ratio:.2f} — partial overlap",
            suggested_action="Verify the goods description on the invoice corresponds with the LC description (UCP 600 Art. 18(c)).",
            severity="medium", evidence=ev,
        )
    return CheckOutcome(
        RESULT_DISCREPANCY, lc.raw, inv.raw, f"semantic similarity only {ratio:.2f}",
        suggested_action="Re-issue the invoice with a description that corresponds to the credit; UCP 600 Art. 18(c) requires the invoice description to correspond with that in the credit.",
        severity="high", evidence=ev,
    )


def check_goods_desc_invoice_vs_packing_list(ctx: ComparisonContext) -> CheckOutcome:
    if "commercial_invoice" not in ctx.docs or "packing_list" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both Commercial Invoice and Packing List.")
    inv, pl = ctx.get("commercial_invoice", "goods_description"), ctx.get("packing_list", "goods_description")
    if not inv or not pl:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Compare goods descriptions manually.")
    ev = ctx.ev("commercial_invoice", "goods_description") + ctx.ev("packing_list", "goods_description")
    ratio = normalize_goods_pair(inv.raw, pl.raw)
    if ratio >= 0.70:
        return CheckOutcome(RESULT_PASS, pl.raw, inv.raw, f"semantic match {ratio:.2f}", evidence=ev)

    GENERAL_TERMS = {
        "garments", "ready made garments", "apparel", "clothing", "textiles", "shirts", "t-shirts",
        "goods", "general merchandise", "fabric", "cotton goods", "cargo", "wearing apparel",
    }
    pl_lower = pl.raw.lower()
    inv_lower = inv.raw.lower()
    is_general_term = any(term in pl_lower for term in GENERAL_TERMS) or ratio >= 0.40

    conflict_keywords = [
        ("shoe", "shirt"), ("footwear", "garment"), ("iron", "cotton"), ("chemical", "food"),
        ("electronics", "textile"), ("machinery", "apparel"),
    ]
    has_direct_conflict = any((k1 in inv_lower and k2 in pl_lower) or (k2 in inv_lower and k1 in pl_lower) for k1, k2 in conflict_keywords)

    if not has_direct_conflict and (is_general_term or ratio >= 0.35):
        return CheckOutcome(
            RESULT_PASS, pl.raw, inv.raw,
            f"General terms not conflicting per UCP 600 Art. 14(e) (similarity {ratio:.2f})",
            evidence=ev,
        )

    return CheckOutcome(
        RESULT_DISCREPANCY, pl.raw, inv.raw, f"semantic conflict/dissimilarity (ratio {ratio:.2f})",
        suggested_action="Correct whichever document mis-describes the goods; per UCP 600 Art. 14(e), non-invoice documents may use general terms but must not conflict.",
        severity="high", evidence=ev,
    )


def _name_match(a: str, b: str) -> float:
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return 0.0
    if na == nb or na in nb or nb in na:
        return 1.0
    return similarity(na, nb)


def _party_check(ctx: ComparisonContext, ref_doc: str, ref_field: str, cmp_doc: str, cmp_field: str, label: str, rule: str) -> CheckOutcome:
    if ref_doc not in ctx.docs or cmp_doc not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference=f"Requires both {ref_doc} and {cmp_doc}.")
    a, b = ctx.get(cmp_doc, cmp_field), ctx.get(ref_doc, ref_field)
    if not a or not b:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action=f"Verify {label} manually.")
    ev = ctx.ev(cmp_doc, cmp_field) + ctx.ev(ref_doc, ref_field)
    ratio = _name_match(a.raw, b.raw)
    if ratio >= 0.85:
        return CheckOutcome(RESULT_PASS, b.raw, a.raw, f"match {ratio:.2f}", evidence=ev)
    if ratio >= 0.6:
        return CheckOutcome(
            RESULT_REVIEW, b.raw, a.raw, f"similarity {ratio:.2f} — verify spelling/suffix",
            suggested_action=f"Check {label} spelling against the LC exactly; even minor deviations may be raised as a discrepancy.",
            severity="medium", evidence=ev,
        )
    return CheckOutcome(
        RESULT_DISCREPANCY, b.raw, a.raw, f"similarity only {ratio:.2f}",
        suggested_action=f"Correct {label} to match the LC exactly, or obtain an LC amendment naming the actual party.",
        severity="high", evidence=ev,
    )


def check_beneficiary_invoice_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    return _party_check(ctx, "lc", "beneficiary", "commercial_invoice", "exporter",
                        "the beneficiary/exporter", "UCP 600 Art. 18(a)(i); LC condition")


def check_beneficiary_packing_list_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    return _party_check(ctx, "lc", "beneficiary", "packing_list", "exporter",
                        "the beneficiary/exporter on the packing list", "UCP 600 Art. 14; LC condition")


def check_applicant_invoice_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    return _party_check(ctx, "lc", "applicant", "commercial_invoice", "buyer",
                        "the applicant/buyer", "UCP 600 Art. 14; LC condition")


def check_lc_reference_invoice(ctx: ComparisonContext) -> CheckOutcome:
    if "lc" not in ctx.docs or "commercial_invoice" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both LC and Commercial Invoice.")
    inv, lc = ctx.get("commercial_invoice", "lc_reference"), ctx.get("lc", "lc_number")
    if not inv or not lc:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify the LC reference cited on the invoice.")
    ev = ctx.ev("commercial_invoice", "lc_reference") + ctx.ev("lc", "lc_number")
    if normalize_lc_reference(inv.raw) == normalize_lc_reference(lc.raw):
        return CheckOutcome(RESULT_PASS, lc.raw, inv.raw, "match", evidence=ev)
    return CheckOutcome(
        RESULT_DISCREPANCY, lc.raw, inv.raw,
        f"Invoice cites {inv.raw} but the credit number is {lc.raw}",
        suggested_action="Correct the LC reference on the invoice to the exact credit number.",
        severity="high", evidence=ev,
    )


def check_lc_reference_packing_list(ctx: ComparisonContext) -> CheckOutcome:
    if "lc" not in ctx.docs or "packing_list" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both LC and Packing List.")
    pl, lc = ctx.get("packing_list", "lc_reference"), ctx.get("lc", "lc_number")
    if not pl or not lc:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify the LC reference cited on the packing list.")
    ev = ctx.ev("packing_list", "lc_reference") + ctx.ev("lc", "lc_number")
    if normalize_lc_reference(pl.raw) == normalize_lc_reference(lc.raw):
        return CheckOutcome(RESULT_PASS, lc.raw, pl.raw, "match", evidence=ev)
    return CheckOutcome(
        RESULT_DISCREPANCY, lc.raw, pl.raw,
        f"Packing list cites {pl.raw} but the credit number is {lc.raw}",
        suggested_action="Correct the LC reference on the packing list.",
        severity="high", evidence=ev,
    )


def check_invoice_date_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    if "commercial_invoice" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Commercial Invoice not present in presentation.")
    inv = ctx.get("commercial_invoice", "invoice_date")
    if not inv:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify the invoice date.")
    inv_iso = normalize_date(inv.normalized or inv.raw)
    if not inv_iso:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify the invoice date format.")

    lc_issue = ctx.get("lc", "issue_date")
    lc_expiry = ctx.get("lc", "expiry_date")
    ev = ctx.ev("commercial_invoice", "invoice_date")
    if lc_issue:
        ev = ev + ctx.ev("lc", "issue_date")
    if lc_expiry:
        ev = ev + ctx.ev("lc", "expiry_date")
        exp_iso = normalize_date(lc_expiry.normalized or lc_expiry.raw)
        if not exp_iso:
            return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify the LC expiry date format.")
        if inv_iso > exp_iso:
            return CheckOutcome(
                RESULT_DISCREPANCY, f"on/before {exp_iso}", inv_iso,
                "Invoice is dated after the credit expiry date",
                suggested_action="Obtain an LC expiry extension before presenting documents.",
                severity="high", evidence=ev,
            )
        iss_iso = normalize_date(lc_issue.normalized or lc_issue.raw) if lc_issue else None
        note = "within LC validity"
        if iss_iso and inv_iso < iss_iso:
            note = "within LC validity (pre-dating permitted per UCP 600 Art. 14(i))"
        return CheckOutcome(RESULT_PASS, f"on/before {exp_iso}", inv_iso, note, evidence=ev)
    if "lc" in ctx.docs:
        return CheckOutcome(RESULT_INSUFFICIENT, actual=inv_iso, suggested_action="LC expiry date missing for invoice validity comparison.", evidence=ev)
    return CheckOutcome(RESULT_NA, difference="No LC in presentation for validity window check.", evidence=ev)


def check_expiry_vs_latest_shipment(ctx: ComparisonContext) -> CheckOutcome:
    if "lc" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="LC not present in presentation.")
    expiry = ctx.get("lc", "expiry_date")
    ship = ctx.get("lc", "latest_shipment_date")
    if not ship:
        return CheckOutcome(RESULT_NA, difference="No latest shipment date specified in LC.")
    if not expiry:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify LC expiry date against latest shipment date.")

    exp_iso = normalize_date(expiry.normalized or expiry.raw)
    ship_iso = normalize_date(ship.normalized or ship.raw)
    if not exp_iso or not ship_iso:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify LC expiry and shipment date formats.")

    ev = ctx.ev("lc", "expiry_date") + ctx.ev("lc", "latest_shipment_date")
    if exp_iso >= ship_iso:
        return CheckOutcome(RESULT_PASS, f"expiry >= {ship_iso}", exp_iso, "valid", evidence=ev)
    return CheckOutcome(
        RESULT_REVIEW, f"expiry >= {ship_iso}", exp_iso,
        "LC expires before the latest shipment date — the credit may be unusable",
        suggested_action="Request an LC amendment extending the expiry date.",
        severity="high", evidence=ev,
    )


_REQUIRED_BY_DOCTYPE = {
    "lc": [("lc_number", "LC number"), ("currency", "LC currency"), ("amount", "LC amount"),
           ("expiry_date", "LC expiry date"), ("beneficiary", "Beneficiary"), ("applicant", "Applicant")],
    "commercial_invoice": [("invoice_number", "Invoice number"), ("total_amount", "Invoice total"),
                           ("currency", "Invoice currency"), ("exporter", "Exporter"), ("buyer", "Buyer")],
    "packing_list": [("total_quantity", "Total quantity")],
}


def check_missing_required_fields(ctx: ComparisonContext):
    """Yields one synthetic outcome per missing field (all flagged insufficient evidence)."""
    outcomes = []
    for doc_type, required in _REQUIRED_BY_DOCTYPE.items():
        if doc_type not in ctx.docs:
            continue
        for field_name, label in required:
            if not ctx.get(doc_type, field_name):
                outcomes.append((field_name, label, doc_type))
    return outcomes


# Required-documents coverage vs uploaded set
_REQ_DOC_KEYWORDS = [
    ("inspection certificate", "inspection_certificate", "Inspection Certificate"),
    ("certificate of origin", "certificate_of_origin", "Certificate of Origin"),
    ("insurance certificate", "insurance_certificate", "Insurance Certificate"),
    ("bill of lading", "bill_of_lading", "Bill of Lading"),
    ("packing list", "packing_list", "Packing List"),
    ("commercial invoice", "commercial_invoice", "Commercial Invoice"),
]


def check_required_documents_present(ctx: ComparisonContext):
    req = ctx.get("lc", "required_documents")
    if not req:
        return []
    text = req.raw.lower()
    missing = []
    uploaded_types = {d.document_type for d in ctx.docs.values()}
    for keyword, doc_type, label in _REQ_DOC_KEYWORDS:
        if keyword in text and doc_type not in uploaded_types:
            missing.append((keyword, label))
    return missing


# ---------------------------------------------------------------------------
# Comparison registry (ruleset metadata)
# ---------------------------------------------------------------------------

CHECKS: list[dict[str, Any]] = [
    {"id": "CUR-001", "category": "financial", "field": "currency", "rule": "UCP 600 Art. 18(b); LC currency condition",
     "title": "Invoice currency must match LC currency", "fn": check_invoice_currency_vs_lc,
     "default_severity": "high"},
    {"id": "AMT-001", "category": "financial", "field": "total_amount", "rule": "UCP 600 Art. 18(a); LC amount & tolerance condition",
     "title": "Invoice total must not exceed LC amount (plus tolerance)", "fn": check_invoice_amount_vs_lc,
     "default_severity": "high"},
    {"id": "QTY-001", "category": "goods", "field": "quantity", "rule": "LC quantity condition; tolerance wording",
     "title": "Invoice quantity vs LC quantity (within tolerance)", "fn": check_quantity_invoice_vs_lc,
     "default_severity": "high"},
    {"id": "QTY-002", "category": "goods", "field": "quantity", "rule": "ISBP 821 — consistency of the presentation (Art. A19–A21)",
     "title": "Invoice quantity must correspond with packing list", "fn": check_quantity_invoice_vs_packing_list,
     "default_severity": "high"},
    {"id": "GDS-001", "category": "goods", "field": "goods_description", "rule": "UCP 600 Art. 18(c)",
     "title": "Invoice goods description must correspond with LC", "fn": check_goods_desc_invoice_vs_lc,
     "default_severity": "high"},
    {"id": "GDS-002", "category": "goods", "field": "goods_description", "rule": "ISBP 821 — invoice & packing list consistency",
     "title": "Invoice goods description must correspond with packing list", "fn": check_goods_desc_invoice_vs_packing_list,
     "default_severity": "medium"},
    {"id": "PRT-001", "category": "party", "field": "beneficiary", "rule": "UCP 600 Art. 18(a)(i); LC beneficiary condition",
     "title": "Invoice exporter must match LC beneficiary", "fn": check_beneficiary_invoice_vs_lc,
     "default_severity": "high"},
    {"id": "PRT-002", "category": "party", "field": "beneficiary", "rule": "UCP 600 Art. 14(a); LC beneficiary condition",
     "title": "Packing list exporter must match LC beneficiary", "fn": check_beneficiary_packing_list_vs_lc,
     "default_severity": "high"},
    {"id": "PRT-003", "category": "party", "field": "applicant", "rule": "UCP 600 Art. 14(a); LC applicant condition",
     "title": "Invoice buyer must match LC applicant", "fn": check_applicant_invoice_vs_lc,
     "default_severity": "high"},
    {"id": "REF-001", "category": "reference", "field": "lc_reference", "rule": "LC condition — documents must cite the credit",
     "title": "Invoice must reference the LC number", "fn": check_lc_reference_invoice,
     "default_severity": "high"},
    {"id": "REF-002", "category": "reference", "field": "lc_reference", "rule": "LC condition — documents must cite the credit",
     "title": "Packing list must reference the LC number", "fn": check_lc_reference_packing_list,
     "default_severity": "medium"},
    {"id": "WGT-001", "category": "goods", "field": "gross_weight", "rule": "ISBP 821 — packing list weight consistency",
     "title": "Gross weight must not be less than net weight", "fn": check_gross_vs_net_weight,
     "default_severity": "medium"},
    {"id": "FIN-002", "category": "financial", "field": "total_amount", "rule": "ISBP 821 — arithmetic consistency of invoice",
     "title": "Quantity × unit price must equal invoice total", "fn": check_invoice_arithmetic,
     "default_severity": "medium"},
    {"id": "DAT-001", "category": "date", "field": "invoice_date", "rule": "UCP 600 Art. 14(i), 6(d)(i); LC validity window",
     "title": "Invoice date must fall within LC validity", "fn": check_invoice_date_vs_lc,
     "default_severity": "medium"},
    {"id": "DAT-002", "category": "date", "field": "expiry_date", "rule": "UCP 600 Art. 6(d)(i); LC condition",
     "title": "LC expiry must be on/after latest shipment date", "fn": check_expiry_vs_latest_shipment,
     "default_severity": "high"},
    {"id": "SHP-001", "category": "shipment", "field": "port_of_loading", "rule": "UCP 600 Art. 20(a)(iii); LC condition — ports of loading/discharge",
     "title": "B/L ports of loading/discharge must match LC", "fn": check_ports_consistency,
     "default_severity": "high"},
    {"id": "SHP-002", "category": "shipment", "field": "shipped_on_board_date", "rule": "UCP 600 Art. 20(a)(ii)",
     "title": "B/L shipped on board date must not be later than LC latest shipment date", "fn": check_bl_shipped_on_board_vs_lc_latest_shipment,
     "default_severity": "critical"},
    {"id": "SHP-003", "category": "shipment", "field": "clean_on_board_status", "rule": "UCP 600 Art. 27",
     "title": "Transport document must be clean on board without claused notations", "fn": check_bl_clean_on_board,
     "default_severity": "critical"},
    {"id": "INS-001", "category": "insurance", "field": "insured_amount", "rule": "UCP 600 Art. 28(f)(ii), Art. 28(a)",
     "title": "Insurance cover must be at least 110% of CIF/CIP value in credit currency", "fn": check_insurance_amount_vs_invoice,
     "default_severity": "critical"},
    {"id": "INS-002", "category": "insurance", "field": "effective_date", "rule": "UCP 600 Art. 28(e)",
     "title": "Insurance effective date must not be later than shipment date", "fn": check_insurance_effective_date_vs_shipment,
     "default_severity": "critical"},
    {"id": "COO-001", "category": "document", "field": "country_of_origin", "rule": "ISBP 821 para L1; UCP 600 Art. 14",
     "title": "Certificate of Origin country must correspond with presentation", "fn": check_coo_parties_and_country,
     "default_severity": "high"},
    {"id": "ISP-001", "category": "document", "field": "conformity_statement", "rule": "ISBP 821; UCP 600 Art. 14",
     "title": "Inspection certificate must certify conformity without adverse notation", "fn": check_inspection_conformity,
     "default_severity": "critical"},
]


def iter_checks():
    for c in CHECKS:
        yield c


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def run_comparisons(db, audit_id: str) -> dict:
    """Execute all checks; persist ComparisonResult rows, RuleEvaluation rows and Findings."""
    ctx = ComparisonContext(db, audit_id)

    # Idempotent re-run: drop previous comparison artifacts
    db.query(ComparisonResult).filter(ComparisonResult.audit_id == audit_id).delete()
    db.query(RuleEvaluation).filter(RuleEvaluation.audit_id == audit_id).delete()
    db.query(Finding).filter(Finding.audit_id == audit_id).delete()

    counts = {"pass": 0, "potential_discrepancy": 0, "review_required": 0,
              "not_applicable": 0, "insufficient_evidence": 0, "findings": 0}

    for check in iter_checks():
        outcome = check["fn"](ctx)
        counts[outcome.result] += 1
        db.add(ComparisonResult(
            audit_id=audit_id, comparison_id=check["id"], category=check["category"],
            source_documents=list({e.document_id for e in outcome.evidence}),
            field=check["field"], expected=str(outcome.expected)[:1000], actual=str(outcome.actual)[:1000],
            difference=outcome.difference[:1000], rule_reference=check["rule"], result=outcome.result,
            evidence=[e.as_dict() for e in outcome.evidence],
        ))
        db.add(RuleEvaluation(
            audit_id=audit_id, rule_id=check["id"], result=outcome.result,
            details={"rule": check["rule"], "expected": outcome.expected, "actual": outcome.actual},
        ))
        if outcome.result in (RESULT_DISCREPANCY, RESULT_REVIEW, RESULT_INSUFFICIENT):
            severity = outcome.severity or (
                check["default_severity"] if outcome.result == RESULT_DISCREPANCY else "low" if outcome.result == RESULT_INSUFFICIENT else "medium"
            )
            db.add(_finding_from_outcome(audit_id, check, outcome, severity))
            counts["findings"] += 1

    # Missing required *fields* → insufficient evidence findings (informational/low)
    for field_name, label, doc_type in check_missing_required_fields(ctx):
        doc = ctx.docs.get(doc_type)
        findings_doc = doc.original_filename if doc else doc_type
        f = Finding(
            audit_id=audit_id, category="required_field",
            title=f"Missing {label} in {findings_doc}",
            description=f"The extraction engine could not locate “{label}” in the {findings_doc}. "
                        f"The field is required for a complete examination. Verify the document manually and, if present, enter it on the Extraction tab so it participates in comparisons.",
            severity="low", status="open",
            rule_reference="UCP 600 Art. 14(a) — data not stated can be in any form; examiner discretion",
            related_documents=[{"document_id": doc.id, "filename": findings_doc}] if doc else [],
            related_fields=[field_name],
            expected_value=label, actual_value="(missing)", difference="field not found",
            evidence=[],
            suggested_action=f"Enter the {label} manually on the Extraction tab, or confirm it is genuinely absent.",
        )
        db.add(f)
        counts["findings"] += 1

    # Missing required *documents* vs LC requirements
    for keyword, label in check_required_documents_present(ctx):
        f = Finding(
            audit_id=audit_id, category="required_document",
            title=f"LC may require a {label}, but none was uploaded",
            description=f"The LC text lists “{keyword}” among its required documents, but no document of that type was supplied with this presentation. "
                        f"Under UCP 600 Art. 14(a) every stipulated document must be examined; a missing stipulated document is a discrepancy. Upload the document or obtain an LC amendment waiving it.",
            severity="medium", status="open",
            rule_reference="UCP 600 Art. 14(a) & Art. 14(d); LC condition — required documents",
            related_documents=[], related_fields=[],
            expected_value=f"{label} stipulated in LC", actual_value="(not uploaded)",
            difference="required document missing", evidence=[],
            suggested_action=f"Upload the {label}, or request an amendment to the credit dispensing with it.",
        )
        db.add(f)
        counts["findings"] += 1

    db.flush()
    return counts


def _finding_from_outcome(audit_id: str, check: dict, outcome: CheckOutcome, severity: str) -> Finding:
    cat = check["category"]
    title = check["title"]
    description = (
        f"{title}. Verified value: “{outcome.actual or '—'}” vs expected “{outcome.expected or '—'}”. "
        f"{('Difference: ' + outcome.difference + '. ') if outcome.difference else ''}"
        f"Governing reference: {check['rule']}."
    )
    return Finding(
        audit_id=audit_id, category=cat, title=title, description=description,
        severity=severity, status="open", rule_reference=check["rule"],
        related_documents=[{"document_id": e.document_id, "filename": e.filename} for e in {e.document_id: e for e in outcome.evidence}.values()],
        related_fields=[check["field"]],
        expected_value=str(outcome.expected)[:1000], actual_value=str(outcome.actual)[:1000],
        difference=outcome.difference[:1000],
        evidence=[e.as_dict() for e in outcome.evidence],
        suggested_action=outcome.suggested_action or "Review the cited documents and obtain the correction from the responsible issuer.",
    )
