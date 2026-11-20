# ==============================================================================
# PROPRIETARY & CONFIDENTIAL — TRADELOOM INTELLECTUAL PROPERTY
# Copyright (c) 2026 Sreyas Chowhan. All Rights Reserved.
# Strictly licensed for evaluation/judging purposes only under TradeLoom License.
# Commercial extraction, reverse engineering, or redistribution is prohibited.
# ==============================================================================
"""Financial rules: currency, amount, tolerance, quantity, and weight arithmetic."""
from decimal import Decimal

from ..normalization import parse_amount, parse_quantity
from .context import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_NA,
    RESULT_PASS,
    CheckOutcome,
    ComparisonContext,
    EvidenceRef,
)


def check_invoice_currency_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    lc_c = ctx.get("lc", "currency")
    inv_c = ctx.get("commercial_invoice", "currency")
    if not lc_c or not inv_c:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Extract or enter currency on both documents.")
    ev = [
        EvidenceRef(lc_c.document_id, lc_c.filename, lc_c.page, lc_c.evidence_text, "currency"),
        EvidenceRef(inv_c.document_id, inv_c.filename, inv_c.page, inv_c.evidence_text, "currency"),
    ]
    if lc_c.normalized == inv_c.normalized:
        return CheckOutcome(RESULT_PASS, expected=lc_c.normalized, actual=inv_c.normalized, evidence=ev)
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=lc_c.normalized,
        actual=inv_c.normalized,
        difference=f"Invoice in {inv_c.normalized}, LC requires {lc_c.normalized}.",
        suggested_action="Reissue commercial invoice in the currency stipulated in LC field 32B.",
        evidence=ev,
    )


def check_invoice_amount_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    lc_a = ctx.get("lc", "amount")
    inv_a = ctx.get("commercial_invoice", "total_amount") or ctx.get("commercial_invoice", "amount")
    if not lc_a or not inv_a:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Ensure total amount is extracted on both LC and Invoice.")

    lc_val = parse_amount(lc_a.raw) or parse_amount(lc_a.normalized)
    inv_val = parse_amount(inv_a.raw) or parse_amount(inv_a.normalized)
    if lc_val is None or inv_val is None:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Could not parse amounts numerically.")

    ev = [
        EvidenceRef(lc_a.document_id, lc_a.filename, lc_a.page, lc_a.evidence_text, "amount"),
        EvidenceRef(inv_a.document_id, inv_a.filename, inv_a.page, inv_a.evidence_text, "amount"),
    ]

    # Check LC tolerance field 39A (e.g. "05/05" -> 5%)
    tol_field = ctx.get("lc", "tolerance")
    max_pct = Decimal("0.0")
    if tol_field and tol_field.raw:
        import re
        m = re.search(r"(\d+)(?:\s*/\s*(\d+))?", tol_field.raw)
        if m:
            max_pct = Decimal(m.group(1)) / Decimal(100)

    max_allowed = lc_val * (Decimal(1) + max_pct)
    if inv_val <= max_allowed:
        return CheckOutcome(RESULT_PASS, expected=f"<= {max_allowed}", actual=str(inv_val), evidence=ev)

    excess = inv_val - max_allowed
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f"<= {max_allowed} (LC: {lc_val} + {max_pct*100}% tolerance)",
        actual=str(inv_val),
        difference=f"Invoice exceeds allowed LC amount by {excess}.",
        suggested_action="Reduce invoice total or seek LC amendment increasing credit amount.",
        severity="high",
        evidence=ev,
    )


def check_quantity_invoice_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    lc_q = ctx.get("lc", "quantity")
    inv_q = ctx.get("commercial_invoice", "quantity")
    if not lc_q or not inv_q:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify quantity is extracted on both documents.")

    l_qty, l_unit = parse_quantity(lc_q.raw)
    i_qty, i_unit = parse_quantity(inv_q.raw)
    if l_qty is None or i_qty is None:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Could not parse numeric quantity.")

    ev = [
        EvidenceRef(lc_q.document_id, lc_q.filename, lc_q.page, lc_q.evidence_text, "quantity"),
        EvidenceRef(inv_q.document_id, inv_q.filename, inv_q.page, inv_q.evidence_text, "quantity"),
    ]

    # UCP 600 Art 30b: 5% tolerance unless strictly forbidden
    tol = l_qty * Decimal("0.05")
    if (l_qty - tol) <= i_qty <= (l_qty + tol):
        return CheckOutcome(RESULT_PASS, expected=f"{l_qty} ±5%", actual=f"{i_qty} {i_unit}", evidence=ev)

    diff = i_qty - l_qty
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f"{l_qty} (allowed: {l_qty - tol} .. {l_qty + tol})",
        actual=f"{i_qty} {i_unit}",
        difference=f"Quantity differs by {diff} from LC specified quantity.",
        suggested_action="Ensure invoiced quantity complies with LC limits or obtain amendment.",
        severity="high",
        evidence=ev,
    )


def check_quantity_invoice_vs_packing_list(ctx: ComparisonContext) -> CheckOutcome:
    inv_q = ctx.get("commercial_invoice", "quantity")
    pl_q = ctx.get("packing_list", "quantity") or ctx.get("packing_list", "total_quantity")
    if not inv_q or not pl_q:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify quantity on invoice and packing list.")

    i_qty, _ = parse_quantity(inv_q.raw)
    p_qty, _ = parse_quantity(pl_q.raw)
    if i_qty is None or p_qty is None:
        return CheckOutcome(RESULT_INSUFFICIENT)

    ev = [
        EvidenceRef(inv_q.document_id, inv_q.filename, inv_q.page, inv_q.evidence_text, "quantity"),
        EvidenceRef(pl_q.document_id, pl_q.filename, pl_q.page, pl_q.evidence_text, "quantity"),
    ]
    if i_qty == p_qty:
        return CheckOutcome(RESULT_PASS, expected=str(i_qty), actual=str(p_qty), evidence=ev)
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=str(i_qty),
        actual=str(p_qty),
        difference=f"Invoice shows {i_qty}, Packing List shows {p_qty}.",
        suggested_action="Align total quantity between Commercial Invoice and Packing List.",
        severity="high",
        evidence=ev,
    )


def check_gross_vs_net_weight(ctx: ComparisonContext) -> CheckOutcome:
    gw = ctx.get("packing_list", "gross_weight") or ctx.get("commercial_invoice", "gross_weight")
    nw = ctx.get("packing_list", "net_weight") or ctx.get("commercial_invoice", "net_weight")
    if not gw or not nw:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Weight data missing.")

    gw_val, _ = parse_quantity(gw.raw)
    nw_val, _ = parse_quantity(nw.raw)
    if gw_val is None or nw_val is None:
        return CheckOutcome(RESULT_INSUFFICIENT)

    ev = [
        EvidenceRef(gw.document_id, gw.filename, gw.page, gw.evidence_text, "gross_weight"),
        EvidenceRef(nw.document_id, nw.filename, nw.page, nw.evidence_text, "net_weight"),
    ]
    if gw_val >= nw_val:
        return CheckOutcome(RESULT_PASS, expected=f">= {nw_val}", actual=str(gw_val), evidence=ev)
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f"Gross weight >= Net weight ({nw_val})",
        actual=str(gw_val),
        difference=f"Gross weight ({gw_val}) is less than net weight ({nw_val}).",
        suggested_action="Correct weight breakdown on packing list.",
        severity="high",
        evidence=ev,
    )


def check_invoice_arithmetic(ctx: ComparisonContext) -> CheckOutcome:
    inv = ctx.docs.get("commercial_invoice")
    if not inv:
        return CheckOutcome(RESULT_NA)
    tot = ctx.get("commercial_invoice", "total_amount")
    qty = ctx.get("commercial_invoice", "quantity")
    price = ctx.get("commercial_invoice", "unit_price")
    if not tot or not qty or not price:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Invoice fields for math verification not present.")

    t_val = parse_amount(tot.raw)
    q_val, _ = parse_quantity(qty.raw)
    p_val = parse_amount(price.raw)
    if t_val is None or q_val is None or p_val is None:
        return CheckOutcome(RESULT_INSUFFICIENT)

    expected = (q_val * p_val).quantize(Decimal("0.01"))
    ev = [
        EvidenceRef(tot.document_id, tot.filename, tot.page, tot.evidence_text, "total_amount"),
        EvidenceRef(qty.document_id, qty.filename, qty.page, qty.evidence_text, "quantity"),
        EvidenceRef(price.document_id, price.filename, price.page, price.evidence_text, "unit_price"),
    ]
    if abs(t_val - expected) <= Decimal("0.05"):
        return CheckOutcome(RESULT_PASS, expected=str(expected), actual=str(t_val), evidence=ev)
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=str(expected),
        actual=str(t_val),
        difference=f"Quantity ({q_val}) * Unit Price ({p_val}) = {expected}, but Total is {t_val}.",
        suggested_action="Correct arithmetic calculation on invoice.",
        severity="high",
        evidence=ev,
    )
