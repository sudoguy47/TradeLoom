"""Document presence, origin certification, and inspection rules."""
from ..normalization import similarity
from .context import (
    RESULT_DISCREPANCY,
    RESULT_INSUFFICIENT,
    RESULT_NA,
    RESULT_PASS,
    RESULT_REVIEW,
    CheckOutcome,
    ComparisonContext,
)


def check_coo_parties_and_country(ctx: ComparisonContext) -> CheckOutcome:
    """ISBP 821 paragraph L1 & L2: Certificate of Origin country must correspond with credit and invoice."""
    if "certificate_of_origin" not in ctx.docs:
        return CheckOutcome(RESULT_NA)

    coo_country = ctx.get("certificate_of_origin", "country_of_origin")
    lc_country = ctx.get("lc", "country_of_origin")
    inv_country = ctx.get("commercial_invoice", "country_of_origin")

    if not coo_country:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Country of origin not found on Certificate of Origin.")

    ev = ctx.ev("certificate_of_origin", "country_of_origin")
    coo_norm = (coo_country.normalized or coo_country.raw or "").lower().strip()

    if lc_country:
        ev.extend(ctx.ev("lc", "country_of_origin"))
        lc_norm = (lc_country.normalized or lc_country.raw or "").lower().strip()
        if similarity(coo_norm, lc_norm) < 0.80:
            return CheckOutcome(
                RESULT_DISCREPANCY,
                expected=lc_country.raw,
                actual=coo_country.raw,
                difference=f"Country of origin conflict: COO states {coo_country.raw}, but LC requires {lc_country.raw} (ISBP 821 para L2).",
                suggested_action="Reissue Certificate of Origin to match the country of origin stipulated in the credit.",
                severity="critical",
                evidence=ev,
            )

    if inv_country:
        ev.extend(ctx.ev("commercial_invoice", "country_of_origin"))
        inv_norm = (inv_country.normalized or inv_country.raw or "").lower().strip()
        if similarity(coo_norm, inv_norm) < 0.80:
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
    if "inspection_certificate" not in ctx.docs:
        return CheckOutcome(RESULT_NA)

    conf_field = ctx.get("inspection_certificate", "conformity_statement")
    if not conf_field:
        return CheckOutcome(RESULT_INSUFFICIENT, suggested_action="Conformity statement missing on Inspection Certificate.")

    ev = ctx.ev("inspection_certificate", "conformity_statement")
    status_norm = (conf_field.normalized or "").upper().strip()

    if status_norm == "PASSED" and conf_field.is_valid is not False:
        return CheckOutcome(RESULT_PASS, expected="Conformity Verified / Passed", actual=conf_field.raw, evidence=ev)

    if status_norm == "REJECTED" or conf_field.is_valid is False:
        return CheckOutcome(
            RESULT_DISCREPANCY,
            expected="Conformity Verified / Passed",
            actual=conf_field.raw,
            difference="Inspection certificate indicates failed or non-conforming goods.",
            suggested_action="Obtain clean inspection certificate confirming contractual conformity.",
            severity="critical",
            evidence=ev,
        )

    return CheckOutcome(
        RESULT_REVIEW,
        expected="Conformity Verified / Passed",
        actual=conf_field.raw,
        difference="Inspection conformity statement is ambiguous and requires human verification.",
        suggested_action="Review inspection certificate wording manually.",
        severity="medium",
        evidence=ev,
    )
