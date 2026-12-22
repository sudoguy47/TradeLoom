"""CLI pipeline for generating and validating TradeLoom SFT datasets (pilot & full)."""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
DATASET_DIR = REPO_ROOT / "datasets" / "tradeloom_sft"

from dataset_engineering.catalog import (  # noqa: E402
    SCENARIO_FAMILIES,
    SPLIT_SEED_RANGES,
    SPLIT_TEMPLATES,
    generate_scenario,
)
from dataset_engineering.generators import (  # noqa: E402
    generate_classification_sample,
    generate_evidence_sample,
    generate_extraction_sample,
    generate_investigation_sample,
    generate_uncertainty_sample,
)
from dataset_engineering.validator import validate_dataset_files  # noqa: E402

DOC_TYPES_7 = [
    "lc",
    "commercial_invoice",
    "packing_list",
    "bill_of_lading",
    "certificate_of_origin",
    "insurance_certificate",
    "inspection_certificate",
]

INVESTIGATION_VARIANTS = [
    "incorrect_invoice_amount",
    "shipment_date_mismatch",
    "insurance_discrepancy",
    "currency_mismatch",
    "port_mismatch",
    "goods_description_mismatch",
    "packing_weight_discrepancy",
    "inconclusive_missing_evidence",
]

UNCERTAINTY_PATTERNS = [
    "missing_required_extraction",
    "unreadable_or_absent_evidence",
    "conflicting_values_evidence",
    "inconclusive_investigation",
    "corrupted_unknown_classification",
]


def _write_jsonl(path: Path, samples: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for s in samples:
            fh.write(json.dumps(s, ensure_ascii=False) + "\n")


def build_split_samples(
    *,
    split: str,
    counts: Dict[str, int],
) -> Dict[str, List[Dict[str, Any]]]:
    seed_base, _ = SPLIT_SEED_RANGES[split]
    templates = SPLIT_TEMPLATES[split]
    seed_cursor = seed_base

    def next_scenario(family: str, idx: int):
        nonlocal seed_cursor
        seed_cursor += 1
        tmpl = templates[idx % len(templates)]
        sc_id = f"SC-{split.upper()}-{seed_cursor}"
        return generate_scenario(
            scenario_id=sc_id,
            scenario_family=family,
            template_id=tmpl,
            split=split,
            seed=seed_cursor,
        ), seed_cursor

    out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    # 1. Dataset A: Extraction
    for i in range(counts["extraction"]):
        doc_type = DOC_TYPES_7[i % len(DOC_TYPES_7)]
        family = SCENARIO_FAMILIES[i % len(SCENARIO_FAMILIES)]
        sc, s = next_scenario(family, i)
        ocr_flag = (i % 4 == 3)
        omit = set()
        if i % 5 == 0 and doc_type == "lc":
            omit = {"tolerance", "incoterms"}
        elif i % 5 == 0 and doc_type == "commercial_invoice":
            omit = {"po_reference"}
        sample = generate_extraction_sample(
            sample_id=f"ext-{split}-{i+1:04d}",
            sc=sc,
            doc_type=doc_type,
            split=split,
            seed=s,
            include_ocr_noise=ocr_flag,
            omit_fields=omit,
        )
        out["extraction"].append(sample)

    # 2. Dataset B: Evidence Grounding
    for i in range(counts["evidence"]):
        doc_type = DOC_TYPES_7[i % len(DOC_TYPES_7)]
        family = SCENARIO_FAMILIES[(i + 3) % len(SCENARIO_FAMILIES)]
        sc, s = next_scenario(family, i + 1)
        has_blocks = (i % 3 != 2)  # mix spatial blocks and text-only (must emit bbox=null)
        ocr_flag = (i % 2 == 1)
        omit = {"po_reference"} if (doc_type == "commercial_invoice" and i % 4 == 0) else (
            {"expiry_place"} if (doc_type == "lc" and i % 4 == 0) else set()
        )
        sample = generate_evidence_sample(
            sample_id=f"ev-{split}-{i+1:04d}",
            sc=sc,
            doc_type=doc_type,
            split=split,
            seed=s,
            include_spatial_blocks=has_blocks,
            include_ocr_noise=ocr_flag,
            omit_fields=omit,
        )
        out["evidence"].append(sample)

    # 3. Dataset C: Discrepancy Investigation
    for i in range(counts["investigation"]):
        variant = INVESTIGATION_VARIANTS[i % len(INVESTIGATION_VARIANTS)]
        sc_fam = variant if variant in SCENARIO_FAMILIES else "missing_unreadable_fields"
        sc, s = next_scenario(sc_fam, i + 2)
        sample = generate_investigation_sample(
            sample_id=f"inv-{split}-{i+1:04d}",
            sc=sc,
            variant=variant,
            split=split,
            seed=s,
        )
        out["investigation"].append(sample)

    # 4. Dataset D: Classification (edge cases)
    cls_types = DOC_TYPES_7 + ["other", "other", "other"]
    edge_modes = ["headerless", "ocr_noisy", "misleading_filename", "truncated"]
    for i in range(counts["classification"]):
        doc_type = cls_types[i % len(cls_types)]
        edge_mode = edge_modes[i % len(edge_modes)]
        sc, s = next_scenario("ambiguous_ocr_values", i + 3)
        sample = generate_classification_sample(
            sample_id=f"cls-{split}-{i+1:04d}",
            sc=sc,
            doc_type=doc_type,
            edge_mode=edge_mode,
            split=split,
            seed=s,
        )
        out["classification"].append(sample)

    # 5. Dataset E: Uncertainty & Missing Information
    for i in range(counts["uncertainty"]):
        pattern = UNCERTAINTY_PATTERNS[i % len(UNCERTAINTY_PATTERNS)]
        sc, s = next_scenario("missing_unreadable_fields", i + 4)
        sample = generate_uncertainty_sample(
            sample_id=f"unc-{split}-{i+1:04d}",
            sc=sc,
            pattern=pattern,
            split=split,
            seed=s,
        )
        out["uncertainty"].append(sample)

    return out


def run_pilot() -> None:
    pilot_dir = DATASET_DIR / "pilot"
    pilot_counts = {
        "extraction": 28,
        "evidence": 24,
        "investigation": 24,
        "uncertainty": 20,
        "classification": 12,
    }
    samples_by_task = build_split_samples(split="pilot", counts=pilot_counts)
    written: List[Path] = []
    for task, rows in samples_by_task.items():
        p = pilot_dir / f"{task}_pilot.jsonl"
        _write_jsonl(p, rows)
        written.append(p)

    report = validate_dataset_files(written)
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    report["mode"] = "pilot"
    (pilot_dir / "pilot_validation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "mode": "pilot",
        "total_samples": report["total_samples"],
        "total_passed": report["total_passed"],
        "total_failed": report["total_failed"],
        "duplicate_user_prompts_count": report["duplicate_user_prompts_count"],
        "leakage_errors": report["leakage_errors"],
        "files": {k: {"count": v["count"], "passed": v["passed"], "failed": v["failed"], "failures": v["failures"][:3]} for k, v in report["files"].items()},
    }, indent=2))


def run_full() -> None:
    split_plan = {
        "train": {"extraction": 140, "evidence": 112, "investigation": 84, "uncertainty": 48, "classification": 36},
        "validation": {"extraction": 30, "evidence": 24, "investigation": 18, "uncertainty": 12, "classification": 12},
        "test": {"extraction": 30, "evidence": 24, "investigation": 18, "uncertainty": 12, "classification": 12},
    }
    written: List[Path] = []
    for split, counts in split_plan.items():
        samples_by_task = build_split_samples(split=split, counts=counts)
        for task, rows in samples_by_task.items():
            p = DATASET_DIR / f"{task}_{split}.jsonl"
            _write_jsonl(p, rows)
            written.append(p)

    report = validate_dataset_files(written)
    report["generated_at"] = datetime.now(timezone.utc).isoformat()
    report["mode"] = "full"
    (DATASET_DIR / "validation_raw_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({
        "mode": "full",
        "total_samples": report["total_samples"],
        "total_passed": report["total_passed"],
        "total_failed": report["total_failed"],
        "duplicate_user_prompts_count": report["duplicate_user_prompts_count"],
        "leakage_errors": report["leakage_errors"],
    }, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="TradeLoom SFT Dataset Generator & Validator")
    parser.add_argument("--mode", choices=["pilot", "full"], default="pilot")
    args = parser.parse_args()
    if args.mode == "pilot":
        run_pilot()
    else:
        run_full()


if __name__ == "__main__":
    main()
