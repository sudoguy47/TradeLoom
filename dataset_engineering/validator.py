"""Independent validator for TradeLoom SFT datasets (JSONL, Pydantic schemas, evidence, RAG, duplicates, leakage)."""
from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = REPO_ROOT / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.mcp.resources.schemas import SCHEMA_REGISTRY  # noqa: E402
from app.services.discrepancy_ai.schemas import DiscrepancyInvestigationResult  # noqa: E402
from app.services.document_ai.evidence import _ocr_fold, ground_value_in_pages, validate_field_evidence  # noqa: E402
from app.services.document_ai.pdf_reader import PageData  # noqa: E402
from app.services.extraction import DOCUMENT_TYPES, _normalize_for_field  # noqa: E402
from app.services.rag.retrieval import get_rag_service  # noqa: E402

from .build_schema import ClassificationOutput, EvidenceGroundingOutput, SampleMetadata  # noqa: E402


_SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b"),
    re.compile(r"Bearer\s+[A-Za-z0-9\-\._~\+\/]+=*"),
]


def _parse_pages_from_user_prompt(user_text: str) -> Tuple[List[PageData], bool]:
    """Reconstruct PageData objects strictly from the user message text."""
    has_blocks = "Spatial blocks provided: yes" in user_text
    m = re.search(r"<<<\n(.*)\n>>>", user_text, flags=re.DOTALL)
    body = m.group(1) if m else user_text

    page_splits = re.split(
        r"(?m)^--- page (\d+)(?: \(width=([\d\.]+), height=([\d\.]+), scanned=(true|false)\))? ---\n",
        body,
    )
    pages: List[PageData] = []
    # split produces: [prefix, pno, w, h, scanned, content, pno2, ...]
    i = 1
    while i + 4 < len(page_splits):
        pno = int(page_splits[i])
        w = float(page_splits[i + 1]) if page_splits[i + 1] else 595.0
        h = float(page_splits[i + 2]) if page_splits[i + 2] else 842.0
        scanned = page_splits[i + 3] == "true"
        content = page_splits[i + 4]
        i += 5

        blocks: List[Dict[str, Any]] = []
        if "[SPATIAL_BLOCKS]" in content:
            text_part, blocks_part = content.split("[SPATIAL_BLOCKS]", 1)
            for ln in blocks_part.strip().splitlines():
                ln_s = ln.strip()
                if not ln_s:
                    continue
                if ln_s.startswith("{"):
                    try:
                        obj = json.loads(ln_s)
                        if isinstance(obj, dict) and "bbox" in obj and "text" in obj:
                            blocks.append({"bbox": obj["bbox"], "text": obj["text"]})
                    except Exception:
                        pass
                elif " | " in ln_s:
                    bbox_str, btxt = ln_s.split(" | ", 1)
                    try:
                        bbox = json.loads(bbox_str)
                        blocks.append({"bbox": bbox, "text": btxt})
                    except Exception:
                        pass
            page_text = text_part.strip()
        else:
            page_text = content.strip()

        pages.append(
            PageData(
                page_number=pno,
                text=page_text,
                blocks=blocks,
                is_scanned=scanned,
                width=w,
                height=h,
            )
        )
    return pages, has_blocks


def validate_sample(record: Dict[str, Any]) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Validate one SFT sample thoroughly. Returns (ok, errors, metrics)."""
    errors: List[str] = []
    metrics: Dict[str, Any] = {}

    # 1. Secret / PII scan
    raw_serialized = json.dumps(record, ensure_ascii=False)
    for pat in _SECRET_PATTERNS:
        if pat.search(raw_serialized):
            errors.append(f"Potential secret detected matching pattern {pat.pattern}")

    # 2. Metadata
    try:
        meta = SampleMetadata.model_validate(record.get("metadata", {}))
    except Exception as e:
        return False, [f"Invalid SampleMetadata: {e}"], metrics

    if record.get("id") != meta.sample_id:
        errors.append("Top-level 'id' does not match metadata.sample_id")

    # 3. Messages structure
    msgs = record.get("messages")
    if not isinstance(msgs, list) or len(msgs) != 3:
        return False, ["messages must be a 3-element list [system, user, assistant]"], metrics
    if [m.get("role") for m in msgs] != ["system", "user", "assistant"]:
        return False, ["messages roles must be ['system', 'user', 'assistant']"], metrics

    user_text = msgs[1].get("content", "")
    asst_text = msgs[2].get("content", "")
    try:
        asst_json = json.loads(asst_text)
    except Exception as e:
        return False, [f"Assistant content is not valid JSON: {e}"], metrics

    effective_task = meta.underlying_task if meta.task_type == "uncertainty" else meta.task_type
    if effective_task is None:
        return False, ["uncertainty sample missing underlying_task"], metrics

    # 4. Task-specific validation
    if effective_task == "extraction":
        doc_type = meta.document_type
        entry = SCHEMA_REGISTRY.get(doc_type)
        if not entry:
            errors.append(f"Unsupported extraction document_type: {doc_type}")
            return False, errors, metrics
        try:
            validated_obj = entry["model"].model_validate(asst_json)
        except Exception as e:
            errors.append(f"Pydantic extraction schema error for {doc_type}: {e}")
            return False, errors, metrics

        pages, _ = _parse_pages_from_user_prompt(user_text)
        if not pages:
            errors.append("Failed to parse source pages from extraction user prompt")
        else:
            dumped = validated_obj.model_dump()
            non_empty = 0
            grounded_ok = 0
            for fname, val in dumped.items():
                if val is None or val == "" or val == []:
                    continue
                if isinstance(val, (list, dict)):
                    continue
                if isinstance(val, bool):
                    non_empty += 1
                    full_folded = _ocr_fold("\n".join(p.text for p in pages))
                    if fname == "is_clean_on_board" and ("clean on board" in full_folded or "claused" in full_folded):
                        grounded_ok += 1
                    elif fname == "is_certified" and ("chamber" in full_folded or "origin" in full_folded):
                        grounded_ok += 1
                    elif fname == "is_approved" and any(w in full_folded for w in ("passed", "satisfactory", "conform", "rejected", "failed")):
                        grounded_ok += 1
                    else:
                        errors.append(f"Boolean extraction field '{fname}'={val} lacks textual cue in pages")
                    continue
                non_empty += 1
                s_val = str(val).strip()
                norm_val = _normalize_for_field(fname, s_val)
                res = ground_value_in_pages(fname, s_val, pages, normalized_value=norm_val)
                if res is not None:
                    grounded_ok += 1
                else:
                    errors.append(f"Extraction field '{fname}'='{s_val}' not grounded in input pages")
            metrics["non_empty_fields"] = non_empty
            metrics["grounded_fields"] = grounded_ok

    elif effective_task == "evidence":
        try:
            ev_out = EvidenceGroundingOutput.model_validate(asst_json)
        except Exception as e:
            errors.append(f"Invalid EvidenceGroundingOutput: {e}")
            return False, errors, metrics

        pages, has_blocks = _parse_pages_from_user_prompt(user_text)
        if not pages:
            errors.append("Failed to parse source pages from evidence user prompt")
            return False, errors, metrics

        verified_cnt = 0
        review_cnt = 0
        unverified_cnt = 0
        for item in ev_out.fields:
            if not has_blocks and item.bounding_box is not None:
                errors.append(f"Field '{item.field_name}' fabricated bounding_box when spatial blocks were not provided")
            if item.validation_status == "unverified":
                unverified_cnt += 1
                if item.original_value is not None or item.page_number is not None or item.bounding_box is not None:
                    errors.append(f"Unverified field '{item.field_name}' must have null original_value/page_number/bounding_box")
                continue

            if not item.original_value or not item.evidence_text or item.page_number is None:
                errors.append(f"Verified/needs_review field '{item.field_name}' missing value, evidence_text, or page_number")
                continue

            res = validate_field_evidence(
                field_name=item.field_name,
                raw_value=item.original_value,
                normalized_value=item.normalized_value,
                page_number=item.page_number,
                evidence_text=item.evidence_text,
                pages=pages,
                bbox=item.bounding_box,
            )
            if res.status == "unverified":
                errors.append(f"Evidence check failed for '{item.field_name}': {res.reason}")
            elif res.bbox_valid is False:
                errors.append(f"Bounding box validation failed for '{item.field_name}': {res.reason}")
            if item.validation_status == "verified":
                verified_cnt += 1
            else:
                review_cnt += 1
        metrics["verified_fields"] = verified_cnt
        metrics["needs_review_fields"] = review_cnt
        metrics["unverified_fields"] = unverified_cnt

    elif effective_task == "investigation":
        try:
            inv_res = DiscrepancyInvestigationResult.model_validate(asst_json)
        except Exception as e:
            errors.append(f"Invalid DiscrepancyInvestigationResult: {e}")
            return False, errors, metrics

        try:
            inp_json = json.loads(user_text)
        except Exception as e:
            errors.append(f"Invalid JSON in investigation user prompt: {e}")
            return False, errors, metrics

        finding = inp_json.get("finding", {})
        if inv_res.discrepancy_id != finding.get("finding_id"):
            errors.append("discrepancy_id does not match finding.finding_id")
        if inv_res.severity != finding.get("severity"):
            errors.append("Investigation altered deterministic severity")
        if inv_res.discrepancy_type != finding.get("category"):
            errors.append("Investigation altered deterministic finding category")

        ev_lookup = {
            (e["document_id"], e["field"]): e
            for e in inp_json.get("cross_document_evidence", [])
        }
        for ev in inv_res.evidence:
            key = (ev.document_id, ev.field)
            if key not in ev_lookup:
                errors.append(f"Cited EvidenceItem {key} not present in input cross_document_evidence")
            else:
                src_ev = ev_lookup[key]
                if ev.filename != src_ev["filename"] or ev.page != src_ev["page"]:
                    errors.append(f"EvidenceItem filename/page mismatch for {key}")
                if ev.evidence_text != src_ev["evidence_text"]:
                    errors.append(f"EvidenceItem evidence_text altered/paraphrased for {key}")

        if inv_res.relevant_reference is not None:
            ref = inv_res.relevant_reference
            supplied_chunks = {c["chunk_id"]: c for c in inp_json.get("retrieved_regulatory_rules", [])}
            rag = get_rag_service()
            corpus_chunks = {c.chunk_id: c for c in rag.chunks}
            if ref.chunk_id not in supplied_chunks:
                errors.append(f"RegulatoryReference chunk_id '{ref.chunk_id}' was not in retrieved_regulatory_rules")
            elif ref.chunk_id not in corpus_chunks:
                errors.append(f"RegulatoryReference chunk_id '{ref.chunk_id}' not in official RAG corpus")
            else:
                c = corpus_chunks[ref.chunk_id]
                if ref.regulation != c.regulation or ref.article != c.article or ref.citation_text != c.content:
                    errors.append(f"RegulatoryReference citation_text/article mismatch for '{ref.chunk_id}'")

        if not inv_res.is_conclusive:
            if not inv_res.uncertainty_notes:
                errors.append("Inconclusive investigation must include uncertainty_notes")
            if inv_res.confidence_score is not None and inv_res.confidence_score > 0.50:
                errors.append("Inconclusive investigation confidence_score must be <= 0.50 or null")
        metrics["evidence_count"] = len(inv_res.evidence)
        metrics["is_conclusive"] = inv_res.is_conclusive

    elif effective_task == "classification":
        try:
            cls_out = ClassificationOutput.model_validate(asst_json)
        except Exception as e:
            errors.append(f"Invalid ClassificationOutput: {e}")
            return False, errors, metrics

        if cls_out.document_type not in DOCUMENT_TYPES:
            errors.append(f"Unsupported classification document_type: {cls_out.document_type}")
        expected_status = "confirmed" if cls_out.confidence >= 0.75 else "needs_review"
        if cls_out.classification_status != expected_status:
            errors.append(
                f"classification_status '{cls_out.classification_status}' inconsistent with confidence {cls_out.confidence}"
            )
        metrics["predicted_doc_type"] = cls_out.document_type
        metrics["confidence"] = cls_out.confidence

    return len(errors) == 0, errors, metrics


def validate_dataset_files(file_paths: List[Path]) -> Dict[str, Any]:
    """Validate multiple JSONL files including cross-split duplicate and leakage checks."""
    seen_ids: Dict[str, str] = {}
    seen_user_hashes: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    templates_by_split: Dict[str, set[str]] = defaultdict(set)
    scenarios_by_split: Dict[str, set[str]] = defaultdict(set)

    file_reports: Dict[str, Any] = {}
    total_samples = 0
    total_passed = 0
    total_failed = 0

    for fp in file_paths:
        if not fp.exists():
            continue
        lines = [ln for ln in fp.read_text(encoding="utf-8").splitlines() if ln.strip()]
        passed = 0
        failed = 0
        failure_details: List[Dict[str, Any]] = []
        task_counts: Dict[str, int] = defaultdict(int)
        doc_type_counts: Dict[str, int] = defaultdict(int)

        for idx, line in enumerate(lines, start=1):
            total_samples += 1
            try:
                rec = json.loads(line)
            except Exception as e:
                failed += 1
                total_failed += 1
                failure_details.append({"line": idx, "error": f"Invalid JSON line: {e}"})
                continue

            ok, errs, _ = validate_sample(rec)
            meta = rec.get("metadata", {})
            sid = rec.get("id", f"line-{idx}")
            split = meta.get("split", "unknown")
            if sid in seen_ids:
                ok = False
                errs.append(f"Duplicate sample_id '{sid}' also in {seen_ids[sid]}")
            else:
                seen_ids[sid] = fp.name

            if meta.get("template_id"):
                templates_by_split[split].add(meta["template_id"])
            if meta.get("scenario_id"):
                scenarios_by_split[split].add(meta["scenario_id"])

            u_hash = hashlib.sha256(rec.get("messages", [{}, {}])[1].get("content", "").encode("utf-8")).hexdigest()
            seen_user_hashes[u_hash].append((fp.name, sid))

            task_counts[meta.get("task_type", "unknown")] += 1
            doc_type_counts[meta.get("document_type", "unknown")] += 1

            if ok:
                passed += 1
                total_passed += 1
            else:
                failed += 1
                total_failed += 1
                failure_details.append({"sample_id": sid, "line": idx, "errors": errs})

        file_reports[fp.name] = {
            "path": str(fp),
            "count": len(lines),
            "passed": passed,
            "failed": failed,
            "task_counts": dict(task_counts),
            "document_type_counts": dict(doc_type_counts),
            "failures": failure_details[:20],
        }

    # Cross-split leakage checks (only meaningful across train/validation/test)
    leakage_errors: List[str] = []
    eval_splits = [s for s in ("train", "validation", "test") if s in templates_by_split]
    for i in range(len(eval_splits)):
        for j in range(i + 1, len(eval_splits)):
            s1, s2 = eval_splits[i], eval_splits[j]
            t_overlap = templates_by_split[s1] & templates_by_split[s2]
            if t_overlap:
                leakage_errors.append(f"Template leakage between {s1} and {s2}: {sorted(t_overlap)}")
            sc_overlap = scenarios_by_split[s1] & scenarios_by_split[s2]
            if sc_overlap:
                leakage_errors.append(f"Scenario leakage between {s1} and {s2}: {sorted(sc_overlap)}")

    duplicate_inputs = {
        h: locs for h, locs in seen_user_hashes.items() if len(locs) > 1
    }

    return {
        "total_samples": total_samples,
        "total_passed": total_passed,
        "total_failed": total_failed,
        "duplicate_sample_ids": len(seen_ids) != total_samples,
        "duplicate_user_prompts_count": len(duplicate_inputs),
        "duplicate_user_prompts_examples": list(duplicate_inputs.values())[:10],
        "leakage_errors": leakage_errors,
        "files": file_reports,
    }
