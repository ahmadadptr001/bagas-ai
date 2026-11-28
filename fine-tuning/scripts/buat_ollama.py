#!/usr/bin/env python
"""Buat model Ollama bernama bagasai dari GGUF hasil ekspor.

Contoh:
    python scripts/buat_ollama.py --dry-run
    python scripts/buat_ollama.py --gguf output/bagasai-Q4_K_M.gguf --jalankan
"""
from __future__ import annotations

import argparse
import re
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
        description="Buat model Ollama bagasai dari file GGUF.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--gguf", type=Path, default=BASE / "output" / "bagasai-Q4_K_M.gguf")
    p.add_argument("--model-name", default="bagasai")
    p.add_argument("--template", type=Path, default=BASE / "ollama" / "Modelfile.contoh")
    p.add_argument("--out", type=Path, default=BASE / "output" / "Modelfile")
    p.add_argument("--jalankan", action="store_true", help="Jalankan uji singkat setelah create")
    p.add_argument("--dry-run", action="store_true", help="Tulis pratinjau, tanpa memanggil ollama")
    return p


def tulis_modelfile(template: Path, gguf: Path, out: Path) -> str:
    teks = template.read_text(encoding="utf-8")
    path = gguf.as_posix()
    if " " in path:
        path = f'"{path}"'
    teks, n = re.subn(r"(?m)^FROM\s+.*$", f"FROM {path}", teks, count=1)
    if n != 1:
        raise SystemExit(f"Template tidak punya baris FROM: {template}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(teks, encoding="utf-8", newline="\n")
    return teks


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    args = buat_parser().parse_args()
    gguf = resolve(args.gguf)
    template = resolve(args.template)
    out = resolve(args.out)
    ollama = shutil.which("ollama")

    if args.dry_run:
        print(f"[dry-run] gguf      : {gguf} ({'ada' if gguf.is_file() else 'BELUM ADA'})")
        print(f"[dry-run] template  : {template}")
        print(f"[dry-run] Modelfile : {out}")
        print(f"[dry-run] model     : {args.model_name}")
        print(f"[dry-run] ollama    : {ollama or 'BELUM ADA'}")
        if template.is_file():
            teks = template.read_text(encoding="utf-8")
            path = gguf.as_posix()
            teks = re.sub(r"(?m)^FROM\s+.*$", f"FROM {path}", teks, count=1)
            print("--- pratinjau Modelfile ---")
            print(teks.rstrip())
            print("--- selesai ---")
        print(f"[dry-run] ollama create {args.model_name} -f {out}")
        if args.jalankan:
            print(f'[dry-run] ollama run {args.model_name} "Siapa kamu?"')
        return 0

    if not gguf.is_file():
        raise SystemExit(f"GGUF tidak ditemukan: {gguf}")
    if not template.is_file():
        raise SystemExit(f"Template Modelfile tidak ditemukan: {template}")
    if ollama is None:
        raise SystemExit("Perintah 'ollama' tidak ditemukan di PATH.")

    tulis_modelfile(template, gguf, out)
    print(f"[i] Modelfile: {out}")
    print(f"[i] ollama create {args.model_name} ...")
    subprocess.run([ollama, "create", args.model_name, "-f", str(out)], check=True)

    if args.jalankan:
        print(f"[i] uji: ollama run {args.model_name} ...")
        subprocess.run([ollama, "run", args.model_name, "Siapa kamu?"], check=False)

    print(f"[OK] model Ollama '{args.model_name}' siap.")
    print(f"Uji: ollama run {args.model_name} \"Siapa kamu?\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
