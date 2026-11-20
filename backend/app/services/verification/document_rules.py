"""Document presence, origin certification, and inspection rules."""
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


def check_coo_parties_and_country(ctx: ComparisonContext) -> CheckOutcome:
    """ISBP 821 paragraph L1 & L2: Certificate of Origin country must correspond with credit and invoice."""
    coo_doc = ctx.docs.get("certificate_of_origin")
    if not coo_doc:
        return CheckOutcome(RESULT_NA)

    coo_country = ctx.get("certificate_of_origin", "country_of_origin")
    lc_country = ctx.get("lc", "country_of_origin")
    inv_country = ctx.get("commercial_invoice", "country_of_origin")

    if not coo_country:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Country of origin not found on Certificate of Origin.")

    ev = [EvidenceRef(coo_country.document_id, coo_country.filename, coo_country.page, coo_country.evidence_text, "country_of_origin")]

    # Check against LC stipulation first (ISBP 821 para L2)
    if lc_country:
        ev.append(EvidenceRef(lc_country.document_id, lc_country.filename, lc_country.page, lc_country.evidence_text, "country_of_origin"))
        if similarity(coo_country.normalized, lc_country.normalized) < 0.80:
            return CheckOutcome(
                RESULT_DISCREPANCY,
                expected=lc_country.raw,
                actual=coo_country.raw,
                difference=f"Country of origin conflict: COO states {coo_country.raw}, but LC requires {lc_country.raw} (ISBP 821 para L2).",
                suggested_action="Reissue Certificate of Origin to match the country of origin stipulated in the credit.",
                severity="critical",
                evidence=ev,
            )

    # Check against Commercial Invoice (ISBP 821 para L1)
    if inv_country:
        ev.append(EvidenceRef(inv_country.document_id, inv_country.filename, inv_country.page, inv_country.evidence_text, "country_of_origin"))
        if similarity(coo_country.normalized, inv_country.normalized) < 0.80:
            return CheckOutcome(
                RESULT_DISCREPANCY,
                expected=inv_country.raw,
                actual=coo_country.raw,
                difference=f"Country of origin conflict: COO states {coo_country.raw}, Invoice states {inv_country.raw} (ISBP 821 para L1).",
                suggested_action="Ensure Country of Origin is consistent across all documents.",
                severity="high",
                evidence=ev,
            )

    expected_val = lc_country.raw if lc_country else (inv_country.raw if inv_country else coo_country.raw)
    return CheckOutcome(RESULT_PASS, expected=expected_val, actual=coo_country.raw, evidence=ev)


def check_inspection_conformity(ctx: ComparisonContext) -> CheckOutcome:
    """ISBP 821 / UCP 600: Inspection certificate must certify goods conformity."""
    insp_doc = ctx.docs.get("inspection_certificate")
    if not insp_doc:
        return CheckOutcome(RESULT_NA)

    conf_field = ctx.get("inspection_certificate", "conformity_statement")
    if not conf_field:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Conformity statement missing on Inspection Certificate.")

    ev = [EvidenceRef(conf_field.document_id, conf_field.filename, conf_field.page, conf_field.evidence_text, "conformity_statement")]
    if conf_field.normalized == "PASSED":
        return CheckOutcome(RESULT_PASS, expected="Conformity Verified / Passed", actual=conf_field.raw, evidence=ev)

    return CheckOutcome(
        RESULT_DISCREPANCY,
        expected="Conformity Verified / Passed",
        actual=conf_field.raw,
        difference="Inspection certificate does not certify goods conformity without reservation.",
        suggested_action="Obtain clean inspection certificate confirming contractual conformity.",
        severity="critical",
        evidence=ev,
    )
