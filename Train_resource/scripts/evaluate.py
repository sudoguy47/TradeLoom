"""Evaluate the fine-tuned TradeLoom adapter on the held-out TEST split.

Metrics: strict-JSON validity, schema validity (required fields/types/exact
extraction keys -- full Pydantic validation when the TradeLoom backend is
importable, lightweight built-in checks otherwise), decision correctness
(investigation: is_conclusive/severity/discrepancy_type vs expected;
extraction: per-field exact-match accuracy), evidence consistency
(cited evidence exists in input with matching values), unsupported
regulatory claims (cited chunk not retrieved or citation != retrieved content).
Writes outputs/evaluation_report.md (+ .json). Greedy decoding.
"""
import argparse, json, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_config, package_root  # noqa: E402

# Schema field lists mirrored from backend document_ai/schemas (fallback when
# the TradeLoom backend package is not present in the Colab environment).
DOC_FIELDS = {
 "lc": ["lc_number","issue_date","expiry_date","expiry_place","currency","amount","tolerance","tolerance_plus","tolerance_minus","quantity","applicant","beneficiary","issuing_bank","advising_bank","port_of_loading","port_of_discharge","latest_shipment_date","partial_shipments","transhipment","incoterms","goods_description","required_documents","documents_required","additional_conditions","country_of_origin","insurance_conditions"],
 "commercial_invoice": ["invoice_number","invoice_date","exporter","buyer","lc_reference","po_reference","country_of_origin","incoterms","currency","goods_description","quantity","unit_price","total_amount","subtotal","freight","insurance","discount","tax","total_quantity","quantity_unit","gross_weight","net_weight","line_items"],
 "packing_list": ["packing_list_number","packing_list_date","exporter","buyer","lc_reference","invoice_reference","goods_description","total_packages","total_cartons","total_quantity","quantity_unit","gross_weight","net_weight","measurement","marks_and_numbers","container_numbers","seal_numbers","items"],
 "bill_of_lading": ["bl_number","lc_reference","shipper","consignee","notify_party","carrier","vessel","voyage_number","port_of_loading","port_of_discharge","place_of_receipt","place_of_delivery","shipped_on_board_date","freight_terms","number_of_originals","clean_on_board_status","is_clean_on_board","clauses","total_packages","gross_weight","measurement","container_numbers","seal_numbers","marks_and_numbers","goods_description"],
 "certificate_of_origin": ["certificate_number","lc_reference","exporter","consignee","country_of_origin","country_of_destination","issuing_authority","issue_date","goods_description","quantity","gross_weight","marks_and_numbers","hs_codes","origin_criteria","is_certified"],
 "insurance_certificate": ["policy_number","lc_reference","insurance_company","insured_party","beneficiary","currency","insured_amount","coverage_percentage","coverage_type","institute_cargo_clauses","effective_date","expiry_date","claims_payable_location","shipment_details"],
 "inspection_certificate": ["certificate_number","lc_reference","inspection_agency","inspector_name","inspection_date","inspection_location","goods_inspected","quantity_inspected","quality_result","conformity_statement","is_approved"],
}
INV_REQUIRED = ["discrepancy_id","discrepancy_type","severity","explanation","affected_documents","affected_fields","suggested_review_action"]

def schema_ok(task, expected_input, out):
    if not isinstance(out, dict): return False, "not an object"
    if task == "investigation":
        for f in INV_REQUIRED:
            if f not in out: return False, f"missing {f}"
        if not all(isinstance(out[f], str) for f in ("discrepancy_id","discrepancy_type","severity","explanation","suggested_review_action")): return False, "bad scalar types"
        if not all(isinstance(out[f], list) for f in ("affected_documents","affected_fields")): return False, "bad list types"
        cs = out.get("confidence_score")
        if cs is not None and not (isinstance(cs,(int,float)) and 0.0 <= cs <= 1.0): return False, "confidence out of bounds"
        for ev in out.get("evidence", []) or []:
            if not all(k in ev for k in ("document_id","filename","field","value","evidence_text")): return False, "evidence item missing keys"
            if int(ev.get("page", 0)) < 1: return False, "evidence page < 1"
        ref = out.get("relevant_reference")
        if ref is not None and not all(k in ref for k in ("regulation","article","title","citation_text")): return False, "reference missing keys"
        return True, ""
    doc = expected_input.get("document_type")
    fields = DOC_FIELDS.get(doc or "")
    if fields is None: return False, f"unknown doc {doc}"
    if set(out.keys()) != set(fields): return False, f"key mismatch extra={sorted(set(out)-set(fields))} missing={sorted(set(fields)-set(out))}"
    return True, ""

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--adapter", default=None, help="adapter dir (default: config final_adapter_dir)")
    ap.add_argument("--limit", type=int, default=50, help="evaluate evenly-spaced sample of this many test rows (0 = all)")
    ap.add_argument("--max-new-tokens", type=int, default=768)
    args = ap.parse_args()
    root = package_root()
    cfg = load_config(args.config or root / "config.yaml")
    adapter = Path(args.adapter) if args.adapter else root / cfg["paths"]["final_adapter_dir"]
    if not adapter.exists():
        raise SystemExit(f"Adapter not found at {adapter}. Train first (scripts/train.py) or pass --adapter.")
    test_path = root / cfg["paths"]["dataset_dir"] / "tradeloom_test.jsonl"
    rows = [json.loads(l) for l in test_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.limit and args.limit < len(rows):
        step = len(rows) / args.limit
        rows = [rows[int(i * step)] for i in range(args.limit)]
    print(f"Evaluating {len(rows)} test examples with adapter {adapter}")

    import torch
    from unsloth import FastLanguageModel
    from peft import PeftModel
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=cfg["model"]["model_id"], max_seq_length=int(cfg["model"]["max_seq_length"]), load_in_4bit=True)
    model = PeftModel.from_pretrained(model, str(adapter))
    FastLanguageModel.for_inference(model)
    model.eval()

    stats = Counter(); field_tot = Counter(); field_ok = Counter(); failures = []
    for r in rows:
        msgs = r["messages"][:2]
        prompt = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        inputs = tokenizer(prompt, return_tensors="pt").to("cuda")
        with torch.no_grad():
            gen = model.generate(**inputs, max_new_tokens=args.max_new_tokens, do_sample=False,
                                 pad_token_id=tokenizer.eos_token_id)
        text = tokenizer.decode(gen[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()
        task = r["task_type"]; exp = r["expected_output"]; inp = r["expected_input"]
        out, parse_err = None, ""
        if text.startswith("```"):
            stats["markdown_fenced"] += 1
        try:
            out = json.loads(text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip())
        except Exception as e:
            parse_err = str(e)
        if out is None:
            stats["json_invalid"] += 1
            failures.append((r["id"], f"JSON parse: {parse_err}"))
            continue
        stats["json_valid"] += 1
        ok, why = schema_ok(task, inp, out)
        stats["schema_valid" if ok else "schema_invalid"] += 1
        if not ok: failures.append((r["id"], f"schema: {why}"))
        if task == "investigation":
            if out.get("is_conclusive") == exp.get("is_conclusive") and out.get("severity") == exp.get("severity") and out.get("discrepancy_type") == exp.get("discrepancy_type"):
                stats["decision_correct"] += 1
            else:
                failures.append((r["id"], f"decision mismatch got conc={out.get('is_conclusive')} sev={out.get('severity')} type={out.get('discrepancy_type')} expected conc={exp.get('is_conclusive')} sev={exp.get('severity')} type={exp.get('discrepancy_type')}"))
            evmap = {(e.get("document_id"), e.get("field")): e for e in inp.get("evidence", [])}
            ev_ok = all((ev.get("document_id"), ev.get("field")) in evmap and evmap[(ev.get("document_id"), ev.get("field"))].get("normalized_value") == ev.get("value") for ev in (out.get("evidence") or []))
            stats["evidence_consistent" if ev_ok else "evidence_inconsistent"] += 1
            ref = out.get("relevant_reference")
            if ref:
                retr = {c.get("chunk_id"): c for c in inp.get("retrieved_regulatory_rules", [])}
                sup = ref.get("chunk_id") in retr and retr[ref["chunk_id"]].get("content") == ref.get("citation_text")
                stats["regulatory_supported" if sup else "regulatory_unsupported"] += 1
                if not sup: failures.append((r["id"], "unsupported regulatory citation"))
            else:
                stats["regulatory_none"] += 1
        else:
            for f in DOC_FIELDS.get(inp.get("document_type", ""), []):
                field_tot[f] += 1
                if out.get(f) == exp.get(f): field_ok[f] += 1
    total_fields = sum(field_tot.values()); ok_fields = sum(field_ok.values())
    summary = {"evaluated": len(rows), "json_valid": stats["json_valid"], "json_invalid": stats["json_invalid"],
               "schema_valid": stats["schema_valid"], "schema_invalid": stats["schema_invalid"],
               "decision_correct_investigation": stats["decision_correct"],
               "evidence_consistent": stats["evidence_consistent"], "evidence_inconsistent": stats["evidence_inconsistent"],
               "regulatory_supported": stats["regulatory_supported"], "regulatory_unsupported": stats["regulatory_unsupported"],
               "extraction_field_accuracy": (round(ok_fields/total_fields, 4) if total_fields else None),
               "failures_sample": failures[:30]}
    outdir = root / "outputs"; outdir.mkdir(exist_ok=True)
    (outdir / "evaluation_report.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    md = ["# TradeLoom Evaluation Report (test split)", "",
          f"- Evaluated: **{summary['evaluated']}** test examples (adapter: `{adapter}`)",
          f"- JSON valid (strict-ish parse): {summary['json_valid']} · invalid: {summary['json_invalid']} · markdown-fenced: {stats['markdown_fenced']}",
          f"- Schema valid: {summary['schema_valid']} · invalid: {summary['schema_invalid']}",
          f"- Investigation decision correct (conclusive+severity+type): {summary['decision_correct_investigation']}",
          f"- Evidence consistent / inconsistent: {summary['evidence_consistent']} / {summary['evidence_inconsistent']}",
          f"- Regulatory supported / unsupported / none: {summary['regulatory_supported']} / {summary['regulatory_unsupported']} / {summary['regulatory_none']}",
          f"- Extraction field exact-match accuracy: {summary['extraction_field_accuracy']}", "",
          "## Failures (first 30)", ""] + [f"- `{i}` {m}" for i, m in failures[:30]]
    (outdir / "evaluation_report.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md[:12]))

if __name__ == "__main__":
    main()
