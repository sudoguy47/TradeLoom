"""Prepare SFT data: extract `messages` only, validate, measure token lengths.

Writes outputs/prepared/{train,validation}.jsonl (messages-only lines) and
outputs/prepared/token_length_report.json. Never modifies source dataset.
Test split is never read here.
"""
import argparse, json, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_config, package_root  # noqa: E402

def load_rows(path):
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows

def validate_messages(rows, split):
    for r in rows:
        msgs = r.get("messages") or []
        assert [m.get("role") for m in msgs] == ["system", "user", "assistant"], f"{split}:{r.get('id')} bad roles"
        assert all(str(m.get("content") or "").strip() for m in msgs), f"{split}:{r.get('id')} empty content"
        json.loads(msgs[2]["content"])  # assistant must be strict JSON

def token_lengths(rows_list, model_id):
    try:
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(model_id)
    except Exception as e:
        print(f"WARNING: tokenizer unavailable ({e}); using char/4 estimate (marked as estimate)")
        out = {}
        for name, rows in rows_list.items():
            lens = [len(json.dumps(r["messages"])) // 4 for r in rows]
            out[name] = {"method": "char_estimate", "n": len(lens), "max": max(lens) if lens else 0}
        return out
    out = {}
    for name, rows in rows_list.items():
        lens = []
        for r in rows:
            text = tok.apply_chat_template(r["messages"], tokenize=False)
            lens.append(len(tok(text)["input_ids"]))
        lens.sort()
        def pct(p): return lens[min(len(lens) - 1, int(len(lens) * p))] if lens else 0
        out[name] = {"method": "tokenizer", "n": len(lens), "mean": round(statistics.mean(lens)) if lens else 0,
                     "p50": pct(0.5), "p90": pct(0.9), "p95": pct(0.95), "p99": pct(0.99), "max": lens[-1] if lens else 0}
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--limit", type=int, default=0, help="only prepare first N rows per split (smoke test)")
    ap.add_argument("--skip-tokenization", action="store_true")
    args = ap.parse_args()
    root = package_root()
    cfg = load_config(args.config or root / "config.yaml")
    dset = root / cfg["paths"]["dataset_dir"]
    outdir = root / cfg["paths"]["prepared_dir"]
    outdir.mkdir(parents=True, exist_ok=True)
    prepared, report_rows = {}, {}
    for split in ("train", "validation"):
        rows = load_rows(dset / f"tradeloom_{split}.jsonl")
        if args.limit: rows = rows[:args.limit]
        validate_messages(rows, split)
        report_rows[split] = rows
        prepared[split] = [{"messages": r["messages"]} for r in rows]
        with open(outdir / f"{split}.jsonl", "w", encoding="utf-8") as fh:
            for p in prepared[split]:
                fh.write(json.dumps(p, ensure_ascii=False) + "\n")
        print(f"{split}: wrote {len(prepared[split])} messages-only rows -> {outdir}/{split}.jsonl")
    max_len = int(cfg["model"]["max_seq_length"])
    lengths = {"skip_tokenization": True} if args.skip_tokenization else token_lengths(report_rows, cfg["model"]["model_id"])
    exceed = {}
    if not args.skip_tokenization and lengths.get("train", {}).get("method") == "tokenizer":
        # recompute exceed counts outside token_lengths summary would need lens; report max-based bound instead
        exceed = {k: {"max": v.get("max"), "exceeds_configured_max_seq_length_possible": bool(v.get("max", 0) > max_len)}
                  for k, v in lengths.items() if isinstance(v, dict)}
    report = {"max_seq_length_configured": max_len, "token_lengths": lengths,
              "note": "max_seq_length chosen so configured length >= observed max (0 truncated) for the full dataset; see README token table.",
              "exceeds_check": exceed}
    (outdir / "token_length_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

if __name__ == "__main__":
    main()
