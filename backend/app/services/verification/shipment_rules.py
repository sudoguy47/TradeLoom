# ==============================================================================
# PROPRIETARY & CONFIDENTIAL — TRADELOOM INTELLECTUAL PROPERTY
# Copyright (c) 2026 Sreyas Chowhan. All Rights Reserved.
# Strictly licensed for evaluation/judging purposes only under TradeLoom License.
# Commercial extraction, reverse engineering, or redistribution is prohibited.
# ==============================================================================
"""Shipment rules: ports consistency, B/L shipped-on-board date, clean transport document."""
from ..normalization import similarity
from .context import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_NA,
    RESULT_PASS,
    CheckOutcome,
    ComparisonContext,
    EvidenceRef,
)


def check_ports_consistency(ctx: ComparisonContext) -> CheckOutcome:
    lc_pol = ctx.get("lc", "port_of_loading")
    lc_pod = ctx.get("lc", "port_of_discharge")
    bl_pol = ctx.get("bill_of_lading", "port_of_loading")
    bl_pod = ctx.get("bill_of_lading", "port_of_discharge")

    if not lc_pol or not bl_pol:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Port of loading not extracted on both LC and B/L.")

    ev = [
        EvidenceRef(lc_pol.document_id, lc_pol.filename, lc_pol.page, lc_pol.evidence_text, "port_of_loading"),
        EvidenceRef(bl_pol.document_id, bl_pol.filename, bl_pol.page, bl_pol.evidence_text, "port_of_loading"),
    ]

    pol_sim = similarity(lc_pol.normalized, bl_pol.normalized)
    if pol_sim < 0.70:
        return CheckOutcome(
            RESULT_DISCREPANCY,
            expected=lc_pol.raw,
            actual=bl_pol.raw,
            difference=f"Port of loading mismatch: LC requires {lc_pol.raw}, B/L shows {bl_pol.raw}.",
            suggested_action="Ensure B/L indicates the port of loading stipulated in the LC.",
            severity="high",
            evidence=ev,
        )

    if lc_pod and bl_pod:
        ev.extend([
            EvidenceRef(lc_pod.document_id, lc_pod.filename, lc_pod.page, lc_pod.evidence_text, "port_of_discharge"),
            EvidenceRef(bl_pod.document_id, bl_pod.filename, bl_pod.page, bl_pod.evidence_text, "port_of_discharge"),
        ])
        pod_sim = similarity(lc_pod.normalized, bl_pod.normalized)
        if pod_sim < 0.70:
            return CheckOutcome(
                RESULT_DISCREPANCY,
                expected=lc_pod.raw,
                actual=bl_pod.raw,
                difference=f"Port of discharge mismatch: LC requires {lc_pod.raw}, B/L shows {bl_pod.raw}.",
                suggested_action="Ensure B/L indicates port of discharge stipulated in LC.",
                severity="high",
                evidence=ev,
            )

    return CheckOutcome(RESULT_PASS, expected=f"{lc_pol.raw} / {getattr(lc_pod, 'raw', '')}", actual=f"{bl_pol.raw} / {getattr(bl_pod, 'raw', '')}", evidence=ev)


def check_bl_shipped_on_board_vs_lc_latest_shipment(ctx: ComparisonContext) -> CheckOutcome:
    """
    UCP 600 Article 20(a)(ii):
    The date of issuance of the bill of lading will be deemed to be the date of shipment
    unless it bears an on-board notation, in which case the on-board date is the shipment date.
    Shipment date must NOT be later than the latest shipment date stated in the credit.
    """
    lc_ship = ctx.get("lc", "latest_shipment_date")
    bl_sob = ctx.get("bill_of_lading", "shipped_on_board_date")

    if not lc_ship:
        return CheckOutcome(RESULT_NA, difference="No latest shipment date specified in LC.")
    if not bl_sob:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Shipped on board date not found on Bill of Lading.")

    ev = [
        EvidenceRef(lc_ship.document_id, lc_ship.filename, lc_ship.page, lc_ship.evidence_text, "latest_shipment_date"),
        EvidenceRef(bl_sob.document_id, bl_sob.filename, bl_sob.page, bl_sob.evidence_text, "shipped_on_board_date"),
    ]

    if bl_sob.normalized <= lc_ship.normalized:
        return CheckOutcome(
            RESULT_PASS,
            expected=f"<= {lc_ship.normalized}",
            actual=bl_sob.normalized,
            evidence=ev,
        )

    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected=f"<= {lc_ship.normalized} (LC Field 44C)",
        actual=bl_sob.normalized,
        difference=f"Late shipment: B/L shipped-on-board date ({bl_sob.normalized}) is later than LC latest date ({lc_ship.normalized}).",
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
    bl = ctx.docs.get("bill_of_lading")
    if not bl:
        return CheckOutcome(RESULT_NA)

    clean_status = ctx.get("bill_of_lading", "clean_on_board_status")
    if not clean_status:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Inspect transport document for clean on board notation.")

    ev = [EvidenceRef(clean_status.document_id, clean_status.filename, clean_status.page, clean_status.evidence_text, "clean_on_board_status")]

    if clean_status.normalized == "CLEAN":
        return CheckOutcome(
            RESULT_PASS,
            expected="Clean on board without adverse notation",
            actual="Clean transport document",
            evidence=ev,
        )

    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected="Clean on Board without claused notation (UCP 600 Art. 27)",
        actual=clean_status.raw,
        difference=f"Transport document is claused: {clean_status.raw}",
        suggested_action="Banks will refuse claused transport documents. Request carrier to reissue clean B/L.",
        severity="critical",
        evidence=ev,
    )
