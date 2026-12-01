#!/usr/bin/env python
"""Gabungkan adapter LoRA bagasai ke base model, lalu simpan model penuh.

Jalankan di mesin dengan RAM besar (Kaggle CPU 30 GB / Colab high-RAM).
Di laptop 14,8 GB proses ini tidak realistis.

Contoh:
    python scripts/gabung_lora.py --dry-run
    python scripts/gabung_lora.py --adapter output/bagasai-lora --output output/bagasai-merged
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def resolve(value) -> Path:
    p = Path(str(value)).expanduser()
    if p.is_absolute():
        return p
    if p.exists():
        return p.resolve()
    return (BASE / p).resolve()


def buat_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Merge adapter LoRA bagasai ke Qwen3-8B.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--base-model", default="Qwen/Qwen3-8B")
    p.add_argument("--adapter", type=Path, default=BASE / "output" / "bagasai-lora")
    p.add_argument("--output", type=Path, default=BASE / "output" / "bagasai-merged")
    p.add_argument("--dtype", choices=["float16", "bfloat16", "float32"], default="float16")
    p.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    p.add_argument("--max-shard-size", default="5GB")
    p.add_argument("--force", action="store_true", help="Lewati cek RAM minimum")
    p.add_argument("--dry-run", action="store_true", help="Tampilkan rencana, tanpa memuat model")
    return p


def cek_ram(min_gb: float = 24.0) -> float | None:
    try:
        import psutil
    except ImportError:
        return None
    return psutil.virtual_memory().available / (1024**3)


def peringatkan_torchao() -> None:
    """Beri tahu bila torchao lama terpasang dan akan membuat PEFT gagal.

    PEFT 0.20 memanggil ``is_torchao_available()`` saat memasang adapter dan
    melempar ImportError bila versi torchao < 0.16, meskipun proyek ini tidak
    memakai torchao (kuantisasi memakai bitsandbytes). Image Kaggle membawa
    torchao 0.10, jadi beri petunjuk yang jelas sebelum traceback muncul.
    """
    try:
        from importlib.metadata import PackageNotFoundError, version
    except ImportError:
        return
    try:
        versi = version("torchao")
    except PackageNotFoundError:
        return
    try:
        mayor, minor = (int(bagian) for bagian in versi.split(".")[:2])
    except ValueError:
        return
    if (mayor, minor) < (0, 16):
        print(
            f"[!] torchao {versi} terpasang dan tidak dipakai proyek ini. "
            "PEFT 0.20+ akan gagal memuat adapter."
        )
        print("    Jalankan: pip uninstall -y torchao, lalu ulangi merge.")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    args = buat_parser().parse_args()
    adapter = resolve(args.adapter)
    output = resolve(args.output)
    ada_adapter = (adapter / "adapter_config.json").is_file() and (
        (adapter / "adapter_model.safetensors").is_file()
        or (adapter / "adapter_model.bin").is_file()
    )

    if args.dry_run:
        print(f"[dry-run] base_model : {args.base_model}")
        print(f"[dry-run] adapter    : {adapter} ({'ada' if ada_adapter else 'BELUM ADA'})")
        print(f"[dry-run] output     : {output}")
        print(f"[dry-run] dtype      : {args.dtype}")
        print(f"[dry-run] device     : {args.device}")
        ram = cek_ram()
        if ram is not None:
            print(f"[dry-run] RAM tersedia: {ram:.1f} GB")
        print("[dry-run] model tidak dimuat.")
        return 0

    if not ada_adapter:
        raise SystemExit(f"Adapter LoRA tidak lengkap di: {adapter}")

    peringatkan_torchao()

    import torch
    import transformers
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = args.device
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cuda" and not torch.cuda.is_available():
        raise SystemExit("CUDA tidak aktif; pakai --device cpu.")

    if device == "cpu" and not args.force:
        ram = cek_ram()
        if ram is not None and ram < 24.0:
            raise SystemExit(
                f"RAM tersedia {ram:.1f} GB; merge 8B butuh >=24 GB. "
                "Jalankan di Kaggle CPU 30 GB atau pakai --force bila yakin."
            )

    dtype = {
        "float16": torch.float16,
        "bfloat16": torch.bfloat16,
        "float32": torch.float32,
    }[args.dtype]

    model_kwargs = {
        "trust_remote_code": True,
        "low_cpu_mem_usage": True,
        "device_map": "auto" if device == "cuda" else "cpu",
    }
    if int(transformers.__version__.split(".")[0]) >= 5:
        model_kwargs["dtype"] = dtype
    else:
        model_kwargs["torch_dtype"] = dtype

    print(f"[i] memuat base model {args.base_model} di {device} ({args.dtype}) ...")
    model = AutoModelForCausalLM.from_pretrained(args.base_model, **model_kwargs)
    print(f"[i] memuat adapter {adapter} ...")
    model = PeftModel.from_pretrained(model, str(adapter))
    print("[i] merge adapter ...")
    model = model.merge_and_unload()
    model.config.use_cache = True

    output.mkdir(parents=True, exist_ok=True)
    print(f"[i] menyimpan model ke {output} ...")
    model.save_pretrained(
        str(output), safe_serialization=True, max_shard_size=args.max_shard_size
    )
    AutoTokenizer.from_pretrained(
        args.base_model, trust_remote_code=True
    ).save_pretrained(str(output))

    print(f"[OK] model merged: {output}")
    print("Langkah berikutnya: ekspor ke GGUF dengan scripts/ekspor_gguf.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
