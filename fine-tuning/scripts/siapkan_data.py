#!/usr/bin/env python
"""Validasi, dedupe, dan split dataset fine-tuning bagasai.

Skrip ini hanya memakai standard library. Jalankan dari folder fine-tuning:

    python scripts/siapkan_data.py
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
OUTPUT = BASE / "output"

TRAIN_FILES = (
    "bagasai_identity.jsonl",
    "bagasai_coding.jsonl",
    "bagasai_tools.jsonl",
)
PROJECT_FILE = "bagasai_projects.local.jsonl"
VALID_ROLES = {"system", "user", "assistant", "tool"}


def baca_jsonl(path: Path):
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path.name}:{line_no}: JSON tidak valid: {exc}") from exc
        if not isinstance(obj, dict):
            raise ValueError(f"{path.name}:{line_no}: baris harus objek JSON")
        yield line_no, obj


def validasi(row: dict, path: Path, line_no: int) -> list[str]:
    errors: list[str] = []
    prefix = f"{path.name}:{line_no}"

    messages = row.get("messages")
    if not isinstance(messages, list):
        return [f"{prefix}: 'messages' harus array"]
    if len(messages) < 3:
        return [f"{prefix}: minimal 3 pesan (system, user, assistant)"]
    if not isinstance(messages[0], dict) or messages[0].get("role") != "system":
        errors.append(f"{prefix}: pesan pertama harus system")
    if not isinstance(messages[-1], dict) or messages[-1].get("role") != "assistant":
        errors.append(f"{prefix}: pesan terakhir harus assistant")
    else:
        isi = messages[-1].get("content")
        if not isinstance(isi, str) or not isi.strip():
            errors.append(f"{prefix}: jawaban akhir assistant tidak boleh kosong")

    tools = row.get("tools")
    dikenal: set[str] = set()
    if tools is not None:
        if not isinstance(tools, list) or not tools:
            errors.append(f"{prefix}: 'tools' harus array tidak kosong")
        else:
            for tool in tools:
                if not isinstance(tool, dict):
                    errors.append(f"{prefix}: skema tool harus objek")
                    continue
                fn = tool.get("function")
                if not isinstance(fn, dict) or not isinstance(fn.get("name"), str):
                    errors.append(f"{prefix}: skema tool tanpa function.name")
                else:
                    dikenal.add(fn["name"])

    pending: list[str] = []
    for idx, msg in enumerate(messages):
        if not isinstance(msg, dict):
            errors.append(f"{prefix}: pesan #{idx + 1} harus objek")
            continue
        role = msg.get("role")
        content = msg.get("content")
        if role not in VALID_ROLES:
            errors.append(f"{prefix}: role tidak dikenal: {role!r}")
        if not isinstance(content, str):
            errors.append(f"{prefix}: content pesan #{idx + 1} harus string")
            content = ""

        if role in ("system", "user") and not content.strip():
            errors.append(f"{prefix}: content {role} kosong")

        calls = msg.get("tool_calls")
        if calls is not None and role != "assistant":
            errors.append(f"{prefix}: tool_calls hanya boleh pada assistant")
        if calls is not None:
            if not isinstance(calls, list) or not calls:
                errors.append(f"{prefix}: tool_calls harus array tidak kosong")
                continue
            if not dikenal:
                errors.append(f"{prefix}: tool_calls tanpa 'tools'")
            for call in calls:
                if not isinstance(call, dict):
                    errors.append(f"{prefix}: tool call harus objek")
                    continue
                fn = call.get("function")
                if not isinstance(fn, dict):
                    errors.append(f"{prefix}: tool call tanpa function")
                    continue
                nama = fn.get("name")
                if not isinstance(nama, str) or not nama:
                    errors.append(f"{prefix}: tool call tanpa nama")
                    continue
                if dikenal and nama not in dikenal:
                    errors.append(f"{prefix}: tool '{nama}' tidak ada di skema")
                args = fn.get("arguments")
                if not isinstance(args, str):
                    errors.append(
                        f"{prefix}: arguments '{nama}' harus string JSON, bukan objek"
                    )
                else:
                    try:
                        parsed = json.loads(args)
                    except json.JSONDecodeError:
                        errors.append(f"{prefix}: arguments '{nama}' bukan JSON valid")
                    else:
                        if not isinstance(parsed, dict):
                            errors.append(f"{prefix}: arguments '{nama}' harus objek JSON")
                pending.append(nama)

        if role == "tool":
            nama = msg.get("name")
            if not isinstance(nama, str) or not nama:
                errors.append(f"{prefix}: pesan tool tanpa name")
            elif nama not in pending:
                errors.append(f"{prefix}: hasil tool '{nama}' tanpa panggilan sebelumnya")
            else:
                pending.remove(nama)

        if role == "assistant" and not calls and not content.strip():
            errors.append(f"{prefix}: assistant tanpa isi dan tanpa tool call")

    if pending:
        errors.append(f"{prefix}: tool call tanpa hasil: {', '.join(pending)}")
    return errors


def kunci(row: dict) -> str:
    return json.dumps(row["messages"], ensure_ascii=False, sort_keys=True)


def statistik(rows: list[dict], max_seq_length: int):
    roles: Counter[str] = Counter()
    panjang: list[int] = []
    for row in rows:
        roles.update(msg.get("role", "?") for msg in row["messages"])
        panjang.append(len(json.dumps(row, ensure_ascii=False)))
    rata = sum(panjang) / len(panjang) if panjang else 0
    maks = max(panjang) if panjang else 0
    besar = sum(1 for n in panjang if n > max_seq_length * 4)
    return roles, rata, maks, besar


def validasi_eval(items: list[tuple[int, dict]]) -> list[str]:
    errors: list[str] = []
    ids: set[str] = set()
    for line_no, row in items:
        prefix = f"eval.jsonl:{line_no}"
        eid = row.get("id")
        prompt = row.get("prompt")
        wajib = row.get("wajib")
        opsional = row.get("opsional", [])
        if not isinstance(eid, str) or not eid.strip():
            errors.append(f"{prefix}: id kosong")
            continue
        if eid in ids:
            errors.append(f"{prefix}: id duplikat: {eid}")
        ids.add(eid)
        if not isinstance(prompt, str) or not prompt.strip():
            errors.append(f"{prefix}: prompt kosong")
        if (
            not isinstance(wajib, list)
            or not wajib
            or not all(isinstance(x, str) and x for x in wajib)
        ):
            errors.append(f"{prefix}: 'wajib' harus array string tidak kosong")
        if not isinstance(opsional, list) or not all(
            isinstance(x, str) for x in opsional
        ):
            errors.append(f"{prefix}: 'opsional' harus array string")
    return errors


def tulis_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"Ditulis: {path} ({len(rows)} baris)")


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    parser = argparse.ArgumentParser(
        description="Validasi, dedupe, dan split dataset fine-tuning bagasai.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--data-dir", type=Path, default=DATA)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    parser.add_argument("--eval-file", type=Path, default=DATA / "eval.jsonl")
    parser.add_argument("--files", nargs="+", default=None, help="Berkas training")
    parser.add_argument(
        "--tanpa-projects", action="store_true",
        help=f"Jangan muat {PROJECT_FILE} walau tersedia.",
    )
    parser.add_argument("--val-ratio", type=float, default=0.1)
    parser.add_argument("--min-val", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--max-seq-length", type=int, default=1536)
    args = parser.parse_args()

    files = list(args.files or TRAIN_FILES)
    data_dir: Path = args.data_dir
    project_path = data_dir / PROJECT_FILE
    if args.files is None and not args.tanpa_projects:
        if project_path.is_file():
            files.append(PROJECT_FILE)
            print(f"[i] memuat dataset project lokal: {project_path.name}")
        else:
            print(
                f"[i] {PROJECT_FILE} tidak ada; hanya memakai dataset dasar. "
                "Jalankan scripts/panen_proyek.py untuk membuatnya."
            )
    output_dir: Path = args.output_dir
    eval_path: Path = args.eval_file
    if not eval_path.is_absolute() and not eval_path.is_file():
        eval_path = data_dir / eval_path

    rows: list[dict] = []
    per_file: dict[str, int] = {}
    seen: set[str] = set()
    duplikat = 0
    errors: list[str] = []

    for name in files:
        path = data_dir / name
        if not path.is_file():
            errors.append(f"file tidak ditemukan: {path}")
            continue
        try:
            items = list(baca_jsonl(path))
        except ValueError as exc:
            errors.append(str(exc))
            continue

        count = 0
        for line_no, obj in items:
            errs = validasi(obj, path, line_no)
            errors.extend(errs)
            if errs:
                continue
            key = kunci(obj)
            if key in seen:
                duplikat += 1
                continue
            seen.add(key)
            rows.append(obj)
            count += 1
        per_file[name] = count

    eval_count = 0
    if eval_path.is_file():
        try:
            eval_items = list(baca_jsonl(eval_path))
        except ValueError as exc:
            errors.append(str(exc))
        else:
            errors.extend(validasi_eval(eval_items))
            eval_count = len(eval_items)
    else:
        print(f"[!] eval tidak ditemukan: {eval_path}")

    if len(rows) < 2:
        errors.append("butuh minimal 2 contoh valid untuk split train/val")

    if errors:
        print("\n[!] validasi gagal:")
        for err in errors[:50]:
            print(f"  - {err}")
        if len(errors) > 50:
            print(f"  ... {len(errors) - 50} error lagi")
        return 1

    roles, rata, maks, besar = statistik(rows, args.max_seq_length)
    print("\n[OK] dataset valid")
    for name, count in per_file.items():
        print(f"  {name}: {count} contoh")
    print(f"  total contoh valid: {len(rows)}")
    print(f"  duplikat dibuang: {duplikat}")
    print(f"  eval: {eval_count} prompt")
    print(f"  peran: {dict(roles)}")
    print(f"  rata-rata {rata:.0f} karakter/contoh")
    print(f"  terpanjang {maks} karakter")
    if besar:
        print(
            f"  [!] {besar} contoh melebihi ~{args.max_seq_length} token "
            "(perkiraan kasar; naikkan max_seq_length bila perlu)"
        )

    random.Random(args.seed).shuffle(rows)
    n_val = max(args.min_val, round(len(rows) * args.val_ratio))
    n_val = min(n_val, len(rows) - 1)
    val = rows[:n_val]
    train = rows[n_val:]

    output_dir.mkdir(parents=True, exist_ok=True)
    train_path = output_dir / "dataset_train.jsonl"
    val_path = output_dir / "dataset_val.jsonl"
    tulis_jsonl(train_path, train)
    tulis_jsonl(val_path, val)

    print(f"\n  train: {len(train)} | val: {len(val)}")
    print(f"  -> {train_path}")
    print(f"  -> {val_path}")
    print("[OK] dataset siap.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
