"""Canonical deterministic financial rules: currency, amount, tolerance, quantity, and weight arithmetic."""
import re
from decimal import ROUND_HALF_UP, Decimal

from ..normalization import normalize_currency
from .context import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_NA,
    RESULT_PASS,
    RESULT_REVIEW,
    CheckOutcome,
    ComparisonContext,
)

DISCRETE_UNITS = {
    "pcs", "pc", "piece", "pieces", "unit", "units", "carton", "cartons",
    "set", "sets", "pair", "pairs", "dozen", "dozens", "pkg", "pkgs", "package", "packages",
}


def parse_lc_tolerance_ratio(ctx: ComparisonContext) -> Decimal:
    """Parse LC percentage tolerance (e.g. '5/5', '+/- 5%', '2.5%') as a Decimal ratio.

    Only a SWIFT-style ``plus/minus`` pair (first number wins) or a number
    explicitly followed by ``%`` counts as tolerance — a bare preceding
    number (year, amount, days) must never be mistaken for the tolerance.
    """
    f = ctx.get("lc", "tolerance")
    if not f:
        return Decimal("0")
    raw = f.normalized or f.raw or ""
    m = re.search(r"(\d+(?:\.\d+)?)\s*/\s*\d+(?:\.\d+)?", raw)
    if not m:
        m = re.search(r"(\d+(?:\.\d+)?)\s*%", raw)
    if not m:
        return Decimal("0")
    return Decimal(m.group(1)) / Decimal("100")


def check_invoice_currency_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    if "lc" not in ctx.docs or "commercial_invoice" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both LC and Commercial Invoice.")
    lc_c = ctx.get("lc", "currency")
    inv_c = ctx.get("commercial_invoice", "currency")
    if not lc_c or not inv_c:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify the currency on both LC and Commercial Invoice.")

    lc_norm = normalize_currency(lc_c.normalized or lc_c.raw)
    inv_norm = normalize_currency(inv_c.normalized or inv_c.raw)
    if not lc_norm or not inv_norm:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify the currency on both LC and Commercial Invoice.")

    ev = ctx.ev("commercial_invoice", "currency") + ctx.ev("lc", "currency")
    if lc_norm == inv_norm:
        return CheckOutcome(RESULT_PASS, expected=lc_norm, actual=inv_norm, difference="0", evidence=ev)
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=lc_norm,
        actual=inv_norm,
        difference=f"Invoice in {inv_norm}, LC requires {lc_norm}.",
        suggested_action="Re-issue the commercial invoice in the LC currency, or obtain an LC amendment from the issuing bank.",
        severity="high",
        evidence=ev,
    )


def check_invoice_amount_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    if "lc" not in ctx.docs or "commercial_invoice" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both LC and Commercial Invoice.")
    inv_amt = ctx.num("commercial_invoice", "total_amount")
    if inv_amt is None:
        inv_amt = ctx.num("commercial_invoice", "amount")
    lc_amt = ctx.num("lc", "amount")
    if inv_amt is None or lc_amt is None:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Locate and verify total amounts on both LC and Commercial Invoice.")
    if lc_amt == 0:
        # Division by the LC amount below would raise DivisionByZero; a zero
        # LC amount is an extraction problem, not a pass.
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="LC amount extracted as zero — verify the credit amount manually.")
    if inv_amt < 0:
        return CheckOutcome(
            RESULT_REVIEW,
            expected=f">= 0",
            actual=f"{inv_amt:,.2f}",
            difference="Invoice total is negative — verify sign/extraction before comparing to the LC amount.",
            suggested_action="Confirm the invoice total on the source document; a presentation invoice total should not be negative.",
            severity="medium",
            evidence=ctx.ev("commercial_invoice", "total_amount") + ctx.ev("lc", "amount"),
        )

    tol = parse_lc_tolerance_ratio(ctx)
    limit = lc_amt * (Decimal("1") + tol)
    ev = ctx.ev("commercial_invoice", "total_amount") + ctx.ev("lc", "amount")

    # Never compare bare numbers across currencies (no implicit conversion):
    # when both currencies are known and differ, the numeric comparison is
    # meaningless — CUR-001 already reports the currency discrepancy.
    lc_c = ctx.get("lc", "currency")
    inv_c = ctx.get("commercial_invoice", "currency")
    if lc_c and inv_c:
        lc_norm = normalize_currency(lc_c.normalized or lc_c.raw)
        inv_norm = normalize_currency(inv_c.normalized or inv_c.raw)
        if lc_norm and inv_norm and lc_norm != inv_norm:
            return CheckOutcome(
                RESULT_REVIEW,
                expected=f"{lc_amt:,.2f} {lc_norm}",
                actual=f"{inv_amt:,.2f} {inv_norm}",
                difference=f"Currencies differ (invoice {inv_norm} vs LC {lc_norm}); amount comparison requires matching currencies.",
                suggested_action="Align the invoice currency with the LC currency (see CUR-001) before comparing amounts.",
                severity="medium",
                evidence=ev,
            )
    expected = f"<= {limit:,.2f} (LC {lc_amt:,.2f} +{tol * 100:.1f}% tol)"
    if inv_amt > limit:
        diff = inv_amt - limit
        return CheckOutcome(
            RESULT_DISCREPANCY,
            expected=f"<= {limit:,.2f}",
            actual=f"{inv_amt:,.2f}",
            difference=f"Invoice exceeds allowed LC amount by {diff:,.2f} ({(diff / lc_amt * 100):.1f}% over limit).",
            suggested_action="Request an LC amendment for the higher amount before presentation, or reduce the invoice amount to fit the credit.",
            severity="high",
            evidence=ev,
        )
    return CheckOutcome(RESULT_PASS, expected=expected, actual=f"{inv_amt:,.2f}", difference="within tolerance", evidence=ev)


def check_quantity_invoice_vs_lc(ctx: ComparisonContext) -> CheckOutcome:
    if "lc" not in ctx.docs or "commercial_invoice" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both LC and Commercial Invoice.")
    inv_q, inv_u = ctx.qty("commercial_invoice", "quantity")
    lc_q, lc_u = ctx.qty("lc", "quantity")
    if inv_q is None or lc_q is None:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify quantities manually on both LC and Commercial Invoice.")

    lc_tol = parse_lc_tolerance_ratio(ctx)
    unit_str = (lc_u or inv_u or "").lower().strip()
    is_discrete = any(d == unit_str or unit_str.startswith(d) for d in DISCRETE_UNITS)

    if lc_tol > 0:
        tol = lc_tol
    elif is_discrete:
        # UCP 600 Art. 30(b): discrete packing units / individual items do NOT get the 5% default tolerance.
        tol = Decimal("0")
    else:
        tol = Decimal("0.05")

    ev = ctx.ev("commercial_invoice", "quantity") + ctx.ev("lc", "quantity")
    if inv_u and lc_u and inv_u != lc_u:
        return CheckOutcome(
            RESULT_REVIEW,
            expected=f"{lc_q} {lc_u}",
            actual=f"{inv_q} {inv_u}",
            difference="Units differ between invoice and LC",
            suggested_action="Confirm both documents express quantities in the same unit of measure.",
            severity="medium",
            evidence=ev,
        )

    if lc_q == 0 and inv_q != 0:
        # Zero LC quantity with a non-zero invoice quantity is not an "exact
        # match" — the LC quantity extraction itself is suspect.
        return CheckOutcome(
            RESULT_INSUFFICIENT,
            expected=f"{lc_q} {lc_u}",
            actual=f"{inv_q} {inv_u}",
            difference="LC quantity extracted as zero while the invoice quantity is non-zero.",
            suggested_action="Verify the LC quantity on the source document.",
            evidence=ev,
        )
    delta = abs(inv_q - lc_q) / lc_q if lc_q else Decimal("0")
    if delta <= tol:
        tol_desc = (
            f"{delta * 100:.1f}% within tolerance (tol: {tol * 100:.0f}%)"
            if tol > 0
            else "exact match (0% tolerance for discrete items per UCP 600 Art. 30(b))"
        )
        return CheckOutcome(RESULT_PASS, expected=f"{lc_q}", actual=f"{inv_q}", difference=tol_desc, evidence=ev)

    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f"{lc_q}",
        actual=f"{inv_q}",
        difference=(
            f"Quantity differs by {delta * 100:.1f}% ({'+' if inv_q > lc_q else '-'}{abs(inv_q - lc_q)})"
            + (" — discrete units permit 0% tolerance under UCP 600 Art. 30(b)" if is_discrete and lc_tol == 0 else "")
        ),
        suggested_action="Check whether the LC permits quantity tolerance; otherwise amend the LC or align quantities.",
        severity="high",
        evidence=ev,
    )


def check_quantity_invoice_vs_packing_list(ctx: ComparisonContext) -> CheckOutcome:
    if "commercial_invoice" not in ctx.docs or "packing_list" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both Commercial Invoice and Packing List.")
    inv_q, inv_u = ctx.qty("commercial_invoice", "quantity")
    pl_field = "total_quantity" if ctx.get("packing_list", "total_quantity") else "quantity"
    pl_q, pl_u = ctx.qty("packing_list", pl_field)
    if inv_q is None or pl_q is None:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify invoice and packing list quantities manually.")

    ev = ctx.ev("commercial_invoice", "quantity") + ctx.ev("packing_list", pl_field)
    if inv_u and pl_u and inv_u != pl_u:
        return CheckOutcome(
            RESULT_REVIEW,
            expected=f"{pl_q} {pl_u}",
            actual=f"{inv_q} {inv_u}",
            difference="Quantity units differ between invoice and packing list",
            suggested_action="Verify unit consistency between Commercial Invoice and Packing List.",
            severity="medium",
            evidence=ev,
        )
    if inv_q == pl_q:
        return CheckOutcome(RESULT_PASS, expected=str(pl_q), actual=str(inv_q), difference="0", evidence=ev)
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=str(pl_q),
        actual=str(inv_q),
        difference=f"Quantity mismatch: invoice {inv_q} vs packing list {pl_q} (difference {abs(inv_q - pl_q)})",
        suggested_action="Correct the invoice or packing list so quantities correspond exactly.",
        severity="high",
        evidence=ev,
    )


def check_gross_vs_net_weight(ctx: ComparisonContext) -> CheckOutcome:
    if "packing_list" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Packing List not present in presentation.")
    gross, net = ctx.num("packing_list", "gross_weight"), ctx.num("packing_list", "net_weight")
    if gross is None or net is None:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify gross and net weights on the packing list.")
    ev = ctx.ev("packing_list", "gross_weight") + ctx.ev("packing_list", "net_weight")
    if gross >= net:
        return CheckOutcome(RESULT_PASS, expected=f"gross >= net ({net})", actual=str(gross), difference="consistent", evidence=ev)
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f"gross >= net ({net})",
        actual=f"gross {gross} < net {net}",
        difference="Gross weight is lower than net weight — physically inconsistent.",
        suggested_action="Recalculate gross/net weights; the packing list must be corrected before presentation.",
        severity="high",
        evidence=ev,
    )


def check_invoice_arithmetic(ctx: ComparisonContext) -> CheckOutcome:
    if "commercial_invoice" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Commercial Invoice not present in presentation.")
    qty, _ = ctx.qty("commercial_invoice", "quantity")
    unit = ctx.num("commercial_invoice", "unit_price")
    total = ctx.num("commercial_invoice", "total_amount")
    if qty is None or unit is None or total is None:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify unit price x quantity = total manually.")
    expected = (qty * unit).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if expected == 0:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Invoice quantity x unit price resolved to zero.")
    ev = (
        ctx.ev("commercial_invoice", "quantity")
        + ctx.ev("commercial_invoice", "unit_price")
        + ctx.ev("commercial_invoice", "total_amount")
    )
    # abs(expected): with a negative expected (credit-note lines) the raw
    # ratio is negative and would pass any mismatch as "consistent".
    delta = abs(total - expected) / abs(expected)
    if delta <= Decimal("0.005"):
        return CheckOutcome(
            RESULT_PASS,
            expected=str(expected),
            actual=str(total),
            difference=f"arithmetic consistent ({delta * 100:.2f}%)",
            evidence=ev,
        )
    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f"{expected:,.2f}",
        actual=f"{total:,.2f}",
        difference=f"Unit price x quantity = {expected:,.2f}, invoice total is {total:,.2f} (delta {delta * 100:.1f}%)",
        suggested_action="Recalculate the invoice line extensions and total; arithmetic errors are routinely refused.",
        severity="medium",
        evidence=ev,
    )
