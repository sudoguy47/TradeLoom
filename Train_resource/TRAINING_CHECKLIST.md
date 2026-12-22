# TradeLoom Training Checklist

## Pre-training
- [ ] Colab runtime = T4 GPU (16GB); `torch.cuda.is_available()` True; VRAM printed.
- [ ] `Train_resource/` uploaded intact (dataset/, scripts/, config.yaml, notebook).
- [ ] `python scripts/validate_training_data.py` exits 0 (counts 1987/249/246, no leakage markers, no split overlap).
- [ ] `python scripts/prepare_training.py` run; `outputs/prepared/token_length_report.json` shows max ≤ 3072 (0 truncated).
- [ ] `config.yaml` reviewed: model_id, epochs, lr, batch/accumulation match T4 plan.
- [ ] Notebook cells run in order on a fresh runtime (install cell completes without dependency conflicts).
- [ ] Disk space: model download (~6 GB full repo; ~2 GB quantized load) + checkpoints fit Colab/Drive quota.

## During training
- [ ] Log shows `assistant_only_loss: ENABLED` — or the WARNING fallback is understood and accepted for this run.
- [ ] Train loss decreasing; `eval_loss` printed every 100 steps, not diverging.
- [ ] No OOM; if OOM, batch 2→1 and grad-accum 8→16 in config.yaml, then resume.
- [ ] Checkpoints appear under `outputs/tradeloom-qlora/checkpoint-*`.

## Post-training
- [ ] `final_adapter/` contains adapter weights + tokenizer files (+ `used_config.yaml`).
- [ ] `python scripts/evaluate.py --limit 50` reviewed: JSON validity, schema validity, decision correctness, evidence consistency, unsupported-regulatory count, extraction field accuracy.
- [ ] Spot-check 5 raw generations (2 investigation conclusive, 1 inconclusive, 1 extraction, 1 OCR) for strict JSON, no fences, no invented evidence/articles.
- [ ] Full test evaluation (`--limit 0`) run before any merge/export decision.
- [ ] Adapter zip downloaded from Colab; dataset + config version recorded with the artifact.
- [ ] Do NOT fine-tune further on the test split; it remains the held-out measure.

## Known limitations (accepted, documented in dataset_schema.md)
- No clean no-discrepancy investigation outputs (backend contract: investigation requires a finding).
- Confidence targets are validator-cap-consistent, not empirically calibrated.
- Regulatory grounding is bounded to the backend's 34-chunk corpus excerpts.
- Backend consumer quirks (OCR-digit grounding, nested-list flattening) may under-consume some fields at inference.
