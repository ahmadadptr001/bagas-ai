#!/usr/bin/env python
"""Ekspor model bagasai hasil merge ke GGUF dan kuantisasi.

Butuh llama.cpp yang sudah dibangun. Contoh:
    python scripts/ekspor_gguf.py --dry-run
    python scripts/ekspor_gguf.py --merged output/bagasai-merged --llama-cpp ../llama.cpp
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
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
        description="Konversi model merged bagasai ke GGUF lalu kuantisasi.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--merged", type=Path, default=BASE / "output" / "bagasai-merged")
    p.add_argument("--llama-cpp", type=Path, default=BASE.parent / "llama.cpp")
    p.add_argument("--f16-out", type=Path, default=BASE / "output" / "bagasai-f16.gguf")
    p.add_argument("--quant", default="Q4_K_M", help="Tipe kuantisasi llama-quantize")
    p.add_argument("--quant-out", type=Path, default=BASE / "output" / "bagasai-Q4_K_M.gguf")
    p.add_argument("--skip-convert", action="store_true", help="Pakai --f16-out yang sudah ada")
    p.add_argument("--skip-quantize", action="store_true", help="Hanya konversi ke f16")
    p.add_argument("--dry-run", action="store_true", help="Tampilkan perintah, tanpa menjalankan")
    return p


def cari_convert(llama_cpp: Path) -> Path | None:
    for name in ("convert_hf_to_gguf.py", "convert-hf-to-gguf.py"):
        p = llama_cpp / name
        if p.is_file():
            return p
    return None


def cari_quantize(llama_cpp: Path) -> Path | None:
    kandidat = [
        llama_cpp / "build" / "bin" / "llama-quantize",
        llama_cpp / "build" / "bin" / "llama-quantize.exe",
        llama_cpp / "build" / "bin" / "Release" / "llama-quantize.exe",
        llama_cpp / "llama-quantize",
        llama_cpp / "llama-quantize.exe",
    ]
    for p in kandidat:
        if p.is_file():
            return p
    found = shutil.which("llama-quantize")
    return Path(found) if found else None


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    args = buat_parser().parse_args()
    merged = resolve(args.merged)
    llama_cpp = resolve(args.llama_cpp)
    f16_out = resolve(args.f16_out)
    quant_out = resolve(args.quant_out)
    convert = cari_convert(llama_cpp)
    quantize = cari_quantize(llama_cpp)

    convert_cmd = []
    if not args.skip_convert:
        convert_cmd = [
            sys.executable,
            str(convert) if convert else "<llama.cpp>/convert_hf_to_gguf.py",
            str(merged),
            "--outfile",
            str(f16_out),
            "--outtype",
            "f16",
        ]
    quant_cmd = []
    if not args.skip_quantize:
        quant_cmd = [
            str(quantize) if quantize else "<llama.cpp>/llama-quantize",
            str(f16_out),
            str(quant_out),
            args.quant,
        ]

    if args.dry_run:
        print(f"[dry-run] merged     : {merged}")
        print(f"[dry-run] llama.cpp  : {llama_cpp}")
        print(f"[dry-run] convert    : {convert or 'BELUM ADA'}")
        print(f"[dry-run] quantize   : {quantize or 'BELUM ADA'}")
        print(f"[dry-run] f16 output : {f16_out}")
        print(f"[dry-run] quant out  : {quant_out} ({args.quant})")
        if convert_cmd:
            print("[dry-run] " + " ".join(convert_cmd))
        if quant_cmd:
            print("[dry-run] " + " ".join(quant_cmd))
        return 0

    if not args.skip_convert:
        if not merged.is_dir():
            raise SystemExit(f"Model merged tidak ditemukan: {merged}")
        if convert is None:
            raise SystemExit(f"convert_hf_to_gguf.py tidak ada di {llama_cpp}")
        print("[i] konversi HF -> GGUF f16 ...")
        subprocess.run(convert_cmd, check=True)
        print(f"[OK] {f16_out}")
    elif not f16_out.is_file():
        raise SystemExit(f"--skip-convert dipakai, tetapi {f16_out} tidak ada.")

    if not args.skip_quantize:
        if quantize is None:
            raise SystemExit(
                "llama-quantize tidak ditemukan. Build llama.cpp dulu atau tambahkan ke PATH."
            )
        print(f"[i] kuantisasi {args.quant} ...")
        subprocess.run(quant_cmd, check=True)
        print(f"[OK] GGUF final: {quant_out}")
    else:
        print("[OK] konversi selesai tanpa kuantisasi.")

    print("Langkah berikutnya: scripts/buat_ollama.py --gguf <file.gguf> --jalankan")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
