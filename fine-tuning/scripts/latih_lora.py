#!/usr/bin/env python
"""Latih adapter LoRA/QLoRA bagasai dari Qwen3-8B.

Contoh:
    python scripts/latih_lora.py --dry-run
    python scripts/latih_lora.py --config configs/bagasai-lora.yaml

Skrip ini tidak memuat model saat --dry-run. Training 8B membutuhkan GPU.
"""
from __future__ import annotations

import argparse
import inspect
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

DEFAULTS = {
    "base_model": "Qwen/Qwen3-8B",
    "train_file": "output/dataset_train.jsonl",
    "eval_file": "output/dataset_val.jsonl",
    "output_dir": "output/bagasai-lora",
    "max_seq_length": 1536,
    "num_train_epochs": 3,
    "per_device_train_batch_size": 1,
    "gradient_accumulation_steps": 8,
    "learning_rate": 2.0e-4,
    "warmup_ratio": 0.03,
    "lr_scheduler_type": "cosine",
    "logging_steps": 5,
    "save_strategy": "epoch",
    "save_total_limit": 2,
    "load_in_4bit": True,
    "dtype": "auto",
    "lora_r": 16,
    "lora_alpha": 32,
    "lora_dropout": 0.05,
    "seed": 42,
}


def baca_yaml(path: Path) -> dict:
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise SystemExit(f"Config harus objek YAML: {path}")
    cfg = dict(DEFAULTS)
    cfg.update(data)
    return cfg


def resolve(value) -> Path:
    p = Path(str(value)).expanduser()
    if p.is_absolute():
        return p
    if p.exists():
        return p.resolve()
    return (BASE / p).resolve()


def hitung_baris(path: Path) -> int:
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def pilih_dtype(torch, cuda: bool, pilihan: str):
    """Pilih dtype training yang benar-benar didukung GPU.

    T4 (compute capability 7.5) melaporkan ``is_bf16_supported() == True``
    karena PyTorch bisa mengemulasikan bf16, tetapi kernel TRL memakai
    ``torch.addmm(..., out_dtype=torch.float32)`` yang baru didukung native
    pada sm_80+. Karena itu bf16 hanya dipakai bila capability >= 8.0.
    """
    pilihan = (pilihan or "auto").lower()
    if pilihan not in {"auto", "fp16", "bf16", "fp32"}:
        raise SystemExit(
            f"--dtype tidak dikenal: {pilihan}. Pilih auto, fp16, bf16, atau fp32."
        )
    if pilihan == "fp32":
        return torch.float32
    if not cuda:
        if pilihan in {"fp16", "bf16"}:
            print(f"[!] {pilihan} diminta tanpa CUDA; memakai float32.")
        return torch.float32

    major, minor = torch.cuda.get_device_capability()
    if pilihan == "bf16":
        if major < 8:
            raise SystemExit(
                f"bf16 tidak didukung GPU compute capability {major}.{minor}; "
                "butuh 8.0+. Gunakan --dtype fp16 atau auto."
            )
        return torch.bfloat16
    if pilihan == "fp16":
        return torch.float16
    if major >= 8 and torch.cuda.is_bf16_supported():
        return torch.bfloat16
    return torch.float16


def buat_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Latih adapter LoRA/QLoRA bagasai (Qwen3-8B).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--config", type=Path, default=BASE / "configs" / "bagasai-lora.yaml")
    p.add_argument("--base-model", default=None)
    p.add_argument("--train-file", type=Path, default=None)
    p.add_argument("--eval-file", type=Path, default=None)
    p.add_argument("--output-dir", type=Path, default=None)
    p.add_argument("--max-seq-length", type=int, default=None)
    p.add_argument("--max-steps", type=int, default=-1)
    p.add_argument("--epochs", type=float, default=None)
    p.add_argument("--batch-size", type=int, default=None)
    p.add_argument("--grad-accum", type=int, default=None)
    p.add_argument("--learning-rate", type=float, default=None)
    p.add_argument(
        "--dtype",
        choices=["auto", "fp16", "bf16", "fp32"],
        default=None,
        help="dtype training; auto memilih fp16 di T4/V100 dan bf16 di sm_80+",
    )
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--no-4bit", action="store_true", help="Matikan QLoRA 4-bit")
    p.add_argument(
        "--prequantized",
        action="store_true",
        help="Base model sudah bnb 4-bit (mis. repo unsloth)",
    )
    p.add_argument("--izinkan-cpu", action="store_true", help="Izinkan smoke test di CPU")
    p.add_argument("--resume", nargs="?", const=True, default=None)
    p.add_argument("--tanpa-eval", action="store_true", help="Lewati evaluasi akhir")
    p.add_argument("--dry-run", action="store_true", help="Tampilkan rencana, tanpa memuat model")
    return p


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    args = buat_parser().parse_args()
    config_path = resolve(args.config)
    if not config_path.is_file():
        raise SystemExit(f"Config tidak ditemukan: {config_path}")
    cfg = baca_yaml(config_path)

    if args.base_model:
        cfg["base_model"] = args.base_model
    if args.train_file:
        cfg["train_file"] = str(args.train_file)
    if args.eval_file:
        cfg["eval_file"] = str(args.eval_file)
    if args.output_dir:
        cfg["output_dir"] = str(args.output_dir)
    if args.max_seq_length is not None:
        cfg["max_seq_length"] = args.max_seq_length
    if args.epochs is not None:
        cfg["num_train_epochs"] = args.epochs
    if args.batch_size is not None:
        cfg["per_device_train_batch_size"] = args.batch_size
    if args.grad_accum is not None:
        cfg["gradient_accumulation_steps"] = args.grad_accum
    if args.learning_rate is not None:
        cfg["learning_rate"] = args.learning_rate
    if args.dtype is not None:
        cfg["dtype"] = args.dtype
    if args.seed is not None:
        cfg["seed"] = args.seed
    if args.no_4bit:
        cfg["load_in_4bit"] = False

    train_path = resolve(cfg["train_file"])
    eval_path = resolve(cfg["eval_file"])
    output_dir = resolve(cfg["output_dir"])
    if not train_path.is_file():
        raise SystemExit(f"Dataset train tidak ditemukan: {train_path}")
    if not eval_path.is_file():
        raise SystemExit(f"Dataset val tidak ditemukan: {eval_path}")

    if args.dry_run:
        print(f"[dry-run] config      : {config_path}")
        print(f"[dry-run] base_model  : {cfg['base_model']}")
        print(f"[dry-run] train       : {train_path} ({hitung_baris(train_path)} baris)")
        print(f"[dry-run] eval        : {eval_path} ({hitung_baris(eval_path)} baris)")
        print(f"[dry-run] output      : {output_dir}")
        print(f"[dry-run] max_length  : {cfg['max_seq_length']}")
        print(f"[dry-run] epochs      : {cfg['num_train_epochs']} (max_steps={args.max_steps})")
        print(f"[dry-run] 4bit        : {cfg['load_in_4bit']}")
        print(f"[dry-run] dtype       : {cfg['dtype']}")
        print(f"[dry-run] prequantized: {args.prequantized}")
        print("[dry-run] model tidak dimuat.")
        return 0

    return latih(cfg, args, train_path, eval_path, output_dir)


def latih(cfg: dict, args, train_path: Path, eval_path: Path, output_dir: Path) -> int:
    import torch
    import transformers
    from datasets import load_dataset
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        BitsAndBytesConfig,
        TrainingArguments,
    )
    from trl import SFTTrainer

    try:
        from trl import SFTConfig
    except ImportError:
        SFTConfig = None

    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    cuda = torch.cuda.is_available()
    if not cuda and not args.izinkan_cpu:
        raise SystemExit(
            "CUDA tidak aktif. Training 8B harus di GPU. "
            "Gunakan --izinkan-cpu hanya untuk smoke test model kecil."
        )
    if not cuda:
        print("[!] CPU: training model 8B tidak realistis; ini hanya smoke test.")

    use_4bit = bool(cfg["load_in_4bit"]) and (cuda or args.izinkan_cpu)
    if args.prequantized:
        use_4bit = True
    if cfg["load_in_4bit"] and not cuda:
        print("[!] QLoRA 4-bit CPU: eksperimental, sangat lambat, bisa OOM.")
    grad_ckpt = cuda or use_4bit
    if cuda:
        torch.backends.cuda.matmul.allow_tf32 = True
    dtype = pilih_dtype(torch, cuda, str(cfg.get("dtype", "auto")))
    if cuda:
        major, minor = torch.cuda.get_device_capability()
        print(
            f"[i] GPU {torch.cuda.get_device_name(0)} cc {major}.{minor} "
            f"-> dtype {str(dtype).replace('torch.', '')}"
        )

    max_seq_length = int(cfg["max_seq_length"])
    output_dir.mkdir(parents=True, exist_ok=True)

    tok = AutoTokenizer.from_pretrained(str(cfg["base_model"]), trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    tok.padding_side = "right"

    bnb = None
    if use_4bit:
        try:
            import bitsandbytes  # noqa: F401
        except ImportError as exc:
            raise SystemExit("bitsandbytes belum terpasang: pip install bitsandbytes") from exc
        if not args.prequantized:
            bnb = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=dtype,
                bnb_4bit_use_double_quant=True,
            )

    model_kwargs = {"trust_remote_code": True, "low_cpu_mem_usage": True}
    if int(transformers.__version__.split(".")[0]) >= 5:
        model_kwargs["dtype"] = dtype
    else:
        model_kwargs["torch_dtype"] = dtype
    if args.prequantized:
        model_kwargs["device_map"] = "auto" if cuda else "cpu"
    elif use_4bit:
        model_kwargs["quantization_config"] = bnb
        model_kwargs["device_map"] = "auto" if cuda else "cpu"
    elif cuda:
        model_kwargs["device_map"] = "auto"

    label = "prequantized 4bit" if args.prequantized else f"4bit={use_4bit}"
    print(f"[i] memuat {cfg['base_model']} ({label}) ...")
    model = AutoModelForCausalLM.from_pretrained(str(cfg["base_model"]), **model_kwargs)
    model.config.use_cache = False

    if use_4bit:
        try:
            model = prepare_model_for_kbit_training(
                model, use_gradient_checkpointing=grad_ckpt
            )
        except TypeError:
            model = prepare_model_for_kbit_training(model)
    elif hasattr(model, "enable_input_require_grads"):
        model.enable_input_require_grads()
    if grad_ckpt and hasattr(model, "gradient_checkpointing_enable"):
        model.gradient_checkpointing_enable()

    lora = LoraConfig(
        r=int(cfg["lora_r"]),
        lora_alpha=int(cfg["lora_alpha"]),
        lora_dropout=float(cfg["lora_dropout"]),
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=[
            "q_proj", "k_proj", "v_proj", "o_proj",
            "gate_proj", "up_proj", "down_proj",
        ],
    )
    model = get_peft_model(model, lora)

    # PEFT membuat adapter mengikuti dtype checkpoint (Qwen3 = bf16), bukan
    # dtype compute fp16. Di T4, GradScaler fp16 tidak bisa meng-unscale grad
    # bf16 ("_amp_foreach_non_finite_check_and_unscale_cuda" not implemented).
    # Paksa semua parameter trainable ke fp32; bobot dasar tetap 4-bit.
    for _, param in model.named_parameters():
        if param.requires_grad and param.dtype != torch.float32:
            param.data = param.data.to(torch.float32)

    from collections import Counter

    dtypes_trainable = Counter(
        str(param.dtype) for param in model.parameters() if param.requires_grad
    )
    print(f"[i] dtype parameter trainable: {dict(dtypes_trainable)}")
    model.print_trainable_parameters()

    def _format(example: dict) -> dict:
        kwargs = {"tokenize": False, "add_generation_prompt": False}
        if example.get("tools"):
            kwargs["tools"] = example["tools"]
        try:
            text = tok.apply_chat_template(
                example["messages"], enable_thinking=False, **kwargs
            )
        except TypeError:
            text = tok.apply_chat_template(example["messages"], **kwargs)
        return {"text": text}

    train_ds = load_dataset("json", data_files=str(train_path), split="train")
    val_ds = load_dataset("json", data_files=str(eval_path), split="train")
    train_ds = train_ds.map(
        _format, remove_columns=train_ds.column_names, desc="format train"
    )
    val_ds = val_ds.map(
        _format, remove_columns=val_ds.column_names, desc="format val"
    )
    print(f"[i] train={len(train_ds)} val={len(val_ds)} max_seq_length={max_seq_length}")

    batch = int(cfg["per_device_train_batch_size"])
    accum = int(cfg["gradient_accumulation_steps"])
    steps_per_epoch = max(1, (len(train_ds) + batch * accum - 1) // (batch * accum))
    if int(args.max_steps) > 0:
        total_steps = int(args.max_steps)
    else:
        total_steps = max(1, int(steps_per_epoch * float(cfg["num_train_epochs"])))
    warmup_steps = max(1, int(total_steps * float(cfg["warmup_ratio"])))

    common = dict(
        output_dir=str(output_dir),
        num_train_epochs=float(cfg["num_train_epochs"]),
        max_steps=int(args.max_steps),
        per_device_train_batch_size=batch,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=accum,
        learning_rate=float(cfg["learning_rate"]),
        lr_scheduler_type=str(cfg["lr_scheduler_type"]),
        logging_steps=int(cfg["logging_steps"]),
        logging_first_step=True,
        save_strategy=str(cfg["save_strategy"]),
        save_total_limit=int(cfg["save_total_limit"]),
        seed=int(cfg["seed"]),
        data_seed=int(cfg["seed"]),
        report_to="none",
        remove_unused_columns=False,
        gradient_checkpointing=grad_ckpt,
        optim="paged_adamw_8bit" if (use_4bit and cuda) else "adamw_torch",
        fp16=(cuda and dtype == torch.float16),
        bf16=(cuda and dtype == torch.bfloat16),
        dataloader_pin_memory=cuda,
    )

    if SFTConfig is None:
        common["warmup_ratio"] = float(cfg["warmup_ratio"])
        training_args = TrainingArguments(**common)
    else:
        common["warmup_steps"] = warmup_steps
        training_args = None
        for extra in (
            {"dataset_text_field": "text", "max_length": max_seq_length},
            {"dataset_text_field": "text", "max_seq_length": max_seq_length},
            {"dataset_text_field": "text"},
            {},
        ):
            try:
                training_args = SFTConfig(**common, **extra)
                break
            except TypeError:
                continue
        if training_args is None:
            raise SystemExit("Gagal membuat SFTConfig; periksa versi trl.")

    trainer_kwargs = dict(
        model=model,
        args=training_args,
        train_dataset=train_ds,
        eval_dataset=val_ds,
    )
    if SFTConfig is None:
        trainer_kwargs["dataset_text_field"] = "text"
        trainer_kwargs["max_seq_length"] = max_seq_length
    else:
        if not hasattr(training_args, "dataset_text_field"):
            trainer_kwargs["dataset_text_field"] = "text"
        if not hasattr(training_args, "max_length") and not hasattr(
            training_args, "max_seq_length"
        ):
            trainer_kwargs["max_seq_length"] = max_seq_length

    params = inspect.signature(SFTTrainer.__init__).parameters
    if "processing_class" in params:
        trainer_kwargs["processing_class"] = tok
    elif "tokenizer" in params:
        trainer_kwargs["tokenizer"] = tok
    if not any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        trainer_kwargs = {k: v for k, v in trainer_kwargs.items() if k in params}

    class SFTTrainerFP32(SFTTrainer):
        """SFTTrainer yang mengembalikan adapter QLoRA ke fp32.

        TRL 1.17+ sengaja mengubah adapter QLoRA ke bf16 di __init__. Di T4
        (AMP fp16) gradien bf16 tidak bisa di-unscale GradScaler. Cast ulang
        setelah super().__init__(); optimizer baru dibuat saat train().
        """

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            jumlah = 0
            for _, param in self.model.named_parameters():
                if param.requires_grad and param.dtype != torch.float32:
                    param.data = param.data.to(torch.float32)
                    jumlah += 1
            if jumlah:
                print(f"[i] {jumlah} param adapter dikembalikan ke float32")

    trainer = None
    for _ in range(4):
        try:
            trainer = SFTTrainerFP32(**trainer_kwargs)
            break
        except TypeError:
            for key in ("max_seq_length", "dataset_text_field", "processing_class", "tokenizer"):
                if key in trainer_kwargs:
                    trainer_kwargs.pop(key)
                    break
            else:
                raise
    if trainer is None:
        raise SystemExit("Gagal membuat SFTTrainer; periksa versi trl.")

    print("[i] mulai training ...")
    trainer.train(resume_from_checkpoint=args.resume)
    trainer.save_model(str(output_dir))
    tok.save_pretrained(str(output_dir))
    print(f"[OK] adapter disimpan: {output_dir}")

    if not args.tanpa_eval:
        try:
            metrics = trainer.evaluate()
            print(f"[i] eval: {metrics}")
        except Exception as exc:  # noqa: BLE001
            print(f"[!] evaluasi gagal: {exc}")

    print("[OK] training selesai. Langkah berikutnya:")
    print(
        "  python scripts/gabung_lora.py "
        f"--base-model {cfg['base_model']} --adapter {output_dir} "
        f"--output {output_dir.parent / 'bagasai-merged'}"
    )
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
