"""Insurance verification rules: UCP 600 Article 28 compliance."""
import re
from decimal import ROUND_HALF_UP, Decimal

from ..normalization import normalize_currency, normalize_date, parse_amount
from .context import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_NA,
    RESULT_PASS,
    RESULT_REVIEW,
    CheckOutcome,
    ComparisonContext,
)


def check_insurance_amount_vs_invoice(ctx: ComparisonContext) -> CheckOutcome:
    """
    UCP 600 Article 28(f)(ii):
    Insurance coverage must be at least 110% of CIF/CIP value (or LC stipulated %),
    and in the currency of the credit (Article 28(a)).
    """
    if "insurance_certificate" not in ctx.docs:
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
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify insured and invoice amounts manually.")
    if base_val == 0:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Base value (invoice/LC amount) extracted as zero — verify it manually before assessing coverage.")

    ev = ctx.ev("insurance_certificate", "insured_amount") + (
        ctx.ev("commercial_invoice", "total_amount") if ctx.get("commercial_invoice", "total_amount") else ctx.ev("lc", "amount")
    )

    if ins_curr and lc_curr:
        i_c = normalize_currency(ins_curr.normalized or ins_curr.raw)
        l_c = normalize_currency(lc_curr.normalized or lc_curr.raw)
        if i_c and l_c and i_c != l_c:
            return CheckOutcome(
                RESULT_DISCREPANCY,
                expected=f"{l_c} (Credit Currency)",
                actual=i_c,
                difference=f"Insurance policy currency ({i_c}) does not match credit currency ({l_c}).",
                suggested_action="Reissue insurance certificate in the credit currency per UCP 600 Article 28(a).",
                severity="critical",
                evidence=ev,
            )

    # Same no-mixing rule as AMT-001: insured amount vs invoice/LC base must
    # share a currency, otherwise the coverage comparison is meaningless.
    base_is_invoice = ctx.get("commercial_invoice", "total_amount") is not None
    base_curr = ctx.get("commercial_invoice", "currency") if base_is_invoice else lc_curr
    if ins_curr and base_curr:
        i_c2 = normalize_currency(ins_curr.normalized or ins_curr.raw)
        b_c = normalize_currency(base_curr.normalized or base_curr.raw)
        if i_c2 and b_c and i_c2 != b_c:
            return CheckOutcome(
                RESULT_REVIEW,
                expected=f"{base_val} {b_c} (base value currency)",
                actual=f"{i_val} {i_c2}",
                difference=f"Insurance currency ({i_c2}) differs from the base value currency ({b_c}); coverage comparison requires matching currencies.",
                suggested_action="Align the insurance certificate currency with the invoice/credit currency before comparing coverage.",
                severity="medium",
                evidence=ev,
            )

    req_pct = Decimal("1.10")
    pct_label = "110% default"
    lc_cond = ctx.get("lc", "insurance_conditions") or ctx.get("lc", "required_documents")
    if lc_cond and lc_cond.raw:
        m_pct = re.search(r"(\d{2,3}(?:\.\d+)?)\s*%", lc_cond.raw)
        if m_pct:
            pct_val = Decimal(m_pct.group(1))
            if Decimal("50") <= pct_val <= Decimal("200"):
                req_pct = pct_val / Decimal("100")
                pct_label = f"{pct_val}% per LC"

    min_required = (base_val * req_pct).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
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
    Insurance document date / effective date must be no later than the date of shipment.
    """
    if "insurance_certificate" not in ctx.docs or "bill_of_lading" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both Insurance Certificate and Bill of Lading.")

    ins_date_field = "effective_date" if ctx.get("insurance_certificate", "effective_date") else "issue_date"
    ins_date = ctx.get("insurance_certificate", ins_date_field)
    ship_date = ctx.get("bill_of_lading", "shipped_on_board_date")

    if not ins_date or not ship_date:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Insurance date or shipment date not extracted.")

    ins_iso = normalize_date(ins_date.normalized or ins_date.raw)
    ship_iso = normalize_date(ship_date.normalized or ship_date.raw)
    if not ins_iso or not ship_iso:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify insurance and shipment date formats manually.")

    ev = ctx.ev("insurance_certificate", ins_date_field) + ctx.ev("bill_of_lading", "shipped_on_board_date")
    if ins_iso <= ship_iso:
        return CheckOutcome(RESULT_PASS, expected=f"<= {ship_iso}", actual=ins_iso, difference="effective on/before shipment", evidence=ev)

    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f"<= {ship_iso} (Shipped on Board Date)",
        actual=ins_iso,
        difference=f"Insurance effective date ({ins_iso}) is later than shipment date ({ship_iso}) — goods uninsured at shipment (UCP 600 Art. 28(e)).",
        suggested_action="Obtain endorsement from insurer confirming coverage attached on or before shipment date.",
        severity="critical",
        evidence=ev,
    )
