"""Standalone validator for the TradeLoom production SFT dataset.

Usage: python datasets/production_sft/validate_dataset.py [dataset_dir]
Defaults to the directory containing this script. Writes dataset_report.md
into that directory and prints a compact JSON summary to stdout.
Checks the actual backend Pydantic schemas (DiscrepancyInvestigationResult
and the 7 document schemas), evidence/corpus consistency, duplicates,
near-duplicates and split leakage by transaction_group_id.
"""
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app.services.comparison import CHECKS  # noqa: E402
from app.services.discrepancy_ai.schemas import DiscrepancyInvestigationResult  # noqa: E402
from app.services.document_ai.schemas import (  # noqa: E402
    BillOfLadingSchema, CertificateOfOriginSchema, InspectionCertificateSchema,
    InsuranceCertificateSchema, InvoiceSchema, LCSchema, PackingListSchema,
)
from app.services.rag.chunking import chunk_regulatory_corpus  # noqa: E402
from app.services.document_ai.evidence import ground_value_in_pages  # noqa: E402
from app.services.document_ai.pdf_reader import PageData  # noqa: E402
from app.services.extraction import _normalize_for_field  # noqa: E402

SCHEMAS = {"lc": LCSchema, "commercial_invoice": InvoiceSchema, "packing_list": PackingListSchema,
           "bill_of_lading": BillOfLadingSchema, "certificate_of_origin": CertificateOfOriginSchema,
           "insurance_certificate": InsuranceCertificateSchema, "inspection_certificate": InspectionCertificateSchema}
CHECK_IDS = {c["id"] for c in CHECKS} | {"required_field", "required_document"}
CHUNKS = {c.chunk_id: c for c in chunk_regulatory_corpus()}

def tokens(text):
    return set(re.findall(r"[a-z0-9][a-z0-9_\-]{2,}", text.lower()))

def main():
    d = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    files = {"train": d / "tradeloom_train.jsonl", "validation": d / "tradeloom_validation.jsonl",
             "test": d / "tradeloom_test.jsonl", "all": d / "tradeloom_sft.jsonl"}
    errors = []; warnings = []
    records = {}; splits = {}
    for name, path in files.items():
        if not path.exists():
            errors.append(f"Missing file {path}"); continue
        rows = []
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip(): continue
            try: rows.append(json.loads(line))
            except Exception as e: errors.append(f"{path.name}:{i} invalid JSONL: {e}")
        records[name] = rows
        if name != "all": splits[name] = rows
    allrows = records.get("all", [])
    # union consistency
    union_ids = [r.get("id") for s in splits.values() for r in s]
    if sorted(union_ids) != sorted(r.get("id") for r in allrows):
        errors.append("tradeloom_sft.jsonl id set != union of splits")
    # per-record checks
    seen_user = {}
    dup_users = 0
    group_splits = defaultdict(set)
    schema_fail = 0
    for split_name, rows in records.items():
        for r in rows:
            rid = r.get("id", "?")
            def err(msg): errors.append(f"{split_name}:{rid}: {msg}")
            for f in ("id","task_type","scenario","expected_input","expected_output","messages","quality"):
                if f not in r: err(f"missing envelope field {f}")
            msgs = r.get("messages") or []
            if [m.get("role") for m in msgs] != ["system","user","assistant"]:
                err("message roles != [system,user,assistant]"); continue
            if any(not str(m.get("content") or "").strip() for m in msgs): err("empty message content")
            asst_text = msgs[2]["content"]
            if asst_text.strip().startswith("```"): err("assistant content has markdown fences")
            try: asst = json.loads(asst_text)
            except Exception as e: err(f"assistant not strict JSON: {e}"); continue
            if asst != r.get("expected_output"): err("expected_output != parsed assistant content")
            task = r.get("task_type"); q = r.get("quality") or {}
            gid = q.get("transaction_group_id")
            if gid and split_name != "all": group_splits[gid].add(split_name)
            uh = hash(msgs[1]["content"])
            # exact user duplicate within same split file set (all-file check below covers)
            if split_name == "all":
                if uh in seen_user: dup_users += 1
                seen_user[uh] = rid
            if task == "investigation":
                if not msgs[0]["content"].startswith("You are the TradeLoom Discrepancy Investigation Agent"): err("wrong system prompt for investigation")
                try: res = DiscrepancyInvestigationResult.model_validate(asst)
                except Exception as e: schema_fail += 1; err(f"schema: {e}"); continue
                inp = r.get("expected_input") or {}
                try:
                    if json.loads(msgs[1]["content"]) != inp: err("expected_input != parsed user content")
                except Exception: err("user content not JSON for investigation")
                f = inp.get("finding") or {}
                if res.discrepancy_id != f.get("finding_id"): err("discrepancy_id != finding_id")
                if res.severity != f.get("severity"): err("severity altered vs finding")
                if res.discrepancy_type != f.get("category"): err("discrepancy_type != finding category")
                evmap = {(e.get("document_id"), e.get("field")): e for e in inp.get("evidence", [])}
                for ev in res.evidence:
                    src = evmap.get((ev.document_id, ev.field))
                    if not src: err(f"evidence not in input: {ev.field}")
                    elif not (ev.filename==src.get("filename") and ev.page==src.get("page") and ev.evidence_text==src.get("evidence_text") and ev.value==src.get("normalized_value")):
                        err(f"evidence mismatch: {ev.field}")
                if q.get("rule_id") not in CHECK_IDS: err(f"invalid rule_id {q.get('rule_id')}")
                ref = res.relevant_reference
                if ref:
                    ch = CHUNKS.get(ref.chunk_id or "")
                    if not ch: err(f"chunk_id not in corpus: {ref.chunk_id}")
                    elif not (ref.regulation==ch.regulation and ref.article==ch.article and ref.citation_text==ch.content):
                        err("relevant_reference != corpus chunk")
                    if not any(c.get("chunk_id")==ref.chunk_id for c in inp.get("retrieved_regulatory_rules", [])):
                        err("cited chunk not in retrieved_regulatory_rules")
                    if q.get("regulatory_status") != "corpus_verified": err("regulatory_status should be corpus_verified when reference cited")
                else:
                    if q.get("regulatory_status") != "no_reference": err("regulatory_status should be no_reference when no reference")
                if not res.is_conclusive:
                    if not res.uncertainty_notes: err("inconclusive without uncertainty_notes")
                    if res.confidence_score is not None and res.confidence_score > 0.50: err("inconclusive confidence > 0.50")
            elif task == "extraction":
                if not msgs[0]["content"].startswith("You are TradeLoom's trade finance document extraction engine"): err("wrong system prompt for extraction")
                doc = (r.get("expected_input") or {}).get("document_type")
                cls = SCHEMAS.get(doc or "")
                if cls is None: err(f"unknown extraction document_type {doc}"); continue
                extra = set(asst.keys()) - set(cls.model_fields); missing = set(cls.model_fields) - set(asst.keys())
                if extra: err(f"unsupported extraction fields {sorted(extra)}")
                if missing: err(f"missing extraction fields {sorted(missing)}")
                try: obj = cls.model_validate(asst)
                except Exception as e: schema_fail += 1; err(f"schema: {e}"); continue
                if q.get("rule_id") is not None: err("extraction rule_id must be null")
                text = (r.get("expected_input") or {}).get("document_text", "")
                if text not in msgs[1]["content"]: err("expected_input document_text not in user message")
                pages = [PageData(page_number=1, text=text)]
                for fn, val in obj.model_dump(mode="json").items():
                    if val in (None, "", []) or isinstance(val, (list, dict, bool)): continue
                    if ground_value_in_pages(fn, str(val), pages, normalized_value=_normalize_for_field(fn, str(val))) is None:
                        err(f"ungrounded extraction field {fn}={val!r}")
            else:
                err(f"invalid task_type {task}")
    dup_users = max(0, dup_users)
    leaked = {g: s for g, s in group_splits.items() if len(s) > 1}
    if leaked: errors.append(f"split leakage: {len(leaked)} transaction groups in multiple splits")
    # near-duplicate detection (word-set Jaccard via inverted index on mid-frequency tokens)
    rows = allrows
    toksets = [tokens((r["messages"][1]["content"] if r.get("messages") else "")) for r in rows]
    df = Counter()
    for ts in toksets:
        for t in ts: df[t] += 1
    index = defaultdict(list)
    for i, ts in enumerate(toksets):
        for t in ts:
            if 2 <= df[t] <= 100: index[t].append(i)
    cand = Counter()
    for idxs in index.values():
        if len(idxs) > 100: continue
        for a in range(len(idxs)):
            for b in range(a+1, len(idxs)):
                cand[(idxs[a], idxs[b])] += 1
    near = []
    for (a, b), _shared in cand.items():
        inter = len(toksets[a] & toksets[b]); union = len(toksets[a] | toksets[b])
        if union and inter/union > 0.90: near.append((rows[a].get("id"), rows[b].get("id"), round(inter/union,3)))
    # Adjusted near-duplicates: exclude by-design identical retrieved corpus text and the
    # backend-templated finding description boilerplate; compare decision-relevant values.
    id2split = {}
    for sname, srows in splits.items():
        for r in srows: id2split[r.get("id")] = sname
    def adjusted_tokens(r):
        if r.get("task_type") == "investigation":
            inp = r.get("expected_input") or {}; f = inp.get("finding") or {}
            parts = [str(f.get("expected_value","")), str(f.get("actual_value","")), str(f.get("difference",""))]
            for e in inp.get("evidence", []):
                parts += [e.get("filename",""), e.get("field",""), e.get("raw_value",""), e.get("normalized_value","")]
            return tokens(" ".join(parts))
        return tokens(r["messages"][1]["content"] if r.get("messages") else "")
    adj_sets = [adjusted_tokens(r) for r in rows]
    adj_df = Counter()
    for ts in adj_sets:
        for t in ts: adj_df[t] += 1
    adj_index = defaultdict(list)
    for i, ts in enumerate(adj_sets):
        for t in ts:
            if 2 <= adj_df[t] <= 100: adj_index[t].append(i)
    adj_cand = Counter()
    for idxs in adj_index.values():
        if len(idxs) > 100: continue
        for a in range(len(idxs)):
            for b in range(a+1, len(idxs)): adj_cand[(idxs[a], idxs[b])] += 1
    near_adj = []; near_adj_cross = 0
    for (a, b) in adj_cand:
        inter = len(adj_sets[a] & adj_sets[b]); union = len(adj_sets[a] | adj_sets[b])
        if union and inter/union > 0.90:
            near_adj.append((rows[a].get("id"), rows[b].get("id"), round(inter/union,3)))
            if id2split.get(rows[a].get("id")) != id2split.get(rows[b].get("id")): near_adj_cross += 1
    # report
    def dist(keyfn):
        c = Counter(keyfn(r) for r in rows); return dict(c.most_common())
    report = {
        "total_examples": len(rows),
        "by_task_type": dist(lambda r: r.get("task_type")),
        "by_bucket": dist(lambda r: (r.get("quality") or {}).get("bucket")),
        "by_scenario": dist(lambda r: r.get("scenario")),
        "by_rule_id": dist(lambda r: (r.get("quality") or {}).get("rule_id")),
        "train": len(splits.get("train", [])), "validation": len(splits.get("validation", [])), "test": len(splits.get("test", [])),
        "verification_status": dist(lambda r: (r.get("quality") or {}).get("verification_status")),
        "regulatory_status": dist(lambda r: (r.get("quality") or {}).get("regulatory_status")),
        "schema_validation_failures": schema_fail,
        "exact_duplicate_user_prompts": dup_users,
        "near_duplicate_pairs_jaccard_gt_0.90": len(near),
        "near_duplicate_pairs_adjusted_gt_0.90": len(near_adj),
        "near_duplicate_pairs_adjusted_cross_split": near_adj_cross,
        "near_duplicate_examples": near[:10],
        "near_duplicate_adjusted_examples": near_adj[:10],
        "leaked_transaction_groups": len(leaked),
        "regulatory_coverage_investigation": (
            f"{sum(1 for r in rows if r.get('task_type')=='investigation' and (r.get('quality') or {}).get('regulatory_status')=='corpus_verified')}"
            f"/{sum(1 for r in rows if r.get('task_type')=='investigation')} investigation examples cite a corpus-verified chunk"),
        "total_errors": len(errors),
        "errors_sample": errors[:50],
    }
    md = ["# TradeLoom SFT Dataset Report", "",
          f"- **Total examples:** {report['total_examples']}",
          f"- **Train / validation / test:** {report['train']} / {report['validation']} / {report['test']}",
          f"- **By task_type:** {report['by_task_type']}",
          f"- **By bucket:** {report['by_bucket']}",
          f"- **By scenario:** {report['by_scenario']}",
          f"- **By rule_id:** {report['by_rule_id']}",
          f"- **Verification status:** {report['verification_status']}",
          f"- **Regulatory status:** {report['regulatory_status']}",
          f"- **Schema validation failures:** {report['schema_validation_failures']}",
          f"- **Exact duplicate user prompts:** {report['exact_duplicate_user_prompts']}",
          f"- **Near-duplicate pairs (word Jaccard > 0.90, raw user text):** {report['near_duplicate_pairs_jaccard_gt_0.90']}",
          f"- **Near-duplicate pairs (adjusted, excl. retrieved corpus text & finding boilerplate):** {report['near_duplicate_pairs_adjusted_gt_0.90']} (cross-split: {report['near_duplicate_pairs_adjusted_cross_split']})",
          f"- **Leaked transaction groups across splits:** {report['leaked_transaction_groups']}",
          f"- **Regulatory coverage:** {report['regulatory_coverage_investigation']}",
          f"- **Total validation errors:** {report['total_errors']}", ""]
    if report["near_duplicate_examples"]:
        md += ["## Near-duplicate examples", ""] + [f"- `{a}` vs `{b}` Jaccard {j}" for a,b,j in report["near_duplicate_examples"]] + [""]
    if errors:
        md += ["## Errors (first 50)", ""] + [f"- {e}" for e in errors[:50]] + [""]
    (d / "dataset_report.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps(report, indent=2)[:6000])
    return 0 if not errors else 1

if __name__ == "__main__":
    raise SystemExit(main())
