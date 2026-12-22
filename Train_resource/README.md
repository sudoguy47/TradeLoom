# TradeLoom — Unsloth QLoRA Training Package

Self-contained package to fine-tune a 3B instruction model on the validated TradeLoom SFT
dataset (2,482 synthetic examples) using **Unsloth QLoRA on Google Colab (T4 16GB)**.
The source dataset in `datasets/production_sft/` is copied, never modified.

## Folder map

| Path | What it is |
|---|---|
| `dataset/tradeloom_sft.jsonl` | Complete validated dataset (2,482) |
| `dataset/tradeloom_train.jsonl` | Train split (1,987) — training only |
| `dataset/tradeloom_validation.jsonl` | Validation split (249) — loss/checkpoint selection only |
| `dataset/tradeloom_test.jsonl` | Test split (246) — **held out; evaluation only, never trained on** |
| `scripts/validate_training_data.py` | Pre-flight checks: parsing, roles, strict JSON, metadata-leakage, split isolation |
| `scripts/prepare_training.py` | Extracts `messages` only -> `outputs/prepared/*.jsonl`; token-length report |
| `scripts/train.py` | Unsloth 4-bit QLoRA + SFTTrainer; saves adapter + tokenizer |
| `scripts/evaluate.py` | Held-out test evaluation -> `outputs/evaluation_report.md/.json` |
| `scripts/common.py` | Shared config loader (pyyaml with offline fallback) |
| `config.yaml` | **All** training/model settings (single source of truth) |
| `Train_TradeLoom.ipynb` | Colab notebook orchestrating the scripts above (no duplicated logic) |
| `outputs/` | Prepared data, checkpoints, final adapter, evaluation reports (generated) |

## Dataset used

Investigation (1,686): single deterministic finding + documents/evidence/retrieved rules ->
`DiscrepancyInvestigationResult` JSON. Extraction (796): one document's text ->
per-type schema JSON. Only `messages` (system/user/assistant) enter training;
`expected_input/output`, `quality`, ids outside messages, etc. are stripped.
Splits are transaction-group-disjoint (validator-verified); test is never loaded by `train.py`.

## Model selection

**`Qwen/Qwen2.5-3B-Instruct`** — verified live on HF Hub: public, ungated,
`Qwen2ForCausalLM` (3.09B params), present ChatML template in `tokenizer_config.json`,
Unsloth-supported Qwen2 architecture, 4-bit QLoRA fits T4 16GB comfortably
(~2 GB quantized weights + LoRA optimizer states). License is `other` (qwen-research) —
review terms before commercial use. The ID is configurable: set `model.model_id` in
`config.yaml` (target modules in config are the standard `q/k/v/o/gate/up/down` set
for Qwen2-class models; adjust if you swap architecture families).
No weights are bundled in this package; they download on first training run.

## Sequence length (measured, not guessed)

Tokenized with the model's real tokenizer over the full chat format:
train mean 1,550 · p50 1,722 · p99 2,679 · **max 2,783**; validation max 2,727; test max 2,708.
`max_seq_length: 3072` therefore truncates **0 examples** (2560 would truncate 53 train rows).
`prepare_training.py` re-measures and writes `outputs/prepared/token_length_report.json`.

## Training summary (config.yaml)

4-bit NF4 + double quant, fp16 · LoRA r=16 α=32 dropout 0.05, all-linear targets ·
lr 1e-4 cosine, warmup 3%, weight decay 0.01 · 3 epochs · batch 2 × grad-accum 8
(effective 16) · gradient checkpointing via Unsloth · eval + save every 100 steps,
best checkpoint by `eval_loss` · seed 3407. Conservative for T4 16GB; if OOM, set
batch 1 / accumulation 16.

**Assistant-only loss honesty:** `train.py` inspects the installed TRL `SFTTrainer`
signature at runtime. It passes `assistant_only_loss=True` only if supported and logs
`ENABLED`; otherwise it logs a loud WARNING and trains full-sequence. Qwen2.5's stock
template has no `{% generation %}` tags, so check the log line before claiming
response-only training for a run.

## Run on Colab

1. Upload `Train_resource/` to Drive (e.g. `MyDrive/Train_resource/`), open `Train_TradeLoom.ipynb`, select **T4 GPU** runtime.
2. Run cells top-to-bottom: GPU check → pip install → locate folder → validate → prepare → train → evaluate → export zip.
3. Or manually: `python scripts/validate_training_data.py && python scripts/prepare_training.py && python scripts/train.py && python scripts/evaluate.py --limit 50`

## Outputs, resume, evaluate

- Checkpoints: `outputs/tradeloom-qlora/checkpoint-*` · Final adapter + tokenizer: `outputs/tradeloom-qlora/final_adapter/` · Used config copied beside it.
- **Resume:** `python scripts/train.py --resume-from-checkpoint outputs/tradeloom-qlora/checkpoint-XXX`
- **Evaluate:** `python scripts/evaluate.py` (all 246 test) or `--limit 50`; report at `outputs/evaluation_report.md` (JSON validity, schema validity, decision correctness, evidence consistency, unsupported regulatory claims, extraction field accuracy).

## Limitations carried from the dataset

Clean no-discrepancy *investigation* responses are intentionally absent (backend only
investigates existing findings; compliant behaviour is taught via extraction +
contradictory-evidence inconclusive cases). Confidence targets are cap-consistent with
the backend validator but not empirically calibrated. Full local GPU training was not run
when packaging this folder — validation/preparation/tokenization were executed and verified;
training itself is exercised by the notebook on Colab.
