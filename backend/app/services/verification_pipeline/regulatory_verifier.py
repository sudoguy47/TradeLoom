"""Layer 3B: Independent Regulatory Verifier checking UCP 600 / ISBP 821 citations via separate retrieval."""
import re
import time
from typing import List, Optional, Tuple

from ...models import Finding, FindingInvestigation
from ..rag import get_rag_service
from .schemas import VerifiedRegulatoryRef, VerifierLayerOutput

PROMPT_VERSION = "regulatory-verifier-v1"
_ART_RE = re.compile(r"(ucp\s*600\s*art(?:icle)?\.?\s*[0-9a-z()]+|isbp\s*821\s*(?:para(?:graph)?\.?)?\s*[a-z0-9\-]+)", re.I)


def run_regulatory_verifier(
    finding: Finding,
    investigation: Optional[FindingInvestigation] = None,
) -> Tuple[List[VerifiedRegulatoryRef], VerifierLayerOutput]:
    """Independently retrieve and validate UCP 600 / ISBP 821 citations."""
    started = time.perf_counter()
    rag = get_rag_service()
    refs_out: List[VerifiedRegulatoryRef] = []
    issues: List[str] = []

    candidates: List[Tuple[str, str]] = []
    if investigation and isinstance(investigation.structured_result, dict):
        rel_ref = investigation.structured_result.get("relevant_reference")
        if isinstance(rel_ref, dict) and rel_ref.get("article"):
            candidates.append((str(rel_ref.get("regulation") or "UCP 600"), str(rel_ref.get("article") or "")))

    if finding.rule_reference:
        for match in _ART_RE.findall(finding.rule_reference):
            low = match.lower()
            reg = "ISBP 821" if "isbp" in low else "UCP 600"
            candidates.append((reg, match))

    # Deduplicate candidate references
    seen = set()
    for reg, art in candidates:
        key = (reg.lower(), art.lower().strip())
        if key in seen:
            continue
        seen.add(key)

        art_norm = re.sub(r"[^a-z0-9]", "", art.lower())
        matched = None
        for chunk in rag.chunks:
            c_reg = re.sub(r"[^a-z0-9]", "", (chunk.regulation or "").lower())
            c_art = re.sub(r"[^a-z0-9]", "", (chunk.article or "").lower())
            req_reg = re.sub(r"[^a-z0-9]", "", reg.lower())
            if req_reg in c_reg and (
                art_norm in c_art or c_art in art_norm or any(tok in c_art for tok in re.findall(r"\d+", art_norm))
            ):
                matched = chunk
                break

        if matched:
            refs_out.append(
                VerifiedRegulatoryRef(
                    regulation=matched.regulation,
                    article=matched.article,
                    title=matched.title,
                    chunk_id=matched.chunk_id,
                    citation_excerpt=matched.full_chunk_text[:300],
                    verification_status="VERIFIED",
                    applicability_note=f"Matched corpus chunk {matched.chunk_id} for {finding.category} finding.",
                )
            )
        else:
            issues.append(f"Cited regulatory reference '{reg} {art}' could not be verified in authoritative corpus.")
            refs_out.append(
                VerifiedRegulatoryRef(
                    regulation=reg,
                    article=art,
                    verification_status="UNVERIFIED",
                    applicability_note="Reference missing from indexed regulatory corpus.",
                )
            )

    # Independent semantic/keyword fallback lookup if no explicit ref parsed
    if not refs_out:
        hits = rag.hybrid_search(f"{finding.category} {finding.title} {finding.rule_reference}", top_k=2)
        for h in hits:
            if float(h.get("score", 0.0)) >= 0.20:
                refs_out.append(
                    VerifiedRegulatoryRef(
                        regulation=str(h.get("regulation") or "UCP 600"),
                        article=str(h.get("article") or ""),
                        title=str(h.get("title") or ""),
                        chunk_id=h.get("chunk_id"),
                        citation_excerpt=str(h.get("content") or "")[:300],
                        verification_status="VERIFIED",
                        applicability_note="Retrieved independently via hybrid regulatory search.",
                    )
                )

    has_unverified = any(r.verification_status != "VERIFIED" for r in refs_out)
    status = "REGULATORY_REFERENCE_UNVERIFIED" if (has_unverified or not refs_out) else "VERIFIED"
    if not refs_out:
        issues.append("No regulatory reference could be verified for this finding.")

    layer = VerifierLayerOutput(
        verifier_role="regulatory_verifier",
        status=status,
        provider="deterministic-rag",
        model_name="ucp600-isbp821-corpus",
        prompt_version=PROMPT_VERSION,
        issues=issues,
        details={"references_checked": len(refs_out), "corpus_size": len(rag.chunks)},
        latency_ms=int((time.perf_counter() - started) * 1000),
    )
    return refs_out, layer
