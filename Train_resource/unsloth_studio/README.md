# TradeLoom — Unsloth Studio (GUI) Training Guide

GUI-first workflow using the **official** Unsloth Studio Colab notebook. Everything needed is in this folder; the terminal-based package in `../` is unchanged and remains the fallback.

## What is in this folder

| File | Use |
|---|---|
| `dataset/tradeloom_train_messages.jsonl` | **Upload to Studio as Training Dataset** (1,987 rows, messages-only ChatML) |
| `dataset/tradeloom_validation_messages.jsonl` | **Upload to Studio as Evaluation Dataset** (249 rows) |
| `dataset/DO_NOT_UPLOAD_test_messages.jsonl` | ⛔ **Never upload to Studio** (246 rows). Held out for `../scripts/evaluate.py` only |
| `studio_settings.yaml` | Reference mapping of `../config.yaml` to Studio GUI fields (GUI is source of truth) |

## Can Studio import the dataset directly? — Yes, with one condition

Official Studio docs (verified against unsloth.ai/docs/new/studio): Local upload accepts
JSONL/JSON/CSV/Parquet with formats `auto`, `alpaca`, `chatml` (OpenAI-style `messages`
array), `sharegpt`. Our full dataset envelope (`expected_input`, `quality`, …) is **not**
a supported training format, but the messages-only exports here are exactly ChatML:
one `{"messages":[{system},{user},{assistant}]}` object per line, roles/content only.
After upload, Studio auto-detects `chatml`/`messages` — still select **chatml explicitly**
in the format selector rather than trusting auto-detection, then check **View dataset**
(1,987 rows) and **Preview tokens** (see Step 8).

## Capability audit vs. the script workflow (`../scripts/train.py`)

| Feature | Script (`train.py`) | Studio GUI |
|---|---|---|
| 4-bit QLoRA, LoRA r16/α32/dropout, all-linear targets | ✅ | ✅ (QLoRA pill; Rank/Alpha sliders; targets all on by default) |
| Context length 3072 | ✅ | ✅ field exists (default 2048 — **must change**, see Step 7) |
| Epochs/batch/accum/LR/wd/warmup/scheduler/seed | ✅ | ✅ fields exist (defaults differ — table in Step 7) |
| Gradient checkpointing (`unsloth`) | ✅ | ✅ default |
| Assistant-only loss | runtime-inspected, may fall back | ✅ **Train on Completions** toggle — set ON and *verify in Preview tokens* (sources disagree on its default; official docs list default `false`, hands-on reports show assistant masking on — trust the preview, not the default) |
| Eval loss chart / eval steps | ✅ | ✅ only with an eval dataset set (else Studio auto-splits train data — do not allow that) |
| Save checkpoints | ✅ every 100 steps | ✅ Save Steps field; Stop & Save button |
| Best-checkpoint auto-selection (`load_best_model_at_end`) | ✅ | ⚠️ **Not equivalent** — pick the best run/checkpoint manually from History by eval loss |
| Custom metrics (schema validity, decision accuracy, evidence/regulatory checks) | ✅ `evaluate.py` | ❌ eval loss only — run `../scripts/evaluate.py` afterwards for test metrics |
| Resume from checkpoint in GUI | ✅ CLI flag | ⚠️ Stop & Save preserves checkpoints; GUI resume is not documented as equivalent — treat resume as script-workflow only |
| Optimizer | adamw_torch | AdamW 8-bit default (acceptable, lower VRAM) |
| YAML config import | n/a | ⚠️ Studio's own YAML schema (training/lora/logging sections) ≠ `../config.yaml`; use GUI fields, then Save YAML from Studio |

## Step-by-step (Google Colab + official Studio notebook)

### 1. Open the official notebook and select T4
Open **https://colab.research.google.com/github/unslothai/unsloth/blob/main/studio/Unsloth_Studio_Colab.ipynb**
→ Runtime → Change runtime type → **T4 GPU** → Save. (Verified notebook source: it clones
`unslothai/unsloth`, runs `./studio/setup.sh --local`, then `colab.start()` auto-opens a
**Cloudflare link** and prints admin login credentials.)

### 2. Run setup and open the GUI
Runtime → Run all (or run the setup cell, then the `from colab import start; start()` cell).
Open the **Cloudflare URL** printed above the ready card (in-cell iframe often stays blank;
`start(cloudflare=False)` is the fallback). Log in with the printed admin credentials.
Keep this Colab tab active — Colab may reclaim idle GPU sessions.

### 3. Mount Google Drive (for persistence — one small code cell)
Add a code cell at the top of your copy of the notebook (or any cell) and run:
```python
from google.colab import drive
drive.mount('/content/drive')
```
Outputs must end up under `/content/drive/MyDrive/TradeLoom/` — the Colab VM filesystem is wiped when the session ends.

### 4. Go to Train in Studio
Left sidebar → **Train** (Configure tab). Four cards: Model, Dataset, Parameters, Configuration.

### 5. Model card
Type **Text** · Method **QLoRA** · search/type the exact model id **`Qwen/Qwen2.5-3B-Instruct`**
(public, ungated — no HF token needed). Select it; Studio pre-fills defaults which Step 7 overrides.
Never select a GGUF variant (inference-only, excluded from training).

### 6. Dataset card
Local tab → upload **`tradeloom_train_messages.jsonl`** (from your computer, via the Cloudflare UI) →
format **chatml** → confirm column `messages`, **1,987 rows** (View dataset).
Then set the **Evaluation Dataset** to **`tradeloom_validation_messages.jsonl`** (249 rows, chatml).
⛔ Do **not** upload `DO_NOT_UPLOAD_test_messages.jsonl` anywhere in Studio.
If you skip the eval dataset, Studio splits train data for eval — for this project always set it explicitly.

### 7. Parameters card — set exactly these (defaults differ!)

| Field | Set to | Why |
|---|---|---|
| Context Length | **3072** (if only powers of two offered, 4096) | Measured max 2,783 tokens; default 2048 would truncate 523 train rows |
| Learning Rate | **1e-4** | Studio default 2e-4 |
| Epochs | 3 | (~372 steps at effective batch 16) |
| Batch Size × Grad Accumulation | **2 × 8** | Matches script config; defaults are 4×8 |
| Weight Decay | 0.01 | (same as default) |
| LR Scheduler | **cosine** | Default is linear |
| Warmup Steps | **11** | ≈3% of ~372 steps (default 5 is also acceptable) |
| Optimizer | AdamW 8-bit (default) is fine | Script used adamw_torch; 8-bit saves VRAM on T4 |
| Rank / Alpha / Dropout | **16 / 32 / 0.05** | Defaults already match |
| Target Modules | all on (q,k,v,o,gate,up,down) | Defaults already match |
| Gradient Checkpointing | unsloth | Default |
| Packing | **false** | Never pack audit conversations together |
| **Train on Completions** | **ON** | Assistant-only loss (see Step 8 verification) |
| Eval Steps | **100** | Requires eval dataset from Step 6, else inline validation error |
| Save Steps | **100** | Checkpoint retention per History/log; keep total limit small |
| Random Seed | 3407 | Matches script config |

### 8. Verify before training (do not skip)
- **View dataset**: row count 1,987; spot-check a system/user/assistant row renders correctly.
- **Preview tokens**: assistant JSON tokens must be the trained/highlighted ones and
  system+user masked. If everything is highlighted → Train on Completions is wrong/off;
  if nothing is → format/mapping is wrong. Fix before starting.
- Save the config: **Save** button (Studio YAML) → store it in Drive next to the outputs.

### 9. Start training
Click **Start Training** (stays disabled until model+dataset are valid). First minutes may show
0% GPU while compiling — normal. Monitor train loss, eval loss, LR, VRAM in the live view.
Use **Stop & Save** (not Cancel) if you must interrupt.

### 10. Save adapter + evaluation outputs to Drive
1. In Studio, open **History/Export** for the finished run; export the LoRA adapter from the Export page.
2. In a Colab code cell, locate and copy the run artifacts to Drive:
```python
!find ~/.unsloth /content/unsloth -name adapter_model.safetensors -mmin -300 2>/dev/null
!mkdir -p /content/drive/MyDrive/TradeLoom/outputs
!cp -r <adapter_dir_from_find_output> /content/drive/MyDrive/TradeLoom/outputs/final_adapter
```
3. Also copy the saved Studio YAML config and note eval-loss curve screenshots/values into the same Drive folder.

### 11. Test-split evaluation (outside Studio)
Studio has no equivalent of `../scripts/evaluate.py` (schema/decision/evidence/regulatory metrics).
After training, run that script against `dataset/tradeloom_test.jsonl` (the quarantined test file here)
in the terminal workflow, or sanity-check samples manually in Studio Chat — eval loss alone is not a readiness gate.

## Unsupported / dropped features — explicit list
- Best-checkpoint auto-selection by eval loss → manual selection from History only.
- Custom evaluation metrics in-GUI → script-only (`evaluate.py`).
- GUI resume-from-checkpoint → script flag only (`train.py --resume-from-checkpoint`).
- Importing `../config.yaml` verbatim → Studio YAML schema differs; GUI fields above are authoritative.
- Test-set evaluation inside Studio → intentionally absent (test must stay held out).

## Regenerating these exports
They are the `messages`-only projections of `../dataset/tradeloom_{train,validation,test}.jsonl`
(train 1,987 · validation 249 · test 246), identical in content to `../outputs/prepared/`.
Regenerate anytime with `python ../scripts/prepare_training.py` (train/validation) — originals in `../dataset/` are never modified.
