"""Insurance verification rules: UCP 600 Article 28 compliance."""
from decimal import Decimal

from ..normalization import parse_amount
from .context import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_NA,
    RESULT_PASS,
    CheckOutcome,
    ComparisonContext,
    EvidenceRef,
)


def check_insurance_amount_vs_invoice(ctx: ComparisonContext) -> CheckOutcome:
    """
    UCP 600 Article 28(f)(ii):
    The amount of insurance coverage must be at least 110% of the CIF or CIP value of the goods,
    and in the currency of the credit (Article 28(a)).
    """
    ins_doc = ctx.docs.get("insurance_certificate")
    if not ins_doc:
        return CheckOutcome(RESULT_NA)

    ins_amt = ctx.get("insurance_certificate", "insured_amount")
    ins_curr = ctx.get("insurance_certificate", "currency")
    inv_amt = ctx.get("commercial_invoice", "total_amount") or ctx.get("lc", "amount")
    lc_curr = ctx.get("lc", "currency")

    if not ins_amt or not inv_amt:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Insured amount or invoice amount missing.")

    i_val = parse_amount(ins_amt.raw) or parse_amount(ins_amt.normalized)
    base_val = parse_amount(inv_amt.raw) or parse_amount(inv_amt.normalized)
    if i_val is None or base_val is None:
        return CheckOutcome(RESULT_INSUFFICIENT)

    ev = [
        EvidenceRef(ins_amt.document_id, ins_amt.filename, ins_amt.page, ins_amt.evidence_text, "insured_amount"),
        EvidenceRef(inv_amt.document_id, inv_amt.filename, inv_amt.page, inv_amt.evidence_text, "amount"),
    ]

    # Currency match check (UCP 600 Art 28a)
    if ins_curr and lc_curr and ins_curr.normalized != lc_curr.normalized:
        return CheckOutcome(
            RESULT_DISCREPANCY,
            expected=f"{lc_curr.normalized} (Credit Currency)",
            actual=ins_curr.normalized,
            difference=f"Insurance policy currency ({ins_curr.normalized}) does not match credit currency ({lc_curr.normalized}).",
            suggested_action="Reissue insurance certificate in the credit currency per UCP 600 Article 28(a).",
            severity="critical",
            evidence=ev,
        )

    # Determine required coverage percentage: credit stipulation or default 110% per UCP 600 Art. 28(f)(ii)
    import re
    req_pct = Decimal("1.10")
    pct_label = "110% default"
    lc_cond = ctx.get("lc", "insurance_conditions") or ctx.get("lc", "required_documents")
    if lc_cond and lc_cond.raw:
        m_pct = re.search(r"(\d{2,3})\s*%", lc_cond.raw)
        if m_pct:
            pct_val = Decimal(m_pct.group(1))
            if Decimal("50") <= pct_val <= Decimal("200"):
                req_pct = pct_val / Decimal("100")
                pct_label = f"{pct_val}% per LC"

    min_required = (base_val * req_pct).quantize(Decimal("0.01"))
    if i_val >= min_required:
        return CheckOutcome(RESULT_PASS, expected=f">= {min_required} ({pct_label})", actual=str(i_val), evidence=ev)

    diff = min_required - i_val
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f">= {min_required} ({pct_label} of {base_val})",
        actual=str(i_val),
        difference=f"Insurance coverage is under-insured by {diff} (less than {pct_label}).",
        suggested_action=f"Increase insurance coverage to at least {pct_label} of CIF/CIP value per UCP 600 Article 28(f)(ii).",
        severity="high",
        evidence=ev,
    )


def check_insurance_effective_date_vs_shipment(ctx: ComparisonContext) -> CheckOutcome:
    """
    UCP 600 Article 28(e):
    The date of the insurance document must be no later than the date of shipment,
    unless it appears from the insurance document that the cover is effective from a date
    not later than the date of shipment.
    """
    ins_date = ctx.get("insurance_certificate", "effective_date")
    ship_date = ctx.get("bill_of_lading", "shipped_on_board_date")

    if not ins_date or not ship_date:
        return CheckOutcome(RESULT_NA if not ins_date else RESULT_INSUFFICIENT, suggested_action="Insurance date or shipment date not extracted.")

    ev = [
        EvidenceRef(ins_date.document_id, ins_date.filename, ins_date.page, ins_date.evidence_text, "effective_date"),
        EvidenceRef(ship_date.document_id, ship_date.filename, ship_date.page, ship_date.evidence_text, "shipped_on_board_date"),
    ]

    if ins_date.normalized <= ship_date.normalized:
        return CheckOutcome(RESULT_PASS, expected=f"<= {ship_date.normalized}", actual=ins_date.normalized, evidence=ev)

    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f"Insurance effective date <= {ship_date.normalized} (Shipment Date)",
        actual=ins_date.normalized,
        difference=f"Insurance effective date ({ins_date.normalized}) is later than shipment date ({ship_date.normalized}).",
        suggested_action="Obtain endorsement confirming coverage was effective from or prior to shipment date (UCP 600 Art. 28e).",
        severity="critical",
        evidence=ev,
    )
