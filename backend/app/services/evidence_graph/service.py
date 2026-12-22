"""PostgreSQL/SQLAlchemy-backed Evidence Traceability Graph builder & integrity validator."""
import hashlib
import re
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from sqlalchemy.orm import Session

from ...models import (
    ApprovalRecord,
    Audit,
    ComparisonResult,
    CorrectionDraft,
    Document,
    EvidenceGraphEdge,
    ExtractedField,
    Finding,
    FindingComment,
    FindingInvestigation,
    RuleEvaluation,
    VerifierExecution,
)
from .schemas import (
    EvidenceEdge,
    EvidenceNode,
    EvidenceTraceabilityGraph,
    GraphEdgeType,
    UnresolvedEvidenceRef,
)

_REG_RE = re.compile(r"(ucp\s*600\s*art(?:icle)?\.?\s*[0-9a-z()]+|isbp\s*821\s*(?:para(?:graph)?\.?)?\s*[a-z0-9\-]+)", re.I)


def _slug(value: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", (value or "").strip().lower()).strip("-")
    if clean:
        return clean[:80]
    return hashlib.sha1((value or "ref").encode("utf-8")).hexdigest()[:12]  # noqa: S324


class _GraphAccumulator:
    def __init__(self) -> None:
        self.nodes: Dict[str, EvidenceNode] = {}
        self.edges: Dict[str, EvidenceEdge] = {}
        self.unresolved: List[UnresolvedEvidenceRef] = []

    def add_node(self, node: EvidenceNode) -> None:
        if node.id not in self.nodes:
            self.nodes[node.id] = node

    def add_edge(
        self,
        edge_type: GraphEdgeType,
        source: str,
        target: str,
        *,
        label: str = "",
        evidence_status: str = "verified",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        if source not in self.nodes or target not in self.nodes:
            # Never emit dangling edges to non-existent nodes
            return
        eid = f"{edge_type}:{source}->{target}"
        if eid not in self.edges:
            self.edges[eid] = EvidenceEdge(
                id=eid,
                edge_type=edge_type,
                source=source,
                target=target,
                label=label or edge_type,
                evidence_status=evidence_status,
                metadata=metadata or {},
            )


def _resolve_claim(
    acc: _GraphAccumulator,
    *,
    claim: Dict[str, Any],
    source_node_id: str,
    source_entity: str,
    source_id: str,
    finding_id: Optional[str],
    docs_by_id: Dict[str, Document],
    docs_by_name: Dict[str, Document],
    fields_by_doc_field: Dict[Tuple[str, str], ExtractedField],
) -> None:
    doc_id = str(claim.get("document_id") or "")
    fname = str(claim.get("filename") or "")
    field_name = str(claim.get("field") or claim.get("field_name") or "")
    page_raw = claim.get("page") if claim.get("page") is not None else claim.get("page_number")
    page_num = int(page_raw) if page_raw is not None else None
    ver_status = str(claim.get("verification_status") or "").upper()
    claimed_val = str(claim.get("value") or claim.get("extracted_value") or "")

    doc = docs_by_id.get(doc_id) or docs_by_name.get(fname)
    if not doc:
        acc.unresolved.append(
            UnresolvedEvidenceRef(
                source_entity=source_entity,
                source_id=source_id,
                finding_id=finding_id,
                document_id=doc_id,
                filename=fname,
                field_name=field_name,
                page_number=page_num,
                reason="Referenced document does not exist in this audit.",
            )
        )
        return

    if page_num is not None and page_num < 1:
        acc.unresolved.append(
            UnresolvedEvidenceRef(
                source_entity=source_entity,
                source_id=source_id,
                finding_id=finding_id,
                document_id=doc.id,
                filename=doc.original_filename,
                field_name=field_name,
                page_number=page_num,
                reason=f"Invalid page reference ({page_num}).",
            )
        )
        return

    if page_num is not None and doc.page_count and page_num > doc.page_count:
        acc.unresolved.append(
            UnresolvedEvidenceRef(
                source_entity=source_entity,
                source_id=source_id,
                finding_id=finding_id,
                document_id=doc.id,
                filename=doc.original_filename,
                field_name=field_name,
                page_number=page_num,
                reason=f"Page {page_num} exceeds document page_count ({doc.page_count}).",
            )
        )
        return

    target_node_id = f"document:{doc.id}"
    if field_name:
        ef = fields_by_doc_field.get((doc.id, field_name))
        if not ef:
            acc.unresolved.append(
                UnresolvedEvidenceRef(
                    source_entity=source_entity,
                    source_id=source_id,
                    finding_id=finding_id,
                    document_id=doc.id,
                    filename=doc.original_filename,
                    field_name=field_name,
                    page_number=page_num,
                    reason=f"ExtractedField '{field_name}' does not exist on document '{doc.original_filename}'.",
                )
            )
            return
        target_node_id = f"field:{ef.id}"
        acc.add_node(
            EvidenceNode(
                id=target_node_id,
                node_type="ExtractedField",
                label=ef.field,
                subtitle=ef.raw_value or ef.normalized_value or "",
                status=ef.verification_status or "pending",
                metadata={
                    "extracted_field_id": ef.id,
                    "document_id": doc.id,
                    "filename": doc.original_filename,
                    "page": ef.page,
                    "raw_value": ef.raw_value,
                    "normalized_value": ef.normalized_value,
                    "confidence": ef.confidence,
                    "evidence_text": ef.evidence_text,
                },
            )
        )

    is_contradicted = ver_status == "CONTRADICTED"
    acc.add_edge(
        "CONTRADICTED_BY" if is_contradicted else "SUPPORTED_BY",
        source_node_id,
        target_node_id,
        label="Contradicted by" if is_contradicted else "Supported by",
        evidence_status="contradicted" if is_contradicted else "verified",
        metadata={"page": page_num, "claimed_value": claimed_val, "source_entity": source_entity},
    )


def build_audit_traceability_graph(
    db: Session,
    organization_id: str,
    audit_id: str,
    *,
    finding_id: Optional[str] = None,
    node_types: Optional[Iterable[str]] = None,
    limit: int = 25,
    offset: int = 0,
    persist: bool = True,
) -> EvidenceTraceabilityGraph:
    """Construct tenant-scoped Evidence Traceability Graph with strict DB-resolvability enforcement."""
    audit = (
        db.query(Audit)
        .filter(Audit.id == audit_id, Audit.organization_id == organization_id)
        .first()
    )
    if not audit:
        raise ValueError("Audit not found or does not belong to caller organization.")

    acc = _GraphAccumulator()

    # 1. Audit root node
    audit_node_id = f"audit:{audit.id}"
    acc.add_node(
        EvidenceNode(
            id=audit_node_id,
            node_type="Audit",
            label=audit.reference,
            subtitle=f"LC {audit.lc_number}" if audit.lc_number else audit.transaction_type,
            status=audit.status,
            metadata={"audit_id": audit.id, "lc_number": audit.lc_number, "currency": audit.currency},
        )
    )

    # 2. Documents, DocumentVersions, ExtractedFields
    docs = db.query(Document).filter(Document.audit_id == audit.id).all()
    docs_by_id: Dict[str, Document] = {d.id: d for d in docs}
    docs_by_name: Dict[str, Document] = {d.original_filename: d for d in docs}
    docs_by_type: Dict[str, List[Document]] = {}
    for d in docs:
        docs_by_type.setdefault(d.document_type, []).append(d)

        doc_node_id = f"document:{d.id}"
        acc.add_node(
            EvidenceNode(
                id=doc_node_id,
                node_type="Document",
                label=d.original_filename,
                subtitle=f"{d.document_type} ({d.page_count}p)",
                status=d.status,
                metadata={
                    "document_id": d.id,
                    "document_type": d.document_type,
                    "page_count": d.page_count,
                    "sha256": d.sha256,
                    "version": d.version,
                },
            )
        )
        acc.add_edge("CONTAINS_DOCUMENT", audit_node_id, doc_node_id, label="Contains document")

        ver_node_id = f"document_version:{d.id}:v{d.version or 1}"
        acc.add_node(
            EvidenceNode(
                id=ver_node_id,
                node_type="DocumentVersion",
                label=f"{d.original_filename} v{d.version or 1}",
                subtitle=(d.sha256[:12] + "…") if d.sha256 else "initial",
                status=d.status,
                metadata={
                    "document_id": d.id,
                    "version": d.version or 1,
                    "parent_document_id": d.parent_document_id,
                    "sha256": d.sha256,
                },
            )
        )
        acc.add_edge("CONTAINS_DOCUMENT", doc_node_id, ver_node_id, label="Active version")

    doc_ids = list(docs_by_id.keys())
    all_fields: List[ExtractedField] = (
        db.query(ExtractedField).filter(ExtractedField.document_id.in_(doc_ids)).all()
        if doc_ids
        else []
    )
    fields_by_doc_field: Dict[Tuple[str, str], ExtractedField] = {}
    for ef in all_fields:
        fields_by_doc_field[(ef.document_id, ef.field)] = ef
        doc = docs_by_id.get(ef.document_id)
        if not doc:
            continue
        ef_node_id = f"field:{ef.id}"
        # Add ExtractedFields lazily for full-audit slices <= 25 findings or linked fields
        if not finding_id:
            acc.add_node(
                EvidenceNode(
                    id=ef_node_id,
                    node_type="ExtractedField",
                    label=ef.field,
                    subtitle=ef.raw_value or ef.normalized_value or "",
                    status=ef.verification_status or "pending",
                    metadata={
                        "extracted_field_id": ef.id,
                        "document_id": doc.id,
                        "filename": doc.original_filename,
                        "page": ef.page,
                        "raw_value": ef.raw_value,
                        "normalized_value": ef.normalized_value,
                        "confidence": ef.confidence,
                        "evidence_text": ef.evidence_text,
                    },
                )
            )
            ver_node_id = f"document_version:{doc.id}:v{doc.version or 1}"
            acc.add_edge("EXTRACTED_FROM", ef_node_id, ver_node_id, label="Extracted from")

    # 3. Rule Evaluations & Comparisons
    rule_evals = db.query(RuleEvaluation).filter(RuleEvaluation.audit_id == audit.id).all()
    comparisons = db.query(ComparisonResult).filter(ComparisonResult.audit_id == audit.id).all()
    comp_by_category: Dict[str, List[ComparisonResult]] = {}
    for cmp_row in comparisons:
        comp_by_category.setdefault(cmp_row.category, []).append(cmp_row)
        if finding_id:
            continue
        cmp_node_id = f"comparison:{cmp_row.id}"
        acc.add_node(
            EvidenceNode(
                id=cmp_node_id,
                node_type="ComparisonResult",
                label=cmp_row.field or cmp_row.comparison_id,
                subtitle=f"Expected {cmp_row.expected} vs Actual {cmp_row.actual}",
                status=cmp_row.result,
                metadata={
                    "comparison_id": cmp_row.comparison_id,
                    "category": cmp_row.category,
                    "expected": cmp_row.expected,
                    "actual": cmp_row.actual,
                    "rule_reference": cmp_row.rule_reference,
                },
            )
        )
        for src_doc_type in cmp_row.source_documents or []:
            for matched_doc in docs_by_type.get(src_doc_type, []):
                acc.add_edge("COMPARED_WITH", cmp_node_id, f"document:{matched_doc.id}", label="Compared with")

    # 4. Paginated / Filtered Findings
    f_query = db.query(Finding).filter(Finding.audit_id == audit.id)
    if finding_id:
        f_query = f_query.filter(Finding.id == finding_id)
    total_findings = f_query.count()
    findings = f_query.order_by(Finding.created_at.asc()).offset(max(0, offset)).limit(max(1, min(limit, 200))).all()

    for f in findings:
        f_node_id = f"finding:{f.id}"
        acc.add_node(
            EvidenceNode(
                id=f_node_id,
                node_type="Finding",
                label=f.title,
                subtitle=f"{f.severity.upper()} · {f.category}",
                status=f.status,
                metadata={
                    "finding_id": f.id,
                    "category": f.category,
                    "severity": f.severity,
                    "expected_value": f.expected_value,
                    "actual_value": f.actual_value,
                    "rule_reference": f.rule_reference,
                },
            )
        )

        # Link ComparisonResult nodes matching finding category
        for cmp_row in comp_by_category.get(f.category, []):
            cmp_node_id = f"comparison:{cmp_row.id}"
            acc.add_node(
                EvidenceNode(
                    id=cmp_node_id,
                    node_type="ComparisonResult",
                    label=cmp_row.field or cmp_row.comparison_id,
                    subtitle=f"Expected {cmp_row.expected} vs Actual {cmp_row.actual}",
                    status=cmp_row.result,
                    metadata={
                        "comparison_id": cmp_row.comparison_id,
                        "category": cmp_row.category,
                        "expected": cmp_row.expected,
                        "actual": cmp_row.actual,
                        "rule_reference": cmp_row.rule_reference,
                    },
                )
            )
            acc.add_edge("COMPARED_WITH", f_node_id, cmp_node_id, label="Based on comparison")
            for src_doc_type in cmp_row.source_documents or []:
                for matched_doc in docs_by_type.get(src_doc_type, []):
                    acc.add_edge("COMPARED_WITH", cmp_node_id, f"document:{matched_doc.id}", label="Compared with")

        # Link ComplianceRule & RegulatoryReference nodes
        rule_label = f.rule_reference or f"Rule ({f.category})"
        rule_node_id = f"rule:{_slug(rule_label)}"
        matching_eval = next((reval for reval in rule_evals if reval.rule_id and reval.rule_id in rule_label), None)
        acc.add_node(
            EvidenceNode(
                id=rule_node_id,
                node_type="ComplianceRule",
                label=rule_label,
                subtitle=matching_eval.result if matching_eval else "deterministic-ucp-rule",
                status=matching_eval.result if matching_eval else f.severity,
                metadata={"rule_id": matching_eval.rule_id if matching_eval else rule_label, "category": f.category},
            )
        )
        acc.add_edge("TRIGGERED_BY_RULE", f_node_id, rule_node_id, label="Triggered by rule")

        for reg_match in _REG_RE.findall(rule_label):
            reg_node_id = f"regulation:{_slug(reg_match)}"
            acc.add_node(
                EvidenceNode(
                    id=reg_node_id,
                    node_type="RegulatoryReference",
                    label=reg_match,
                    subtitle="Cited standard",
                    status="referenced",
                    metadata={"citation": reg_match},
                )
            )
            acc.add_edge("REFERENCES_REGULATION", rule_node_id, reg_node_id, label="References regulation")

        # Resolvable evidence claims directly on Finding
        for ev in f.evidence or []:
            if isinstance(ev, dict):
                _resolve_claim(
                    acc,
                    claim=ev,
                    source_node_id=f_node_id,
                    source_entity="finding",
                    source_id=f.id,
                    finding_id=f.id,
                    docs_by_id=docs_by_id,
                    docs_by_name=docs_by_name,
                    fields_by_doc_field=fields_by_doc_field,
                )

        # Ensure linked ExtractedFields also link back to their DocumentVersion cleanly
        for ef in all_fields:
            ef_node_id = f"field:{ef.id}"
            if ef_node_id in acc.nodes:
                ver_id = f"document_version:{ef.document_id}:v{docs_by_id[ef.document_id].version or 1}"
                acc.add_edge("EXTRACTED_FROM", ef_node_id, ver_id, label="Extracted from")

        # 5. AI Investigations & Regulatory references
        invs = (
            db.query(FindingInvestigation)
            .filter(FindingInvestigation.finding_id == f.id)
            .order_by(FindingInvestigation.created_at.desc())
            .all()
        )
        latest_inv = invs[0] if invs else None
        for inv in invs:
            inv_node_id = f"investigation:{inv.id}"
            acc.add_node(
                EvidenceNode(
                    id=inv_node_id,
                    node_type="AIInvestigation",
                    label=f"AI Investigation ({inv.provider or 'gateway'})",
                    subtitle=inv.model_name or inv.status,
                    status=inv.status,
                    metadata={
                        "investigation_id": inv.id,
                        "confidence_score": inv.confidence_score,
                        "is_conclusive": inv.is_conclusive,
                        "explanation": (inv.explanation or "")[:400],
                    },
                )
            )
            acc.add_edge("INVESTIGATED_BY", f_node_id, inv_node_id, label="Investigated by")

            if isinstance(inv.structured_result, dict):
                rel_ref = inv.structured_result.get("relevant_reference")
                if isinstance(rel_ref, dict) and rel_ref.get("article"):
                    reg_label = f"{rel_ref.get('regulation', 'UCP 600')} {rel_ref.get('article')}"
                    reg_node_id = f"regulation:{_slug(reg_label)}"
                    acc.add_node(
                        EvidenceNode(
                            id=reg_node_id,
                            node_type="RegulatoryReference",
                            label=reg_label,
                            subtitle=str(rel_ref.get("title") or rel_ref.get("chunk_id") or "Cited regulation"),
                            status="cited",
                            metadata=rel_ref,
                        )
                    )
                    acc.add_edge("REFERENCES_REGULATION", inv_node_id, reg_node_id, label="References regulation")

                for ev_claim in inv.structured_result.get("evidence") or []:
                    if isinstance(ev_claim, dict):
                        _resolve_claim(
                            acc,
                            claim=ev_claim,
                            source_node_id=inv_node_id,
                            source_entity="investigation",
                            source_id=inv.id,
                            finding_id=f.id,
                            docs_by_id=docs_by_id,
                            docs_by_name=docs_by_name,
                            fields_by_doc_field=fields_by_doc_field,
                        )

        # 6. Verifier Executions (Track P1-C)
        verifiers = (
            db.query(VerifierExecution)
            .filter(VerifierExecution.finding_id == f.id)
            .order_by(VerifierExecution.created_at.desc())
            .all()
        )
        for ver in verifiers:
            ver_node_id = f"verifier:{ver.id}"
            acc.add_node(
                EvidenceNode(
                    id=ver_node_id,
                    node_type="VerifierResult",
                    label=ver.verifier_role,
                    subtitle=f"{ver.provider} · {ver.status}",
                    status=ver.status,
                    metadata={
                        "verifier_execution_id": ver.id,
                        "verifier_role": ver.verifier_role,
                        "latency_ms": ver.latency_ms,
                        "details": ver.result_payload or {},
                    },
                )
            )
            parent_id = f"investigation:{ver.investigation_id}" if (ver.investigation_id and f"investigation:{ver.investigation_id}" in acc.nodes) else (f"investigation:{latest_inv.id}" if latest_inv else f_node_id)
            acc.add_edge("VERIFIED_BY", parent_id, ver_node_id, label="Verified by")

            for ref in ver.evidence_references or []:
                if isinstance(ref, dict):
                    _resolve_claim(
                        acc,
                        claim=ref,
                        source_node_id=ver_node_id,
                        source_entity="verifier",
                        source_id=ver.id,
                        finding_id=f.id,
                        docs_by_id=docs_by_id,
                        docs_by_name=docs_by_name,
                        fields_by_doc_field=fields_by_doc_field,
                    )

        # 7. Reviewer Decisions (ApprovalRecord & FindingComment)
        approvals = db.query(ApprovalRecord).filter(ApprovalRecord.finding_id == f.id).all()
        for app_rec in approvals:
            rev_id = f"reviewer:approval:{app_rec.id}"
            acc.add_node(
                EvidenceNode(
                    id=rev_id,
                    node_type="ReviewerDecision",
                    label=f"Approval: {app_rec.approval_type}",
                    subtitle=app_rec.decision_notes or app_rec.reason or app_rec.status,
                    status=app_rec.status,
                    metadata={"approval_id": app_rec.id, "decided_by": app_rec.decided_by},
                )
            )
            acc.add_edge("REVIEWED_BY", f_node_id, rev_id, label="Reviewed by")

        comments = db.query(FindingComment).filter(FindingComment.finding_id == f.id).all()
        for c in comments:
            rev_id = f"reviewer:comment:{c.id}"
            acc.add_node(
                EvidenceNode(
                    id=rev_id,
                    node_type="ReviewerDecision",
                    label=f"{c.author_name or 'Reviewer'} ({c.comment_type})",
                    subtitle=c.body[:120],
                    status=c.comment_type,
                    metadata={"comment_id": c.id, "user_id": c.user_id, "body": c.body},
                )
            )
            acc.add_edge("REVIEWED_BY", f_node_id, rev_id, label="Reviewed by")

        # 8. Correction Drafts
        corrections = db.query(CorrectionDraft).filter(CorrectionDraft.finding_id == f.id).all()
        for corr in corrections:
            corr_id = f"correction:{corr.id}"
            acc.add_node(
                EvidenceNode(
                    id=corr_id,
                    node_type="CorrectionDraft",
                    label=f"Correction ({corr.correction_type})",
                    subtitle=f"{corr.target_field or corr.document_type}: {corr.proposed_value[:80]}",
                    status=corr.status,
                    metadata={
                        "correction_id": corr.id,
                        "original_value": corr.original_value,
                        "proposed_value": corr.proposed_value,
                        "approved_by": corr.approved_by,
                    },
                )
            )
            acc.add_edge("CORRECTED_BY", f_node_id, corr_id, label="Corrected by")

    # Audit-level ApprovalRecords not tied to a single finding
    if not finding_id:
        for app_rec in db.query(ApprovalRecord).filter(ApprovalRecord.audit_id == audit.id, ApprovalRecord.finding_id.is_(None)).all():
            rev_id = f"reviewer:approval:{app_rec.id}"
            acc.add_node(
                EvidenceNode(
                    id=rev_id,
                    node_type="ReviewerDecision",
                    label=f"Audit Approval: {app_rec.approval_type}",
                    subtitle=app_rec.decision_notes or app_rec.reason or app_rec.status,
                    status=app_rec.status,
                    metadata={"approval_id": app_rec.id, "decided_by": app_rec.decided_by},
                )
            )
            acc.add_edge("REVIEWED_BY", audit_node_id, rev_id, label="Audit reviewed by")

    # Persist materialized relational edges on full audit query (first page without finding filter)
    if persist and not finding_id and offset == 0:
        db.query(EvidenceGraphEdge).filter(
            EvidenceGraphEdge.organization_id == organization_id,
            EvidenceGraphEdge.audit_id == audit.id,
        ).delete(synchronize_session=False)
        for edge in acc.edges.values():
            src_node = acc.nodes.get(edge.source)
            tgt_node = acc.nodes.get(edge.target)
            if not src_node or not tgt_node:
                continue
            db.add(
                EvidenceGraphEdge(
                    organization_id=organization_id,
                    audit_id=audit.id,
                    edge_type=edge.edge_type,
                    source_node_id=edge.source,
                    source_type=src_node.node_type,
                    target_node_id=edge.target,
                    target_type=tgt_node.node_type,
                    evidence_status=edge.evidence_status,
                    metadata_json=edge.metadata,
                )
            )
        db.commit()

    # Optional node_type projection filter
    final_nodes = list(acc.nodes.values())
    final_edges = list(acc.edges.values())
    if node_types:
        allowed: Set[str] = {nt.strip() for nt in node_types if nt.strip()}
        if allowed:
            kept_ids = {n.id for n in final_nodes if n.node_type in allowed}
            final_nodes = [n for n in final_nodes if n.id in kept_ids]
            final_edges = [e for e in final_edges if e.source in kept_ids and e.target in kept_ids]

    node_counts = dict(Counter(n.node_type for n in final_nodes))
    edge_counts = dict(Counter(e.edge_type for e in final_edges))
    integrity_verified = len(acc.unresolved) == 0

    return EvidenceTraceabilityGraph(
        audit_id=audit.id,
        organization_id=organization_id,
        finding_filter=finding_id,
        integrity_verified=integrity_verified,
        integrity_status="verified" if integrity_verified else "gaps_detected",
        total_findings=total_findings,
        returned_findings=len(findings),
        limit=limit,
        offset=offset,
        nodes=final_nodes,
        edges=final_edges,
        unresolved_references=acc.unresolved,
        node_counts=node_counts,
        edge_counts=edge_counts,
    )
