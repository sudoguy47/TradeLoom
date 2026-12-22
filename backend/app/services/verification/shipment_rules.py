"""Shipment rules: ports consistency, B/L shipped-on-board date, clean transport document."""
from ..normalization import normalize_date, normalize_port, similarity
from .context import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_NA,
    RESULT_PASS,
    RESULT_REVIEW,
    CheckOutcome,
    ComparisonContext,
)


def _ports_match(lc_val: str, bl_val: str) -> bool:
    nl, nb = normalize_port(lc_val), normalize_port(bl_val)
    if not nl or not nb:
        return False
    if nl == nb or nl in nb or nb in nl:
        return True
    return similarity(nl, nb) >= 0.70


def check_ports_consistency(ctx: ComparisonContext) -> CheckOutcome:
    if "lc" not in ctx.docs or "bill_of_lading" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both LC and Bill of Lading.")

    lc_pol = ctx.get("lc", "port_of_loading")
    lc_pod = ctx.get("lc", "port_of_discharge")
    bl_pol = ctx.get("bill_of_lading", "port_of_loading")
    bl_pod = ctx.get("bill_of_lading", "port_of_discharge")

    if not lc_pol and not lc_pod:
        return CheckOutcome(RESULT_NA, difference="No ports of loading/discharge stipulated on LC.")

    if (lc_pol and not bl_pol) or (lc_pod and not bl_pod):
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Port of loading or discharge not extracted on Bill of Lading.")

    ev = (
        ctx.ev("lc", "port_of_loading")
        + ctx.ev("bill_of_lading", "port_of_loading")
        + ctx.ev("lc", "port_of_discharge")
        + ctx.ev("bill_of_lading", "port_of_discharge")
    )

    if lc_pol and bl_pol and not _ports_match(lc_pol.normalized or lc_pol.raw, bl_pol.normalized or bl_pol.raw):
        return CheckOutcome(
            RESULT_DISCREPANCY,
            expected=lc_pol.raw,
            actual=bl_pol.raw,
            difference=f"Port of loading mismatch: LC requires {lc_pol.raw}, B/L shows {bl_pol.raw}.",
            suggested_action="Ensure B/L indicates the port of loading stipulated in the LC.",
            severity="high",
            evidence=ev,
        )

    if lc_pod and bl_pod and not _ports_match(lc_pod.normalized or lc_pod.raw, bl_pod.normalized or bl_pod.raw):
        return CheckOutcome(
            RESULT_DISCREPANCY,
            expected=lc_pod.raw,
            actual=bl_pod.raw,
            difference=f"Port of discharge mismatch: LC requires {lc_pod.raw}, B/L shows {bl_pod.raw}.",
            suggested_action="Ensure B/L indicates the port of discharge stipulated in the LC.",
            severity="high",
            evidence=ev,
        )

    expected_str = " / ".join(filter(None, [lc_pol.raw if lc_pol else "", lc_pod.raw if lc_pod else ""]))
    actual_str = " / ".join(filter(None, [bl_pol.raw if bl_pol else "", bl_pod.raw if bl_pod else ""]))
    return CheckOutcome(RESULT_PASS, expected=expected_str, actual=actual_str, difference="ports consistent", evidence=ev)


def check_bl_shipped_on_board_vs_lc_latest_shipment(ctx: ComparisonContext) -> CheckOutcome:
    """
    UCP 600 Article 20(a)(ii):
    Shipped-on-board date must NOT be later than the latest shipment date stated in the credit.
    """
    if "bill_of_lading" not in ctx.docs or "lc" not in ctx.docs:
        return CheckOutcome(RESULT_NA, difference="Requires both LC and Bill of Lading.")

    lc_ship = ctx.get("lc", "latest_shipment_date")
    bl_sob = ctx.get("bill_of_lading", "shipped_on_board_date")

    if not lc_ship:
        return CheckOutcome(RESULT_NA, difference="No latest shipment date specified in LC.")
    if not bl_sob:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Shipped on board date not found on Bill of Lading.")

    lc_iso = normalize_date(lc_ship.normalized or lc_ship.raw)
    bl_iso = normalize_date(bl_sob.normalized or bl_sob.raw)
    if not lc_iso or not bl_iso:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Verify shipment date format on LC and Bill of Lading.")

    ev = ctx.ev("lc", "latest_shipment_date") + ctx.ev("bill_of_lading", "shipped_on_board_date")
    if bl_iso <= lc_iso:
        return CheckOutcome(RESULT_PASS, expected=f"<= {lc_iso}", actual=bl_iso, difference="timely shipment", evidence=ev)

    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f"<= {lc_iso} (LC Field 44C)",
        actual=bl_iso,
        difference=f"Late shipment: B/L shipped-on-board date ({bl_iso}) is later than LC latest date ({lc_iso}).",
        suggested_action="Obtain LC amendment extending latest shipment date or obtain buyer waiver.",
        severity="critical",
        evidence=ev,
    )


def check_bl_clean_on_board(ctx: ComparisonContext) -> CheckOutcome:
    """
    UCP 600 Article 27:
    A clean transport document is one bearing no clause or notation expressly declaring
    a defective condition of the goods or packaging.
    """
    if "bill_of_lading" not in ctx.docs:
        return CheckOutcome(RESULT_NA)

    clean_status = ctx.get("bill_of_lading", "clean_on_board_status")
    if not clean_status:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Inspect transport document for clean on board notation.")

    ev = ctx.ev("bill_of_lading", "clean_on_board_status")
    norm_upper = (clean_status.normalized or clean_status.raw or "").upper()

    if clean_status.is_valid is False or "CLAUSED" in norm_upper:
        return CheckOutcome(
            RESULT_DISCREPANCY,
            expected="Clean on Board without claused notation (UCP 600 Art. 27)",
            actual=clean_status.raw,
            difference=f"Transport document is claused: {clean_status.raw}",
            suggested_action="Banks will refuse claused transport documents. Request carrier to reissue clean B/L.",
            severity="critical",
            evidence=ev,
        )

    if norm_upper == "CLEAN":
        return CheckOutcome(
            RESULT_PASS,
            expected="Clean on board without adverse notation",
            actual="Clean transport document",
            evidence=ev,
        )

    return CheckOutcome(
        RESULT_REVIEW,
        expected="Clean on board without adverse notation",
        actual=clean_status.raw,
        difference="Clean on board status unclear — manual review required.",
        suggested_action="Inspect the Bill of Lading for clean on board notation and any claused remarks.",
        severity="medium",
        evidence=ev,
    )
