"""Validate TradeLoom SFT JSONL files before training (stdlib only).

Checks: JSONL parsing, envelope fields, message roles/content, strict-JSON
assistant outputs, task types, metadata leakage into conversations, and
split isolation (ids, transaction groups, exact user prompts).
Exit code 0 = clean, 1 = errors. Never modifies any file.
"""
import argparse, hashlib, json, sys
from collections import Counter
from pathlib import Path

LEAK_MARKERS = ['"expected_input"', '"expected_output"', '"quality"', '"transaction_group_id"',
                '"verification_status"', '"regulatory_status"', '"rule_id"', '"bucket"']

def load(path):
    rows, errs = [], []
    if not path.exists():
        return rows, [f"missing file: {path}"]
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except Exception as e:
            errs.append(f"{path.name}:{i}: invalid JSON: {e}")
    return rows, errs

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset-dir", default=None, help="defaults to ../dataset relative to this script")
    args = ap.parse_args()
    here = Path(__file__).resolve().parent
    d = Path(args.dataset_dir) if args.dataset_dir else here.parent / "dataset"
    files = {"train": d / "tradeloom_train.jsonl", "validation": d / "tradeloom_validation.jsonl",
             "test": d / "tradeloom_test.jsonl", "all": d / "tradeloom_sft.jsonl"}
    errors = []
    data = {}
    for name, path in files.items():
        rows, errs = load(path)
        data[name] = rows
        errors += errs
    split_ids, split_groups, split_users = {}, {}, {}
    counts = {}
    for name in ("train", "validation", "test"):
        rows = data.get(name, [])
        counts[name] = len(rows)
        ids, groups, users = set(), set(), set()
        for r in rows:
            rid = r.get("id", "?")
            def err(m): errors.append(f"{name}:{rid}: {m}")
            for f in ("id", "task_type", "scenario", "expected_input", "expected_output", "messages", "quality"):
                if f not in r: err(f"missing field {f}")
            if r.get("task_type") not in ("investigation", "extraction"):
                err(f"invalid task_type {r.get('task_type')!r}")
            msgs = r.get("messages") or []
            if [m.get("role") for m in msgs] != ["system", "user", "assistant"]:
                err("roles must be [system, user, assistant]"); continue
            for m in msgs:
                if not str(m.get("content") or "").strip(): err("empty message content")
                blob = str(m.get("content") or "")
                for mk in LEAK_MARKERS:
                    if mk in blob: err(f"metadata leakage marker {mk} in conversation")
                if "TXN-2026" in blob: err("transaction_group_id leaked into conversation")
            try:
                json.loads(msgs[2]["content"])
            except Exception as e:
                err(f"assistant content not strict JSON: {e}")
            if msgs[2]["content"].strip().startswith("```"):
                err("assistant content has markdown fences")
            ids.add(rid)
            groups.add((r.get("quality") or {}).get("transaction_group_id"))
            users.add(hashlib.sha256(msgs[1]["content"].encode()).hexdigest())
        split_ids[name], split_groups[name], split_users[name] = ids, groups, users
    # isolation
    names = ["train", "validation", "test"]
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            for label, da, db in (("ids", split_ids, split_ids), ("transaction groups", split_groups, split_groups), ("user prompts", split_users, split_users)):
                inter = da[a] & db[b]
                if inter: errors.append(f"split leakage ({label}) between {a} and {b}: {len(inter)} shared")
    # union consistency
    union = sorted(set(split_ids.get("train", set())) | set(split_ids.get("validation", set())) | set(split_ids.get("test", set())))
    allids = sorted(r.get("id") for r in data.get("all", []))
    if union != allids:
        errors.append("tradeloom_sft.jsonl ids != union of split ids")
    summary = {"counts": counts, "total_all_file": len(data.get("all", [])),
               "by_task_type": dict(Counter(r.get("task_type") for r in data.get("all", []))),
               "errors": len(errors), "error_sample": errors[:30]}
    print(json.dumps(summary, indent=2))
    return 1 if errors else 0

if __name__ == "__main__":
    raise SystemExit(main())
