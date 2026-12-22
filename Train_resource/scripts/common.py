"""Shared helpers for TradeLoom training scripts (config loading, paths)."""
import re
from pathlib import Path

def package_root():
    return Path(__file__).resolve().parent.parent

def load_config(path):
    path = Path(path)
    try:
        import yaml
        with open(path, encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except ImportError:
        # Minimal fallback: parse the scalar keys this package uses.
        # (Colab/notebook installs pyyaml; this only covers offline smoke tests.)
        text = path.read_text(encoding="utf-8")
        def grab(key, cast=str):
            m = re.search(rf"^\s*{re.escape(key)}:\s*(.+?)\s*$", text, re.M)
            if not m: raise KeyError(f"config key {key} not found and pyyaml unavailable")
            v = m.group(1).strip().strip('"')
            return cast(v) if cast is not str else v
        return {
            "model": {"model_id": grab("model_id"), "max_seq_length": grab("max_seq_length", int),
                      "load_in_4bit": grab("load_in_4bit") == "true",
                      "bnb_4bit_quant_type": grab("bnb_4bit_quant_type"),
                      "bnb_4bit_use_double_quant": grab("bnb_4bit_use_double_quant") == "true"},
            "lora": {"r": grab("r", int), "alpha": grab("alpha", int), "dropout": float(grab("dropout")),
                     "bias": grab("bias"), "target_modules": ["q_proj","k_proj","v_proj","o_proj","gate_proj","up_proj","down_proj"],
                     "use_gradient_checkpointing": grab("use_gradient_checkpointing")},
            "training": {
                "learning_rate": float(grab("learning_rate")), "num_train_epochs": grab("num_train_epochs", int),
                "per_device_train_batch_size": grab("per_device_train_batch_size", int),
                "gradient_accumulation_steps": grab("gradient_accumulation_steps", int),
                "warmup_ratio": float(grab("warmup_ratio")), "weight_decay": float(grab("weight_decay")),
                "lr_scheduler_type": grab("lr_scheduler_type"), "optim": grab("optim"),
                "logging_steps": grab("logging_steps", int), "eval_strategy": grab("eval_strategy"),
                "eval_steps": grab("eval_steps", int), "save_strategy": grab("save_strategy"),
                "save_steps": grab("save_steps", int), "save_total_limit": grab("save_total_limit", int),
                "seed": grab("seed", int), "assistant_only_loss": grab("assistant_only_loss") == "true",
                "packing": grab("packing") == "true", "resume_from_checkpoint": None,
            },
            "paths": {"dataset_dir": grab("dataset_dir"), "prepared_dir": grab("prepared_dir"),
                      "output_dir": grab("output_dir"), "final_adapter_dir": grab("final_adapter_dir")},
        }
