#!/usr/bin/env python
"""Uji identitas dan kemampuan model bagasai lewat Ollama.

Contoh:
    python scripts/uji_model.py --dry-run
    python scripts/uji_model.py --model bagasai
    python scripts/uji_model.py --limit 5
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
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
        description="Uji model bagasai lewat API Ollama.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--model", default="bagasai")
    p.add_argument("--host", default="http://127.0.0.1:11434")
    p.add_argument("--eval-file", type=Path, default=BASE / "data" / "eval.jsonl")
    p.add_argument("--kategori", default=None, help="Filter kategori, mis. identitas")
    p.add_argument("--limit", type=int, default=0, help="Batasi jumlah prompt (0=semua)")
    p.add_argument("--timeout", type=float, default=120.0)
    p.add_argument("--output", type=Path, default=None, help="Simpan hasil ke JSON")
    p.add_argument("--dry-run", action="store_true", help="Tampilkan rencana, tanpa memanggil API")
    return p


def baca_eval(path: Path) -> list[dict]:
    rows = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{path.name}:{line_no}: JSON tidak valid: {exc}") from exc
        if not isinstance(row, dict) or not row.get("prompt"):
            raise SystemExit(f"{path.name}:{line_no}: prompt kosong")
        rows.append(row)
    return rows


def tanya(host: str, model: str, prompt: str, timeout: float) -> str:
    body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"temperature": 0, "num_ctx": 8192},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        host.rstrip("/") + "/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise SystemExit(
            f"Tidak bisa menghubungi Ollama di {host}: {exc}. "
            "Pastikan `ollama serve` berjalan."
        ) from exc
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Respons Ollama bukan JSON: {exc}") from exc
    return str((data.get("message") or {}).get("content", ""))


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    args = buat_parser().parse_args()
    eval_path = resolve(args.eval_file)
    if not eval_path.is_file():
        raise SystemExit(f"Eval tidak ditemukan: {eval_path}")
    rows = baca_eval(eval_path)
    if args.kategori:
        rows = [r for r in rows if r.get("kategori") == args.kategori]
    if args.limit > 0:
        rows = rows[: args.limit]
    if not rows:
        raise SystemExit("Tidak ada prompt yang dipilih.")

    if args.dry_run:
        print(f"[dry-run] model  : {args.model}")
        print(f"[dry-run] host   : {args.host}")
        print(f"[dry-run] eval   : {eval_path} ({len(rows)} prompt)")
        for row in rows[:5]:
            print(f"[dry-run] {row.get('id', '-')}: {row['prompt']}")
        if len(rows) > 5:
            print(f"[dry-run] ... {len(rows) - 5} prompt lagi")
        return 0

    hasil = []
    gagal = 0
    for i, row in enumerate(rows, 1):
        jawab = tanya(args.host, args.model, row["prompt"], args.timeout)
        teks = " ".join(jawab.lower().split())
        wajib = [str(x) for x in row.get("wajib", [])]
        opsional = [str(x) for x in row.get("opsional", [])]
        hilang = [x for x in wajib if x.lower() not in teks]
        kena = [x for x in opsional if x.lower() in teks]
        ok = not hilang
        if not ok:
            gagal += 1
        status = "OK" if ok else "GAGAL"
        print(f"[{i:02d}/{len(rows):02d}] {row.get('id', '-')}: {status}")
        if not ok:
            print(f"        hilang: {', '.join(hilang)}")
        hasil.append(
            {
                "id": row.get("id"),
                "kategori": row.get("kategori"),
                "prompt": row["prompt"],
                "jawaban": jawab,
                "wajib": wajib,
                "hilang": hilang,
                "opsional_kena": kena,
                "ok": ok,
            }
        )

    skor = len(rows) - gagal
    print(f"\nSkor wajib: {skor}/{len(rows)} ({skor / len(rows) * 100:.1f}%)")
    if args.output:
        out = resolve(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(hasil, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Hasil: {out}")
    return 0 if gagal == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
