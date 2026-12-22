"""Train TradeLoom QLoRA adapter with Unsloth on the prepared SFT data.

Run prepare_training.py first (or let this script prepare automatically).
No weights are downloaded until this script runs on a GPU machine (Colab).
Assistant-only loss: enabled only if the installed TRL SFTTrainer supports
the argument (runtime-inspected and logged); otherwise training proceeds
with full-sequence loss and a loud warning -- never silently claimed.
"""
import argparse, inspect, json, shutil, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_config, package_root  # noqa: E402

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--resume-from-checkpoint", default=None, help="checkpoint dir to resume from (overrides config)")
    args = ap.parse_args()
    root = package_root()
    cfg = load_config(args.config or root / "config.yaml")
    prepared_dir = root / cfg["paths"]["prepared_dir"]
    if not (prepared_dir / "train.jsonl").exists() or not (prepared_dir / "validation.jsonl").exists():
        print("Prepared data not found -- running prepare_training.py first...")
        import prepare_training
        sys.argv = [sys.argv[0], "--config", str(args.config or root / "config.yaml")]
        prepare_training.main()

    import torch
    from datasets import load_dataset
    from unsloth import FastLanguageModel
    from trl import SFTTrainer
    from transformers import TrainingArguments

    mcfg, lcfg, tcfg = cfg["model"], cfg["lora"], cfg["training"]
    outdir = root / cfg["paths"]["output_dir"]
    print(f"GPU: {torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NONE -- training requires CUDA'}")
    if not torch.cuda.is_available():
        raise SystemExit("CUDA not available. Run this on Google Colab (T4) or a local NVIDIA GPU.")

    print(f"Loading base model {mcfg['model_id']} (4-bit: {mcfg['load_in_4bit']})...")
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=mcfg["model_id"],
        max_seq_length=int(mcfg["max_seq_length"]),
        load_in_4bit=bool(mcfg["load_in_4bit"]),
        dtype=None,
    )
    model.config.use_cache = False
    model = FastLanguageModel.get_peft_model(
        model,
        r=int(lcfg["r"]),
        target_modules=list(lcfg["target_modules"]),
        lora_alpha=int(lcfg["alpha"]),
        lora_dropout=float(lcfg["dropout"]),
        bias=lcfg.get("bias", "none"),
        use_gradient_checkpointing=lcfg.get("use_gradient_checkpointing", "unsloth"),
        random_state=int(tcfg["seed"]),
    )
    print("Gradient checkpointing: enabled via Unsloth get_peft_model(use_gradient_checkpointing='unsloth')")

    train_ds = load_dataset("json", data_files=str(prepared_dir / "train.jsonl"), split="train")
    val_ds = load_dataset("json", data_files=str(prepared_dir / "validation.jsonl"), split="train")
    print(f"train={len(train_ds)} validation={len(val_ds)} (test split is never loaded here)")

    targs = TrainingArguments(
        output_dir=str(outdir),
        per_device_train_batch_size=int(tcfg["per_device_train_batch_size"]),
        gradient_accumulation_steps=int(tcfg["gradient_accumulation_steps"]),
        num_train_epochs=float(tcfg["num_train_epochs"]),
        learning_rate=float(tcfg["learning_rate"]),
        lr_scheduler_type=tcfg["lr_scheduler_type"],
        warmup_ratio=float(tcfg["warmup_ratio"]),
        weight_decay=float(tcfg["weight_decay"]),
        optim=tcfg.get("optim", "adamw_torch"),
        max_grad_norm=float(tcfg.get("max_grad_norm", 1.0)),
        fp16=bool(tcfg.get("fp16", True)),
        bf16=bool(tcfg.get("bf16", False)),
        logging_steps=int(tcfg["logging_steps"]),
        eval_strategy=tcfg["eval_strategy"],
        eval_steps=int(tcfg["eval_steps"]),
        save_strategy=tcfg["save_strategy"],
        save_steps=int(tcfg["save_steps"]),
        save_total_limit=int(tcfg["save_total_limit"]),
        load_best_model_at_end=True,
        metric_for_best_model=tcfg.get("metric_for_best_model", "eval_loss"),
        report_to=[],
        seed=int(tcfg["seed"]),
        data_seed=int(tcfg["data_seed"]),
        remove_unused_columns=False,
    )
    sig = inspect.signature(SFTTrainer.__init__)
    kwargs = {"model": model, "train_dataset": train_ds, "eval_dataset": val_ds,
              "max_seq_length": int(mcfg["max_seq_length"]), "packing": bool(tcfg.get("packing", False)),
              "args": targs}
    if "processing_class" in sig.parameters:
        kwargs["processing_class"] = tokenizer
    else:
        kwargs["tokenizer"] = tokenizer
    if tcfg.get("assistant_only_loss"):
        if "assistant_only_loss" in sig.parameters:
            kwargs["assistant_only_loss"] = True
            print("assistant_only_loss: ENABLED (SFTTrainer argument present in installed TRL)")
        else:
            print("WARNING: assistant_only_loss requested in config but installed SFTTrainer does not support it -- "
                  "falling back to full-sequence loss. Do not report response-only training for this run.")
    trainer = SFTTrainer(**kwargs)
    resume = args.resume_from_checkpoint or tcfg.get("resume_from_checkpoint")
    trainer.train(resume_from_checkpoint=resume)
    final_dir = root / cfg["paths"]["final_adapter_dir"]
    model.save_pretrained(str(final_dir))
    tokenizer.save_pretrained(str(final_dir))
    shutil.copyfile(root / "config.yaml", final_dir.parent / "used_config.yaml")
    print(f"Saved LoRA adapter + tokenizer to {final_dir}")
    print("Next step: python scripts/evaluate.py")

if __name__ == "__main__":
    main()
