#!/usr/bin/env python
"""Panen pola project lokal menjadi dataset Q&A untuk bagasai.

Skrip ini memindai folder project, memilih project terbaik, mengambil
potongan kode yang aman, meredaksi rahasia, lalu menulis JSONL bergaya chat
OpenAI. Hasilnya bersifat lokal dan tidak boleh di-commit.

Contoh:

    python scripts/panen_proyek.py --dry-run
    python scripts/panen_proyek.py
    python scripts/panen_proyek.py --proyek customer-ade-taxi clarity-x

Hanya memakai standard library.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
OUTPUT = BASE / "output"

ROOT_PROJECTS = Path(r"C:\Users\user\Documents\PROJECTS")
ROOT_BELAJAR = Path(r"C:\Users\user\Documents\TEMPAT-BELAJAR")

# ---------------------------------------------------------------------------
# Batas dan filter
# ---------------------------------------------------------------------------

MAKS_CONTOH = 5000          # karakter total per contoh (system+user+assistant)
MAKS_KODE = 1750            # karakter potongan kode per contoh
MAKS_POHON = 34             # baris pohon folder
MAKS_BERKAS = 4             # berkas inti per project
MAKS_POLA = 2               # contoh pola kode per project
MAKS_PROYEK = 12

PRUNE_DIRS = {
    "node_modules", ".next", ".git", ".expo", ".turbo", ".cache", ".parcel-cache",
    "dist", "build", "out", "coverage", "venv", ".venv", "env", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".gradle", ".idea", ".vscode",
    "android", "ios", "Pods", "vendor", "target", "bin", "obj", "tmp", "temp",
    ".dart_tool", ".expo-shared", ".vercel", ".netlify", ".wrangler",
}

# Folder yang tidak pernah dibaca isinya.
SENSITIVE_DIRS = {
    "auth_info", "secrets", "secret", "private", "credentials", "backups",
    "backup", "uploads", "upload", "dump", "dumps", "datasets", "dataset",
    "session", "sessions", "logs", "log", "artifacts", ".claude", ".cursor",
    "skripsi", "naskah",
}

SKIP_FILE_NAMES = {
    ".env", ".env.local", ".env.development", ".env.production",
    ".env.development.local", ".env.production.local", ".env.example",
    "credentials.txt", "credentials.json", "bg.json", "ringkasan.txt",
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
    "tsconfig.tsbuildinfo", "session_data.json", "creds.json", "__init__.py",
    "google-services.json", "googleservice-info.plist",
    "serviceaccount.json", "service-account.json",
}

SKIP_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".icns",
    ".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".csv",
    ".zip", ".rar", ".7z", ".tar", ".gz", ".mp4", ".mov", ".mp3", ".wav",
    ".woff", ".woff2", ".ttf", ".otf", ".eot", ".sqlite", ".sqlite3",
    ".db", ".dump", ".sql", ".log", ".lock", ".map", ".bin", ".exe", ".dll",
    ".so", ".dylib", ".wasm", ".gguf", ".safetensors", ".pt", ".pth", ".onnx",
    ".min.js", ".min.css", ".tsbuildinfo",
}

TREE_SUFFIXES = {
    ".tsx", ".ts", ".jsx", ".js", ".mjs", ".cjs", ".json", ".css", ".md",
    ".prisma", ".py", ".toml", ".yaml", ".yml", ".jsonc",
}

KODE_SUFFIXES = {".tsx", ".ts", ".jsx", ".js", ".mjs", ".cjs", ".py", ".css", ".prisma"}

# Berkas template yang tidak banyak mengajarkan pola aplikasi.
BERKAS_GENERIK = {
    "use-color-scheme.ts", "use-color-scheme.web.ts", "use-theme-color.ts",
    "use-mobile.ts", "use-mobile.tsx", "use-toast.ts", "use-media-query.ts",
    "use-media-query.tsx", "use-color-scheme.js", "use-theme-color.js",
}

# Project yang domainnya sensitif: hanya kode, tanpa README/data/skema.
SENSITIVE_PROJECT_MARKERS = (
    "kependudukan", "turnitin", "akademik", "surat-masuk", "koperasi",
    "peminjaman", "pos-toko", "desa-", "sidotec", "kehadiran", "integritas",
)

# ---------------------------------------------------------------------------
# Pola rahasia
# ---------------------------------------------------------------------------

POLA_RAHASIA: list[tuple[str, re.Pattern[str], str]] = [
    ("private-key", re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
        re.S), "[PRIVATE KEY]"),
    ("jwt", re.compile(
        r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
     "[JWT]"),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"), "[GOOGLE API KEY]"),
    ("openai-key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"), "[API KEY]"),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[GITHUB TOKEN]"),
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[AWS KEY]"),
    ("bearer", re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._-]{20,}"), r"\1[TOKEN]"),
    ("secret-literal", re.compile(
        r"(?i)((?:api[_-]?key|secret|token|password|passwd|pwd|anon[_-]?key|"
        r"service[_-]?role[_-]?key)\s*[:=]\s*[\"'])([^\"'\n]{8,})([\"'])"),
     r"\1[RAHASIA]\3"),
    ("db-url", re.compile(
        r"(?i)((?:postgres|postgresql|mysql|mongodb(?:\+srv)?)://[^:\s/]+:)([^@\s]+)(@)"),
     r"\1[RAHASIA]\3"),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
     "[EMAIL]"),
    ("telepon", re.compile(r"(?<!\d)(?:\+62|62|0)8\d{8,12}(?!\d)"), "[TELEPON]"),
    ("nik", re.compile(r"(?<!\d)\d{16}(?!\d)"), "[NIK]"),
    ("data-pribadi", re.compile(
        r"(?i)\b(nik|nisn|nip|npwp|rekening|no[._ -]?hp|telepon|alamat)\b"
        r"\s*[:=]\s*[\"']?[\d\s.\-]{6,}"), r"\1: [DATA PRIBADI]"),
    ("path-user", re.compile(
        r"C:\\Users\\[^\\\s]+\\Documents\\(?:PROJECTS|TEMPAT-BELAJAR)\\"),
     "<PROJECTS>/"),
    ("path-windows", re.compile(r"C:\\Users\\[^\\\s]+\\"), "<USER>/"),
]

POLA_DETEKSI = {nama: pola for nama, pola, _ in POLA_RAHASIA}

# ---------------------------------------------------------------------------
# Struktur data
# ---------------------------------------------------------------------------


@dataclass
class Project:
    path: Path
    root: Path
    rel: str
    nama: str
    pkg: dict
    deps: dict
    dev_deps: dict
    stacks: set[str]
    sources: int
    mtime: int
    score: int
    readme: str = ""
    app_json: dict = field(default_factory=dict)
    sensitif: bool = False

    @property
    def root_label(self) -> str:
        return "PROJECTS" if self.root == ROOT_PROJECTS else "TEMPAT-BELAJAR"

    @property
    def lokasi(self) -> str:
        return f"{self.root_label}/{self.rel}"

    @property
    def primary_stack(self) -> str:
        for stack in ("expo", "next", "express", "three", "python"):
            if stack in self.stacks:
                return stack
        if "react_native" in self.stacks:
            return "react_native"
        return "lain"


@dataclass
class Contoh:
    kategori: str
    proyek: str
    user: str
    assistant: str
    sumber: str = ""


# ---------------------------------------------------------------------------
# Util teks
# ---------------------------------------------------------------------------

REDAKSI_COUNT: Counter[str] = Counter()
SKIP_COUNT: Counter[str] = Counter()


def redaksi(teks: str) -> str:
    """Ganti rahasia yang kelihatan dengan penanda aman."""
    for nama, pola, ganti in POLA_RAHASIA:
        teks, jumlah = pola.subn(ganti, teks)
        if jumlah:
            REDAKSI_COUNT[nama] += jumlah
    return teks


def deteksi_rahasia(teks: str) -> list[str]:
    return [nama for nama, pola in POLA_DETEKSI.items() if pola.search(teks)]


def baca_teks(path: Path, maks: int = 80_000) -> str:
    try:
        if path.stat().st_size > maks:
            return ""
        teks = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return ""
    teks = teks.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    return redaksi(teks)


def baca_json(path: Path) -> dict:
    try:
        obj = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def rapikan_spasi(teks: str) -> str:
    teks = re.sub(r"[ \t]+\n", "\n", teks)
    teks = re.sub(r"\n{4,}", "\n\n\n", teks)
    return teks.strip()


def pangkas_aman(teks: str, maks: int) -> str:
    """Potong di batas paragraf/baris supaya Markdown tetap rapi."""
    if len(teks) <= maks:
        return teks
    potong = teks[:maks]
    for batas in ("\n\n", "\n", ". "):
        pos = potong.rfind(batas)
        if pos > maks * 0.6:
            potong = potong[:pos]
            break
    if potong.count("```") % 2 == 1:
        potong += "\n```"
    return potong.rstrip() + "\n\n_(dipotong agar muat di dataset)_"


def potongan_kode(teks: str, maks: int = MAKS_KODE) -> str:
    teks = rapikan_spasi(teks)
    if len(teks) <= maks:
        return teks
    potong = teks[:maks]
    pos = potong.rfind("\n")
    if pos > maks * 0.5:
        potong = potong[:pos]
    sisa = "\n// ..." if not teks.lstrip().startswith(("def ", "import ", "from ", "#")) else "\n# ..."
    return potong.rstrip() + sisa


def bahasa_kode(path: Path) -> str:
    return {
        ".tsx": "tsx", ".ts": "ts", ".jsx": "jsx", ".js": "js",
        ".mjs": "js", ".cjs": "js", ".py": "python", ".css": "css",
        ".prisma": "prisma", ".json": "json",
    }.get(path.suffix.lower(), "text")


def kode_markdown(teks: str) -> str:
    """Cegah pagar kode di dalam kode merusak blok Markdown."""
    return teks.replace("```", "'''")


def unik(items) -> list[str]:
    hasil: list[str] = []
    for item in items:
        if item and item not in hasil:
            hasil.append(item)
    return hasil


# ---------------------------------------------------------------------------
# Pemindaian project
# ---------------------------------------------------------------------------


def daftar_berkas_sumber(project: Path) -> int:
    jumlah = 0
    for dirpath, dirnames, filenames in os.walk(project):
        dirnames[:] = [
            d for d in dirnames
            if d not in PRUNE_DIRS and d not in SENSITIVE_DIRS and not d.startswith(".next")
        ]
        for nama in filenames:
            if Path(nama).suffix.lower() in KODE_SUFFIXES:
                jumlah += 1
    return jumlah


def cari_readme(project: Path) -> str:
    for nama in ("README.md", "readme.md", "Readme.md", "README.MD"):
        p = project / nama
        if p.is_file():
            return str(p)
    return ""


def deteksi_stack(deps: dict) -> set[str]:
    stacks: set[str] = set()
    if "expo" in deps:
        stacks.add("expo")
    if "next" in deps:
        stacks.add("next")
    if "react-native" in deps:
        stacks.add("react_native")
    if "express" in deps:
        stacks.add("express")
    if "three" in deps or "@react-three/fiber" in deps:
        stacks.add("three")
    return stacks


def skor_project(
    stacks: set[str], sources: int, readme: bool, ts: bool,
    app_dir: bool, src_dir: bool, mtime: int,
) -> int:
    skor = 0
    skor += 20 if "expo" in stacks else 0
    skor += 15 if "next" in stacks else 0
    skor += 8 if "express" in stacks else 0
    skor += 8 if "three" in stacks else 0
    skor += 10 if readme else 0
    skor += 10 if ts else 0
    skor += 8 if app_dir else 0
    skor += 8 if src_dir else 0
    skor += min(30, sources // 5)
    if mtime and time.time() - mtime < 180 * 86400:
        skor += 5
    return skor


def buat_project(root: Path, path: Path) -> Project | None:
    pkg = baca_json(path / "package.json")
    deps: dict = {}
    deps.update(pkg.get("dependencies") or {})
    deps.update(pkg.get("devDependencies") or {})
    if not deps and not pkg.get("scripts"):
        return None
    stacks = deteksi_stack(deps)
    if not stacks and "react" not in deps:
        return None
    app_json = baca_json(path / "app.json")
    sources = daftar_berkas_sumber(path)
    readme_path = cari_readme(path)
    ts = (path / "tsconfig.json").is_file()
    app_dir = (path / "app").is_dir() or (path / "src" / "app").is_dir()
    src_dir = (path / "src").is_dir()
    mtime = 0
    for nama in ("package.json", "app.json", "next.config.ts", "next.config.js"):
        p = path / nama
        if p.is_file():
            mtime = max(mtime, int(p.stat().st_mtime))
    rel = path.relative_to(root).as_posix()
    # Nama project mengikuti folder, karena banyak package.json masih memakai
    # nama template ("testing-3", "starter-kit-expo") yang membingungkan.
    generik = {"app", "frontend", "mobile", "web", "website", "client", "server", "api", "backend"}
    folder = path.name
    if folder.lower() in generik:
        bagian = [b for b in path.relative_to(root).parts[:-1]
                  if b.lower() not in {"clients", "apps", "packages", "src"}]
        nama = "-".join(bagian[-1:] + [folder]) if bagian else folder
    else:
        nama = folder
    sensitif = any(marker in rel.lower() for marker in SENSITIVE_PROJECT_MARKERS)
    return Project(
        path=path, root=root, rel=rel, nama=nama, pkg=pkg, deps=deps,
        dev_deps=pkg.get("devDependencies") or {}, stacks=stacks,
        sources=sources, mtime=mtime,
        score=skor_project(stacks, sources, bool(readme_path), ts, app_dir, src_dir, mtime),
        readme=readme_path, app_json=app_json, sensitif=sensitif,
    )


def hitung_py(path: Path) -> list[Path]:
    hasil: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [
            d for d in dirnames
            if d not in PRUNE_DIRS and d not in SENSITIVE_DIRS
        ]
        for nama in filenames:
            if nama.endswith(".py"):
                hasil.append(Path(dirpath) / nama)
    return hasil


def baca_requirements(path: Path) -> dict:
    deps: dict[str, str] = {}
    try:
        teks = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return deps
    for baris in teks.splitlines():
        baris = baris.strip()
        if not baris or baris.startswith(("#", "-")):
            continue
        m = re.match(
            r"^([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?\s*([<>=!~].*)?$", baris
        )
        if m:
            deps[m.group(1).lower()] = (m.group(2) or "").strip()
    return deps


def buat_project_python(root: Path, path: Path) -> Project | None:
    py_files = hitung_py(path)
    if not py_files:
        return None
    punya_manifest = (
        (path / "requirements.txt").is_file()
        or (path / "pyproject.toml").is_file()
        or (path / "app").is_dir()
    )
    if len(py_files) < 2 and not punya_manifest:
        return None
    readme_path = cari_readme(path)
    deps = baca_requirements(path / "requirements.txt")
    if not deps:
        deps = baca_requirements(path / "requirements-dev.txt")
    sources = len(py_files)
    mtime = max(int(p.stat().st_mtime) for p in py_files)
    skor = 6 + (10 if readme_path else 0) + min(25, sources // 2)
    skor += 8 if (path / "app").is_dir() else 0
    if time.time() - mtime < 180 * 86400:
        skor += 5
    return Project(
        path=path, root=root, rel=path.relative_to(root).as_posix(),
        nama=path.name, pkg={"name": path.name}, deps=deps, dev_deps={},
        stacks={"python"}, sources=sources, mtime=mtime, score=skor,
        readme=readme_path, sensitif=False,
    )


def pindai_project(roots: list[Path]) -> list[Project]:
    hasil: list[Project] = []
    sudah: set[Path] = set()
    for root in roots:
        if not root.is_dir():
            print(f"[!] folder tidak ditemukan: {root}", file=sys.stderr)
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [
                d for d in dirnames
                if d not in PRUNE_DIRS and not d.startswith(".next")
            ]
            path = Path(dirpath)
            if "package.json" in filenames:
                project = buat_project(root, path)
                if project:
                    hasil.append(project)
                    sudah.add(path)
        # Project Python murni: hanya di root atau satu level, dan bukan
        # bagian dari project Node yang sudah ketemu.
        for path in root.iterdir():
            if not path.is_dir() or path.name in PRUNE_DIRS:
                continue
            if any(path == s or s in path.parents for s in sudah):
                continue
            if not (path / "package.json").is_file():
                project = buat_project_python(root, path)
                if project:
                    hasil.append(project)
    hasil.sort(key=lambda p: (p.score, p.mtime), reverse=True)
    return hasil


# ---------------------------------------------------------------------------
# Pemilihan project
# ---------------------------------------------------------------------------


def pilih_proyek_otomatis(projects: list[Project], maks: int) -> list[Project]:
    """Ambil yang terbaik, tetapi jaga keragaman stack dan keluarga folder."""
    urut = sorted(projects, key=lambda p: (p.score, p.mtime), reverse=True)
    terpilih: list[Project] = []
    id_terpilih: set[str] = set()

    def tambah(p: Project) -> bool:
        if p.rel in id_terpilih or len(terpilih) >= maks:
            return False
        keluarga = p.rel.split("/")[0].lower()
        if sum(1 for x in terpilih if x.rel.split("/")[0].lower() == keluarga) >= 3:
            return False
        terpilih.append(p)
        id_terpilih.add(p.rel)
        return True

    for stack in ("expo", "next", "express", "three", "python"):
        for p in urut:
            if stack in p.stacks and tambah(p):
                break
    for p in urut:
        if len(terpilih) >= maks:
            break
        tambah(p)
    return terpilih


def pilih_proyek_manual(projects: list[Project], tokens: list[str]) -> list[Project]:
    terpilih: list[Project] = []
    dipakai: set[str] = set()
    for token in tokens:
        token_l = token.lower().replace("\\", "/")
        cocok = [
            p for p in projects
            if token_l in p.rel.lower().replace("\\", "/")
            or token_l in p.nama.lower()
        ]
        if not cocok:
            print(f"[!] project tidak ditemukan: {token}", file=sys.stderr)
            continue
        p = sorted(cocok, key=lambda x: (x.score, x.mtime), reverse=True)[0]
        if p.rel not in dipakai:
            terpilih.append(p)
            dipakai.add(p.rel)
    return terpilih


# ---------------------------------------------------------------------------
# Ekstraksi isi project
# ---------------------------------------------------------------------------


def sensitif_file(project: Project, path: Path) -> bool:
    try:
        rel = path.relative_to(project.path)
    except ValueError:
        return True
    bagian = [b.lower() for b in rel.parts]
    nama = path.name.lower()

    if nama in SKIP_FILE_NAMES:
        return True
    if any(nama.endswith(s) for s in SKIP_SUFFIXES):
        return True
    if any(b in SENSITIVE_DIRS for b in bagian[:-1]):
        return True
    if bagian and bagian[0] in {
        "data", "datasets", "backups", "artifacts", "uploads", "private",
        "secrets", "auth_info", "session", "logs", "skripsi",
    }:
        return True
    if project.sensitif and nama == "readme.md":
        return True
    if project.sensitif and nama in {"database.types.ts", "seed.ts", "seed.js"}:
        return True
    return False


def pohon_project(project: Project, depth: int = 2, maks_baris: int = MAKS_POHON) -> str:
    baris = [f"{project.nama}/"]
    selesai = False

    def walk(folder: Path, prefix: str, level: int) -> None:
        nonlocal selesai
        if selesai or level > depth:
            return
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return
        item: list[tuple[str, bool]] = []
        for e in entries:
            if e.name.startswith("."):
                continue
            if e.is_dir(follow_symlinks=False):
                if e.name in PRUNE_DIRS or e.name in SENSITIVE_DIRS:
                    continue
                if level == 1 and e.name in {
                    "public", "assets", "android", "ios", "dist", "build",
                    "coverage", "tests", "docs", "artifacts", "backups",
                }:
                    continue
                item.append((e.name, True))
            elif e.is_file(follow_symlinks=False):
                if e.name.lower() in SKIP_FILE_NAMES:
                    continue
                if Path(e.name).suffix.lower() in TREE_SUFFIXES:
                    item.append((e.name, False))
        # Folder dulu, lalu berkas. Berkas penting di atas.
        penting = {"package.json", "app.json", "next.config.ts", "next.config.js",
                   "tsconfig.json", "README.md", "middleware.ts", "proxy.ts"}
        item.sort(key=lambda x: (not x[1], x[0].lower() not in penting, x[0].lower()))
        for i, (nama, is_dir) in enumerate(item[:10]):
            if len(baris) >= maks_baris:
                baris.append(prefix + "└── ...")
                selesai = True
                return
            terakhir = i == min(len(item), 10) - 1
            sambung = "└── " if terakhir else "├── "
            baris.append(prefix + sambung + nama + ("/" if is_dir else ""))
            if is_dir:
                walk(folder / nama, prefix + ("    " if terakhir else "│   "), level + 1)

    walk(project.path, "", 1)
    return "\n".join(baris)


# Judul bagian README yang isinya instruksi teknis, bukan deskripsi project.
README_SECTION_SKIP = (
    "instalasi", "installation", "install", "menjalankan", "cara menjalankan",
    "cara run", "running", "usage", "pemakaian", "cara pakai", "quick start",
    "quickstart", "mulai", "getting started", "setup", "development",
    "deploy", "deployment", "lisensi", "license", "kontribusi", "contributing",
    "testing", "pengujian", "endpoint", "api", "cli", "perintah", "commands",
    "struktur", "structure", "environment", "env", "konfigurasi", "configuration",
    "catatan", "notes", "changelog", "riwayat", "faq", "troubleshooting",
)


def _paragraf_readme(blok: str) -> str:
    baris: list[str] = []
    for line in blok.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "![", "[!", "<", "---", "```", "|", ">", "$ ")):
            continue
        if re.match(r"^\[[^\]]+\]\([^)]+\)$", s):
            continue
        baris.append(s)
    p = " ".join(baris)
    p = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", p)
    p = re.sub(r"[*_`]", "", p)
    p = re.sub(r"&nbsp;?", " ", p)
    p = re.sub(r"\s+", " ", p).strip()
    return p


def ringkas_readme(project: Project) -> str:
    if project.sensitif or not project.readme:
        return ""
    teks = baca_teks(Path(project.readme), 30_000)
    if not teks:
        return ""
    # Buang blok kode (perintah shell, contoh konfigurasi) sebelum diringkas.
    teks = re.sub(r"```.*?```", "", teks, flags=re.S)
    # README template biasanya dimulai dengan kalimat create-*-app. Kalau
    # begitu, seluruh berkas hampir pasti instruksi bawaan, bukan deskripsi.
    kepala = teks[:500].lower()
    if "create-expo-app" in kepala or "create-next-app" in kepala:
        return ""

    # Pisahkan per heading supaya bagian "Instalasi"/"Menjalankan" bisa
    # dilewati utuh, bukan hanya paragraf yang kebetulan memuat "pip install".
    bagian = re.split(r"(?m)^#{1,6}\s+(.+?)\s*$", teks)
    kandidat: list[str] = [bagian[0]]
    for i in range(1, len(bagian) - 1, 2):
        judul = bagian[i].strip().lower()
        isi = bagian[i + 1]
        if any(x in judul for x in README_SECTION_SKIP):
            continue
        kandidat.append(isi)

    hasil: list[str] = []
    for blok in re.split(r"\n\s*\n", "\n\n".join(kandidat)):
        p = _paragraf_readme(blok)
        if len(p) < 25:
            continue
        low = p.lower()
        # Buang paragraf template / instalasi yang lolos dari filter heading.
        if any(x in low for x in (
            "create-expo-app", "create-next-app", "bootstrapped with",
            "this is a [expo]", "this is a [next.js]",
            "npm install", "npm run", "npx expo", "yarn dev", "pnpm dev",
            "bun dev", "pip install", "playwright install", "python -m venv",
            "install dependencies", "install -r requirements", "open http://localhost",
            "in the output", "you can start developing", "development build",
            "development server", "app directory", "file-based routing",
            "edit the files", "auto-updates", "salin .env", "copy .env",
            "jalankan perintah", "buka http://localhost", "http://127.0.0.1",
            ".venv", "python.exe", "powershell", "activate.ps1", "scraping.py",
            "--pages", "--out data", "curl.exe", "-m uvicorn", "npm create",
            "git clone", "cd ", "localhost:",
        )):
            continue
        if p.startswith(("1.", "2.", "3.", "4.", "5.", "- ", "* ")):
            continue
        hasil.append(p)
        if len(hasil) >= 2 or sum(len(x) for x in hasil) > 420:
            break
    gabung = " ".join(hasil).strip()
    return pangkas_aman(gabung, 480) if len(gabung) > 40 else ""


def versi_dep(project: Project, nama: str) -> str:
    return str(project.deps.get(nama) or project.dev_deps.get(nama) or "")


def ringkas_stack(project: Project) -> str:
    if project.primary_stack == "python":
        baris = ["- **Bahasa**: Python"]
        for label, keys in (
            ("Web/API", ["fastapi", "uvicorn", "flask", "django", "starlette"]),
            ("Scraping", ["playwright", "selenium", "beautifulsoup4", "httpx", "requests"]),
            ("Data", ["pydantic", "sqlalchemy", "pandas", "numpy", "openpyxl"]),
            ("Tool", ["pytest", "ruff", "mypy"]),
        ):
            found = [
                f"`{k}` {project.deps.get(k, '')}".strip()
                for k in keys if k in project.deps
            ]
            if found:
                baris.append(f"- **{label}**: " + ", ".join(found))
        if len(baris) == 1:
            baris.append("- **Isi**: skrip otomasi/scraping (lihat berkas inti).")
        return "\n".join(baris)

    baris: list[str] = []

    def tambah(label: str, keys: list[str]) -> None:
        found = []
        for k in keys:
            v = versi_dep(project, k)
            if v:
                found.append(f"`{k}` {v}")
        if found:
            baris.append(f"- **{label}**: " + ", ".join(found))

    tambah("Framework", ["expo", "react-native", "react", "next", "express"])
    tambah("Routing", ["expo-router", "@react-navigation/native"])
    tambah("UI", [
        "nativewind", "tailwindcss", "@gluestack-ui/themed", "@gluestack-ui/config",
        "lucide-react", "framer-motion", "three", "@react-three/fiber",
        "@react-three/drei", "shadcn",
    ])
    tambah("Data", [
        "@supabase/supabase-js", "firebase", "@react-native-firebase/app",
        "mongoose", "prisma", "@prisma/client", "drizzle-orm", "mysql2", "pg",
    ])
    tambah("State", ["zustand", "redux", "@reduxjs/toolkit", "@tanstack/react-query"])
    tambah("Form & validasi", ["react-hook-form", "zod", "@hookform/resolvers"])
    tambah("API & tool", ["axios", "@whiskeysockets/baileys", "pino", "cors"])
    if "typescript" in project.deps or "typescript" in project.dev_deps:
        baris.append(f"- **Bahasa**: TypeScript `{versi_dep(project, 'typescript')}`")
    else:
        baris.append("- **Bahasa**: JavaScript")
    return "\n".join(baris)


def info_expo(project: Project) -> str:
    expo = (project.app_json.get("expo") or {}) if project.app_json else {}
    bagian = []
    for label, key in (("nama", "name"), ("slug", "slug"), ("versi", "version"), ("scheme", "scheme")):
        val = expo.get(key)
        if val:
            bagian.append(f"{label} `{val}`")
    sdk = expo.get("sdkVersion") or versi_dep(project, "expo")
    if sdk:
        bagian.insert(0, f"Expo SDK `{sdk}`")
    return ", ".join(bagian)


# Pola berkas inti per stack: (label, daftar glob)
KANDIDAT_BERKAS: dict[str, list[tuple[str, list[str]]]] = {
    "expo": [
        ("root layout", ["src/app/_layout.*", "app/_layout.*"]),
        ("client Supabase", [
            "src/lib/supabase.*", "lib/supabase.*", "src/config/supabase.*",
            "config/supabase.*", "src/lib/supabase/*.ts", "lib/supabase/*.ts",
        ]),
        ("auth", [
            "src/context/auth.*", "src/context/*auth*", "context/auth.*",
            "context/*auth*", "src/hooks/use-auth.*", "src/hooks/*auth*",
            "src/components/auth-provider.*", "src/components/*auth*",
            "context/*.jsx", "context/*.js", "src/context/*.jsx", "src/context/*.js",
        ]),
        ("state", [
            "src/store/*.ts", "src/store/*.js", "store/*.ts", "store/*.js",
            "src/hooks/use-*.ts", "hooks/use-*.ts", "src/hooks/use*.ts",
            "src/hooks/use*.js", "hooks/use*.js", "src/hooks/*.js", "hooks/*.js",
        ]),
        ("service API", [
            "src/lib/api.*", "src/services/*.ts", "services/*.ts",
            "src/services/*.js", "services/*.js", "src/lib/*.ts",
            "lib/*.ts", "src/lib/*.js", "lib/*.js",
        ]),
        ("tab layout", ["src/app/(tabs)/_layout.*", "app/(tabs)/_layout.*"]),
    ],
    "next": [
        ("root layout", ["src/app/layout.*", "app/layout.*"]),
        ("halaman utama", ["src/app/page.*", "app/page.*"]),
        ("middleware/proxy", ["src/proxy.*", "proxy.*", "src/middleware.*", "middleware.*"]),
        ("database", [
            "src/lib/supabase/*.ts", "lib/supabase/*.ts", "src/lib/supabase/*.js",
            "lib/supabase/*.js", "src/lib/db.*", "lib/db.*",
            "src/lib/supabase.*", "lib/supabase.*",
        ]),
        ("state", [
            "src/store/*.ts", "store/*.ts", "src/store/*.js", "store/*.js",
            "src/hooks/use*.ts", "hooks/use*.ts", "src/hooks/use*.js",
            "hooks/use*.js", "src/hooks/use-*.ts", "hooks/use-*.ts",
            "src/hooks/use-*.js", "hooks/use-*.js",
        ]),
        ("route page", ["src/app/**/page.*", "app/**/page.*"]),
        ("komponen", [
            "src/components/*.tsx", "components/*.tsx",
            "src/components/*.jsx", "components/*.jsx",
        ]),
    ],
    "express": [
        ("entrypoint", ["index.js", "src/index.js", "server.js", "src/server.js"]),
        ("route", ["routes/*.js", "src/routes/*.js"]),
        ("controller", ["controllers/*.js", "src/controllers/*.js"]),
        ("session", ["sessionManager.js", "src/sessionManager.js"]),
    ],
    "three": [
        ("scene", ["src/Game.jsx", "src/Game.tsx", "src/App.jsx", "src/App.tsx"]),
        ("state", ["src/store/index.js", "src/store/index.ts", "src/store/*.js"]),
        ("entity", ["src/entities/Player.*", "src/components/Player.*"]),
        ("hook", ["src/hooks/useKeyboard.*", "src/hooks/*.js"]),
    ],
    "python": [
        ("entrypoint", ["run.py", "app/main.py", "main.py", "app.py"]),
        ("router API", ["app/api/router.py", "app/api/routes/*.py", "api/router.py"]),
        ("scraper", ["app/scraper/client.py", "app/scraper/*.py", "scraper/*.py"]),
        ("service", ["app/services/*.py", "app/cli.py", "app/db/repository.py"]),
        ("schema", ["app/schemas/*.py", "app/models/*.py"]),
    ],
}


def cari_berkas(project: Project, pola: str) -> Path | None:
    try:
        cocok = sorted(
            (p for p in project.path.glob(pola) if p.is_file()),
            key=lambda p: (
                p.name.lower() in BERKAS_GENERIK,
                p.name.lower() in {"admin.ts", "admin.js"},
                len(p.parts),
                p.name.lower(),
            ),
        )
    except (OSError, ValueError):
        return None
    for p in cocok:
        if sensitif_file(project, p):
            SKIP_COUNT["berkas_sensitif"] += 1
            continue
        try:
            if p.stat().st_size > 80_000:
                SKIP_COUNT["terlalu_besar"] += 1
                continue
        except OSError:
            continue
        if p.suffix.lower() not in KODE_SUFFIXES:
            continue
        if project.primary_stack == "python" and p.suffix.lower() != ".py":
            continue
        # Jangan ajarkan service role di client app. Di Next.js, file admin/
        # server tetap boleh karena memang hanya berjalan di server.
        try:
            isi = p.read_text(encoding="utf-8", errors="replace").lower()
        except OSError:
            continue
        if "service_role" in isi or "service-role" in isi:
            nama = p.name.lower()
            client_file = (
                project.primary_stack == "expo"
                or "client" in nama
                or "browser" in nama
            )
            if client_file:
                SKIP_COUNT["service_role_di_client"] += 1
                continue
        return p
    return None


def pilih_berkas_inti(project: Project) -> list[tuple[str, str, str]]:
    """Kembalikan (rel, teks, label) untuk beberapa berkas paling penting."""
    hasil: list[tuple[str, str, str]] = []
    dipakai: set[Path] = set()
    kandidat = KANDIDAT_BERKAS.get(project.primary_stack, [])

    for label, pola_list in kandidat:
        pilihan: Path | None = None
        for pola in pola_list:
            p = cari_berkas(project, pola)
            if not p or p in dipakai:
                continue
            if p.name.lower() not in BERKAS_GENERIK:
                pilihan = p
                break
            if pilihan is None:
                pilihan = p
        if pilihan:
            teks = baca_teks(pilihan)
            if teks.strip():
                hasil.append((
                    pilihan.relative_to(project.path).as_posix(), teks, label,
                ))
                dipakai.add(pilihan)
        if len(hasil) >= MAKS_BERKAS:
            break

    if len(hasil) < 2:
        # Fallback: berkas kode terbesar di folder yang masuk akal.
        calon: list[Path] = []
        if project.primary_stack == "python":
            for p in project.path.rglob("*.py"):
                if p.is_file() and "tests" not in p.parts and not sensitif_file(project, p):
                    calon.append(p)
        else:
            for folder in ("src", "app", "components", "lib", "hooks", "store"):
                dasar = project.path / folder
                if not dasar.is_dir():
                    continue
                for p in dasar.rglob("*"):
                    if p.is_file() and p.suffix.lower() in KODE_SUFFIXES:
                        if not sensitif_file(project, p):
                            calon.append(p)
        calon.sort(key=lambda p: p.stat().st_size, reverse=True)
        for p in calon[:4]:
            if p in dipakai:
                continue
            teks = baca_teks(p)
            if teks.strip():
                hasil.append((p.relative_to(project.path).as_posix(), teks, "berkas inti"))
                dipakai.add(p)
            if len(hasil) >= MAKS_BERKAS:
                break
    return hasil


def deskripsi_berkas(rel: str, teks: str) -> str:
    nama = Path(rel).name.lower()
    if nama.startswith("_layout"):
        return "root layout: provider global, font/splash, dan Stack navigasi."
    if nama in {"layout.tsx", "layout.jsx", "layout.ts", "layout.js"}:
        if "metadata" in teks:
            return "root layout Next.js: metadata, font, dan pembungkus HTML."
        return "layout route: membungkus halaman-halaman di bawahnya."
    if nama.startswith("page."):
        return "halaman route: komponen default untuk URL ini."
    if "supabase" in rel.lower():
        return "client Supabase: koneksi dari environment variable."
    if nama in {"middleware.ts", "middleware.js", "proxy.ts", "proxy.js"}:
        return "middleware/proxy: guard sesi dan redirect sebelum route dirender."
    if nama.startswith("use-") or nama.startswith("use"):
        return "hook reusable: logika state/efek yang dipakai lintas komponen."
    if "store" in rel.lower() or ("create(" in teks and "zustand" in teks):
        return "state global: store Zustand dan aksi-aksinya."
    if nama.endswith(".py"):
        if nama == "main.py":
            return "entrypoint FastAPI: membuat app, middleware, dan lifespan."
        if nama == "router.py":
            return "registrasi router API."
        if nama == "client.py":
            return "client scraper: membuka browser dan mengekstrak data."
        if nama == "repository.py":
            return "repository database: query dan transaksi."
        if nama in {"run.py", "scraping.py"}:
            return "launcher CLI: menjalankan server/scraper dengan konfigurasi yang benar."
        return "skrip Python: otomasi dan pemrosesan data."
    if nama in {"route.ts", "route.js"}:
        return "route handler Next.js: menangani request HTTP (GET/POST)."
    if "routes/" in rel.lower() or "route" in rel.lower():
        return "definisi route Express: memetakan endpoint ke controller."
    if "controller" in rel.lower():
        return "controller Express: menangani request dan response."
    if "session" in rel.lower():
        return "pengelola sesi: simpan/baca/hapus kredensial sesi."
    if nama in {"game.jsx", "game.tsx"}:
        return "komponen scene Three.js: canvas, kamera, dan loop render."
    if "entities/" in rel.lower():
        return "entity Three.js: objek 3D yang dipakai di scene."
    if nama in {"index.js", "server.js"} and (
        "express" in teks or "makeWASocket" in teks
    ):
        return "entrypoint server: membuat app Express dan koneksi WhatsApp."
    if nama.endswith(".css"):
        return "stylesheet global: token warna, reset, dan utilitas."
    return "berkas inti project."


def poin_kode(rel: str, teks: str) -> list[str]:
    poin: list[str] = []
    imports = unik(re.findall(r'(?:from\s+|require\()["\']([^"\']+)', teks))
    if imports:
        poin.append("Mengimpor " + ", ".join(f"`{x}`" for x in imports[:6]) + ".")
    providers = unik(re.findall(r"<([A-Z][A-Za-z0-9]*Provider)\b", teks))
    if providers:
        poin.append("Memasang provider " + ", ".join(f"`{x}`" for x in providers[:6]) + ".")
    exports = unik(re.findall(
        r"export\s+(?:default\s+)?(?:async\s+)?(?:function|const|class)\s+([A-Za-z0-9_]+)",
        teks,
    ))
    if "export default" in teks and not exports:
        exports = ["default"]
    if exports:
        poin.append("Mengekspor " + ", ".join(f"`{x}`" for x in exports[:6]) + ".")
    envs = unik(re.findall(r"process\.env\.([A-Z0-9_]+)", teks))
    if envs:
        poin.append("Membaca environment " + ", ".join(f"`{x}`" for x in envs[:5]) + ".")
    routes = re.findall(r"router\.(get|post|put|patch|delete)\(\s*[\"']([^\"']+)", teks)
    if routes:
        poin.append("Endpoint: " + ", ".join(f"`{m.upper()} {u}`" for m, u in routes[:5]) + ".")
    if "createClient" in teks and "supabase" in teks.lower():
        poin.append("Membuat client Supabase dan membaca sesi lewat `supabase.auth`.")
    if re.search(r"(?i)service[_-]?role", teks):
        poin.append(
            "Service role hanya dipakai di server; kuncinya tidak boleh "
            "dikirim ke client/browser."
        )
    if "zustand" in teks and "create(" in teks:
        poin.append("State global dibuat dengan `create` dari Zustand.")
    if "useFrame" in teks or "<Canvas" in teks:
        poin.append("Scene Three.js memakai `Canvas`/`useFrame` untuk render per frame.")
    if "useLocalSearchParams" in teks:
        poin.append("Membaca parameter route dengan `useLocalSearchParams`.")
    if "usePathname" in teks or "redirect(" in teks:
        poin.append("Mengatur navigasi/redirect berdasarkan path atau sesi.")
    if teks.lstrip().startswith('"use client"') or teks.lstrip().startswith("'use client'"):
        poin.append("Ditandai `\"use client\"` karena memakai hook/event browser.")
    return poin[:5]


# ---------------------------------------------------------------------------
# Pembuat contoh Q&A
# ---------------------------------------------------------------------------


SYS_PROYEK = (
    "Kamu adalah bagasai, model AI lokal di dalam bagas-ai. Kamu hafal pola, "
    "struktur, dan gaya kode project yang dibangun Bagas. Jawab dalam bahasa "
    "Indonesia, sebut file dan versi yang benar-benar ada, dan jangan mengarang "
    "file atau fitur yang tidak ada."
)
SYS_GAYA = (
    "Kamu adalah bagasai, model AI lokal di dalam bagas-ai. Kamu membantu Bagas "
    "membangun aplikasi dengan stack dan gaya yang biasa ia pakai. Jawab praktis, "
    "sertakan contoh kode yang bisa dijalankan, dan sebutkan dari project mana "
    "pola itu diambil."
)


def buat_contoh(kategori: str, proyek: str, user: str, assistant: str,
                sumber: str = "") -> Contoh | None:
    assistant = rapikan_spasi(redaksi(assistant))
    if len(assistant) < 80:
        return None
    system = SYS_PROYEK if kategori in {"proyek", "pola"} else SYS_GAYA
    total = len(system) + len(user) + len(assistant)
    if total > MAKS_CONTOH:
        sisa = MAKS_CONTOH - len(system) - len(user) - 20
        assistant = pangkas_aman(assistant, max(400, sisa))
    if len(assistant) < 80:
        return None
    if deteksi_rahasia(assistant) or deteksi_rahasia(user):
        return None
    return Contoh(kategori=kategori, proyek=proyek, user=user,
                  assistant=assistant, sumber=sumber)


def contoh_ringkasan(project: Project, berkas: list[tuple[str, str, str]]) -> Contoh | None:
    stack = ringkas_stack(project)
    pohon = pohon_project(project)
    readme = ringkas_readme(project)
    expo = info_expo(project) if "expo" in project.stacks else ""

    bagian = [
        f"**{project.nama}** adalah project di `{project.lokasi}`.",
    ]
    if expo:
        bagian.append(f"Info Expo: {expo}.")
    if readme:
        bagian.append(readme)
    bagian.append("Stack utama:\n" + stack)
    bagian.append("Struktur folder:\n```text\n" + pohon + "\n```")

    if berkas:
        baris = ["Berkas penting:"]
        for rel, teks, label in berkas:
            baris.append(f"- `{rel}` — {deskripsi_berkas(rel, teks)}")
        bagian.append("\n".join(baris))

    user = (
        f"Ceritakan project `{project.nama}`: stack, struktur folder, "
        "dan file pentingnya."
    )
    return buat_contoh("proyek", project.nama, user, "\n\n".join(bagian),
                       sumber=project.rel)


def contoh_stack(project: Project) -> Contoh | None:
    bagian = [f"Project **{project.nama}** memakai:\n\n{ringkas_stack(project)}"]
    expo = info_expo(project) if "expo" in project.stacks else ""
    if expo:
        bagian.append(f"Konfigurasi Expo: {expo}.")
    scripts = project.pkg.get("scripts") or {}
    if scripts:
        bagian.append(
            "Script npm: " + ", ".join(f"`{k}`" for k in scripts.keys()) + "."
        )
    if project.primary_stack == "python":
        bagian.append(
            f"Jumlah berkas sumber: sekitar **{project.sources}** berkas Python."
        )
    else:
        bagian.append(
            f"Jumlah berkas sumber: sekitar **{project.sources}** berkas "
            "(`.ts`, `.tsx`, `.js`, `.jsx`)."
        )
    user = f"Versi dan library apa yang dipakai project `{project.nama}`?"
    return buat_contoh("proyek", project.nama, user, "\n\n".join(bagian),
                       sumber=project.rel)


def contoh_pola(project: Project, rel: str, teks: str, label: str) -> Contoh | None:
    kode = potongan_kode(teks)
    if not kode.strip():
        return None
    bahasa = bahasa_kode(Path(rel))
    poin = poin_kode(rel, teks)
    bagian = [
        f"Di **{project.nama}**, pola {label} ada di `{rel}`.\n",
        f"```{bahasa}\n{kode_markdown(kode)}\n```",
    ]
    if poin:
        bagian.append("Yang perlu diperhatikan:\n" + "\n".join(f"- {p}" for p in poin))
    if len(teks) > len(kode):
        bagian.append(
            f"Berkas aslinya sekitar {len(teks)} karakter; potongan di atas "
            "mengambil bagian awal yang paling representatif."
        )
    user = f"Tunjukkan pola {label} di project `{project.nama}` dan jelaskan singkat."
    return buat_contoh("pola", project.nama, user, "\n\n".join(bagian),
                       sumber=f"{project.rel}/{rel}")


def contoh_tambah_halaman(
    project: Project, app_dir: str, layout: str, ext: str,
) -> Contoh | None:
    if "expo" in project.stacks:
        teks = (
            f"Di **{project.nama}**, route memakai `expo-router` dan berada di "
            f"`{app_dir}/`. Untuk menambah halaman:\n\n"
            f"1. Buat berkas `{app_dir}/nama-halaman.{ext}`. Nama berkas = URL.\n"
            "2. Ekspor komponen React sebagai default.\n"
            f"3. Kalau halaman butuh shell/tab, tambahkan di `{layout}`.\n"
            f"4. Untuk halaman dinamis, pakai folder `[id].{ext}` atau "
            f"`[id]/index.{ext}`, lalu baca `useLocalSearchParams()`.\n"
            "5. Kalau layout memakai daftar `Stack.Screen` eksplisit, daftarkan "
            "nama route di sana.\n\n"
            "Kerangka minimal:\n"
            "```tsx\n"
            "import { View, Text } from \"react-native\";\n\n"
            "export default function HalamanBaru() {\n"
            "  return (\n"
            "    <View style={{ flex: 1, padding: 16 }}>\n"
            "      <Text>Halaman baru</Text>\n"
            "    </View>\n"
            "  );\n"
            "}\n"
            "```"
        )
    else:
        teks = (
            f"Di **{project.nama}**, route memakai Next.js App Router dan berada di "
            f"`{app_dir}/`. Untuk menambah halaman:\n\n"
            f"1. Buat folder `{app_dir}/nama-halaman/`.\n"
            f"2. Tambahkan `page.{ext}` di dalamnya dan ekspor komponen default.\n"
            f"3. Shell/header/footer bersama ditaruh di `{layout}`.\n"
            f"4. Untuk route dinamis, pakai `[id]/page.{ext}`; di Next.js 15+ "
            "`params` adalah Promise sehingga perlu `await params`.\n"
            "5. Tambahkan `\"use client\"` hanya kalau halaman memakai hook, "
            "event handler, atau API browser.\n\n"
            "Kerangka minimal:\n"
            "```tsx\n"
            "export default async function HalamanBaru() {\n"
            "  return (\n"
            "    <main className=\"mx-auto max-w-3xl p-6\">\n"
            "      <h1 className=\"text-2xl font-semibold\">Halaman baru</h1>\n"
            "    </main>\n"
            "  );\n"
            "}\n"
            "```"
        )
    user = (
        f"Kalau saya mau menambah halaman baru di `{project.nama}`, "
        "di mana file-nya dan bagaimana polanya?"
    )
    return buat_contoh("gaya", project.nama, user, teks, sumber=project.rel)


# ---------------------------------------------------------------------------
# Contoh lintas project
# ---------------------------------------------------------------------------


def cari(projects: list[Project], token: str) -> Project | None:
    token_l = token.lower()
    cocok = [p for p in projects if token_l in p.rel.lower() or token_l in p.nama.lower()]
    return sorted(cocok, key=lambda p: (p.score, p.mtime), reverse=True)[0] if cocok else None


def versi_utama(project: Project) -> str:
    if "expo" in project.stacks:
        return f"Expo {versi_dep(project, 'expo')}, RN {versi_dep(project, 'react-native')}"
    if "next" in project.stacks:
        return f"Next {versi_dep(project, 'next')}"
    if "express" in project.stacks:
        return f"Express {versi_dep(project, 'express')}"
    if "three" in project.stacks:
        return f"Three {versi_dep(project, 'three')}"
    if "python" in project.stacks:
        tambahan = [
            nama for nama in ("fastapi", "playwright", "flask", "django")
            if nama in project.deps
        ]
        return "Python" + (f" + {', '.join(tambahan)}" if tambahan else "")
    return "Node.js"


def contoh_peta_project(projects: list[Project]) -> Contoh | None:
    grup: dict[str, list[Project]] = defaultdict(list)
    for p in projects:
        grup[p.primary_stack].append(p)
    label = {
        "expo": "Expo / React Native", "next": "Next.js", "express": "Express",
        "three": "Three.js", "python": "Python", "react_native": "React Native",
    }
    baris = [
        f"Saya memilih **{len(projects)} project terbaik** dari workspace "
        "`PROJECTS` dan `TEMPAT-BELAJAR`. Ringkasnya:",
        "",
    ]
    for stack in ("expo", "next", "express", "three", "python", "react_native"):
        if stack not in grup:
            continue
        baris.append(f"**{label.get(stack, stack)}**")
        for p in sorted(grup[stack], key=lambda x: x.score, reverse=True):
            baris.append(
                f"- `{p.nama}` — {versi_utama(p)}, sekitar {p.sources} berkas sumber."
            )
        baris.append("")
    user = "Project apa saja yang pernah saya bangun dan stack-nya apa?"
    return buat_contoh("gaya", "workspace", user, "\n".join(baris).strip(), sumber="ringkasan")


def contoh_gaya_expo(projects: list[Project]) -> Contoh | None:
    expo = [p for p in projects if "expo" in p.stacks]
    if not expo:
        return None
    nama = ", ".join(f"`{p.nama}`" for p in expo[:5])
    teks = (
        f"Dari project Expo saya ({nama}), polanya konsisten:\n\n"
        "1. **Router**: `expo-router` dengan folder `app/` atau `src/app/`. "
        "Berkas route = komponen default; nama berkas = URL.\n"
        "2. **Root layout**: `_layout.tsx`/`_layout.jsx` memasang "
        "`GestureHandlerRootView` → `SafeAreaProvider` → provider auth/state → "
        "`Stack`.\n"
        "3. **Supabase**: client di `lib/supabase.ts`, membaca "
        "`EXPO_PUBLIC_SUPABASE_URL` dan `EXPO_PUBLIC_SUPABASE_ANON_KEY`, dengan "
        "guard `isSupabaseConfigured` supaya app tetap jalan tanpa env.\n"
        "4. **Struktur**: `components/`, `hooks/`, `lib/`, `context/`, "
        "`constants/`, `types/`. Logika layar dipisah dari komponen UI.\n"
        "5. **UI**: NativeWind/Tailwind atau Gluestack UI; token tema di "
        "`constants/theme`.\n"
        "6. **Komentar**: bahasa Indonesia dan menjelaskan alasan keputusan, "
        "bukan cuma mengulang kode.\n\n"
        "Kerangka root layout yang biasa saya pakai:\n"
        "```tsx\n"
        "import { Stack } from \"expo-router\";\n"
        "import { GestureHandlerRootView } from \"react-native-gesture-handler\";\n"
        "import { SafeAreaProvider } from \"react-native-safe-area-context\";\n\n"
        "export default function RootLayout() {\n"
        "  return (\n"
        "    <GestureHandlerRootView style={{ flex: 1 }}>\n"
        "      <SafeAreaProvider>\n"
        "        <AuthProvider>\n"
        "          <Stack screenOptions={{ headerShown: false }} />\n"
        "        </AuthProvider>\n"
        "      </SafeAreaProvider>\n"
        "    </GestureHandlerRootView>\n"
        "  );\n"
        "}\n"
        "```"
    )
    user = "Bagaimana gaya saya membangun aplikasi Expo / React Native?"
    return buat_contoh("gaya", "expo", user, teks, sumber="lintas-project")


def contoh_gaya_next(projects: list[Project]) -> Contoh | None:
    nxt = [p for p in projects if "next" in p.stacks]
    if not nxt:
        return None
    nama = ", ".join(f"`{p.nama}`" for p in nxt[:5])
    teks = (
        f"Dari project Next.js saya ({nama}), polanya konsisten:\n\n"
        "1. **App Router**: `app/` atau `src/app/`; `layout.tsx` root, "
        "`page.tsx` per route, folder `[id]` untuk dinamis.\n"
        "2. **Metadata**: `export const metadata: Metadata` di layout, font "
        "`next/font/google`, dan `lang=\"id\"`.\n"
        "3. **Server/client**: client Supabase dipisah antara `client.ts` dan "
        "`server.ts`; `middleware.ts` atau `proxy.ts` untuk guard sesi.\n"
        "4. **State**: Zustand, sering `persist` + `createJSONStorage(() => "
        "localStorage)` dan `skipHydration` untuk menghindari mismatch SSR.\n"
        "5. **UI**: Tailwind v4 (`@import \"tailwindcss\"`), komponen di "
        "`components/`, helper `cn()` di `lib/utils`.\n"
        "6. **Form**: Zod + react-hook-form untuk validasi.\n"
        "7. **3D**: Three.js / React Three Fiber di `components/three` atau "
        "komponen terpisah.\n\n"
        "Kerangka layout yang biasa saya pakai:\n"
        "```tsx\n"
        "import type { Metadata } from \"next\";\n"
        "import \"./globals.css\";\n\n"
        "export const metadata: Metadata = {\n"
        "  title: \"Nama Aplikasi\",\n"
        "  description: \"Deskripsi singkat\",\n"
        "};\n\n"
        "export default function RootLayout({ children }: { children: React.ReactNode }) {\n"
        "  return (\n"
        "    <html lang=\"id\">\n"
        "      <body>{children}</body>\n"
        "    </html>\n"
        "  );\n"
        "}\n"
        "```"
    )
    user = "Bagaimana gaya saya membangun aplikasi Next.js dengan App Router?"
    return buat_contoh("gaya", "next", user, teks, sumber="lintas-project")


def contoh_supabase(projects: list[Project]) -> Contoh | None:
    expo = cari(projects, "clarity-x") or next((p for p in projects if "expo" in p.stacks), None)
    nxt = cari(projects, "web-ade-green-taxi") or next((p for p in projects if "next" in p.stacks), None)
    if not expo:
        return None
    p = cari_berkas(expo, "src/lib/supabase.*") or cari_berkas(expo, "lib/supabase.*")
    if not p:
        return None
    kode = potongan_kode(baca_teks(p), 1300)
    bagian = [
        "Pola favorit saya: satu modul client di `lib/supabase.ts`, env "
        "`EXPO_PUBLIC_*`, dan guard supaya aplikasi tetap jalan tanpa env.\n",
        f"Contoh dari **{expo.nama}** (`{p.relative_to(expo.path).as_posix()}`):\n",
        f"```ts\n{kode_markdown(kode)}\n```",
    ]
    if nxt:
        bagian.append(
            f"Untuk Next.js (**{nxt.nama}**), client dan server dipisah. "
            "Di project yang punya dua backend, saya membuat dua client "
            "(`supabase` dan `supabase_coolify`) dengan env masing-masing."
        )
    user = "Bagaimana saya biasanya mengatur Supabase di aplikasi?"
    return buat_contoh("gaya", "supabase", user, "\n\n".join(bagian), sumber="lintas-project")


def contoh_auth(projects: list[Project]) -> Contoh | None:
    p = cari(projects, "clarity-x") or next((x for x in projects if "expo" in x.stacks), None)
    if not p:
        return None
    berkas = cari_berkas(p, "src/hooks/use-auth.*") or cari_berkas(p, "src/context/auth.*")
    if not berkas:
        return None
    kode = potongan_kode(baca_teks(berkas), 1400)
    teks = (
        "Pola auth saya: `AuthProvider` di root layout, context berisi "
        "`session`, `user`, `loading`, `signIn`, dan `signOut`. Sesi diambil "
        "dengan `supabase.auth.getSession()` lalu diperbarui lewat "
        "`onAuthStateChange`.\n\n"
        f"Contoh dari **{p.nama}** (`{berkas.relative_to(p.path).as_posix()}`):\n\n"
        f"```tsx\n{kode_markdown(kode)}\n```\n\n"
        "Untuk route yang butuh login, saya pakai redirect di layout/hook. "
        "Di `sivara` saya memakai `Stack.Protected` supaya route yang tidak "
        "berhak benar-benar hilang dari navigator."
    )
    user = "Bagaimana pola autentikasi yang saya pakai di aplikasi?"
    return buat_contoh("gaya", "auth", user, teks, sumber="lintas-project")


def contoh_state(projects: list[Project]) -> Contoh | None:
    p = cari(projects, "sistem-informasi-pos") or cari(projects, "pos-toko")
    if not p:
        p = next((x for x in projects if "next" in x.stacks), None)
    if not p:
        return None
    berkas = cari_berkas(p, "hooks/useCart.*") or cari_berkas(p, "src/store/*.ts")
    if not berkas:
        return None
    kode = potongan_kode(baca_teks(berkas), 1400)
    teks = (
        "Saya memakai Zustand untuk state global. Untuk state yang perlu "
        "bertahan setelah reload, saya tambahkan `persist` + `localStorage`; "
        "untuk Next.js, `skipHydration` supaya render server dan client sama.\n\n"
        f"Contoh dari **{p.nama}** (`{berkas.relative_to(p.path).as_posix()}`):\n\n"
        f"```ts\n{kode_markdown(kode)}\n```\n\n"
        "Contoh lain: `languageStore` di web-ade-green-taxi memakai "
        "`skipHydration: true`, dan store game Three.js memakai "
        "`subscribeWithSelector` untuk update yang lebih terkontrol."
    )
    user = "Bagaimana saya mengelola state global di aplikasi?"
    return buat_contoh("gaya", "state", user, teks, sumber="lintas-project")


def contoh_express(projects: list[Project]) -> Contoh | None:
    p = cari(projects, "express-baileys") or cari(projects, "wa-gateway")
    if not p:
        return None
    rute = cari_berkas(p, "routes/*.js")
    if not rute:
        return None
    kode = potongan_kode(baca_teks(rute), 900)
    teks = (
        "Pola Express + Baileys saya: `index.js` membuat app dan socket, "
        "`routes/wa.route.js` mendefinisikan endpoint, "
        "`controllers/wa.controller.js` menangani request, dan "
        "`sessionManager.js` menyimpan sesi.\n\n"
        f"Contoh route dari **{p.nama}** (`{rute.relative_to(p.path).as_posix()}`):\n\n"
        f"```js\n{kode_markdown(kode)}\n```\n\n"
        "Folder `auth_info/` berisi kredensial WhatsApp dan tidak pernah "
        "dimasukkan ke dataset. Endpoint saya jaga dengan pengecekan "
        "`global.sock` dan validasi parameter sebelum memanggil Baileys."
    )
    user = "Bagaimana pola API Express + Baileys yang saya pakai?"
    return buat_contoh("gaya", "express", user, teks, sumber="lintas-project")


def contoh_three(projects: list[Project]) -> Contoh | None:
    p = cari(projects, "game-three-js") or cari(projects, "three")
    if not p:
        return None
    berkas = cari_berkas(p, "src/store/index.js") or cari_berkas(p, "src/Game.*")
    if not berkas:
        return None
    kode = potongan_kode(baca_teks(berkas), 1400)
    teks = (
        "Pola Three.js saya: scene di `Game.jsx`, entity di `src/entities/`, "
        "state game di Zustand (`src/store/index.js`) dengan "
        "`subscribeWithSelector`, dan kontrol keyboard/touch di `src/hooks/`.\n\n"
        f"Contoh dari **{p.nama}** (`{berkas.relative_to(p.path).as_posix()}`):\n\n"
        f"```js\n{kode_markdown(kode)}\n```\n\n"
        "Untuk game, saya memisahkan state logika (skor, level, nyawa) dari "
        "komponen visual supaya loop render tetap ringan."
    )
    user = "Bagaimana saya membangun game Three.js?"
    return buat_contoh("gaya", "three", user, teks, sumber="lintas-project")


def contoh_konvensi(projects: list[Project]) -> Contoh | None:
    teks = (
        "Dari project-project saya, konvensinya cukup konsisten:\n\n"
        "- **Berkas route Expo**: kebab-case (`edit-profil.tsx`, "
        "`pengaturan-lahan.tsx`); komponen: PascalCase (`ProfileSheet.tsx`) "
        "atau kebab-case di `components/ui`.\n"
        "- **Hook**: `use-*.ts` atau `use*.ts`, diekspor sebagai named export.\n"
        "- **Folder**: `app/`, `components/`, `hooks/`, `lib/`, `services/`, "
        "`context/`, `store/`, `types/`, `constants/`.\n"
        "- **Route bahasa Indonesia**: `masuk`, `daftar`, `beranda`, `riwayat`, "
        "`pengaturan`.\n"
        "- **Path alias** `@/*` ke `src/*` atau root project.\n"
        "- **Komentar** bahasa Indonesia, sering menjelaskan alasan keputusan "
        "(kenapa splash ditahan, kenapa provider di urutan tertentu).\n"
        "- **TypeScript** strict; tipe domain di `types/` atau `src/types/`.\n"
        "- **Akses data** lewat `lib/` atau `services/`, bukan langsung di "
        "komponen layar."
    )
    user = "Bagaimana konvensi penamaan file, folder, dan kode yang saya pakai?"
    return buat_contoh("gaya", "konvensi", user, teks, sumber="lintas-project")


# ---------------------------------------------------------------------------
# Perakitan dataset
# ---------------------------------------------------------------------------


def susun_contoh(projects: list[Project]) -> tuple[list[Contoh], dict[str, list[str]]]:
    contoh: list[Contoh] = []
    berkas_terpakai: dict[str, list[str]] = {}

    for p in projects:
        berkas = pilih_berkas_inti(p)
        berkas_terpakai[p.rel] = [rel for rel, _, _ in berkas]

        c = contoh_ringkasan(p, berkas)
        if c:
            contoh.append(c)
        c = contoh_stack(p)
        if c:
            contoh.append(c)

        for rel, teks, label in berkas[:MAKS_POLA]:
            c = contoh_pola(p, rel, teks, label)
            if c:
                contoh.append(c)

    # Contoh cara menambah halaman: satu Expo dan satu Next.
    expo = next((p for p in projects if "expo" in p.stacks), None)
    nxt = next((p for p in projects if "next" in p.stacks), None)
    for p in (expo, nxt):
        if not p:
            continue
        app_dir = "src/app" if (p.path / "src" / "app").is_dir() else "app"
        dasar = p.path / app_dir
        if "expo" in p.stacks:
            layout = next(
                (f"{app_dir}/_layout.{ext}" for ext in ("tsx", "jsx", "ts", "js")
                 if (dasar / f"_layout.{ext}").is_file()),
                f"{app_dir}/_layout.tsx",
            )
        else:
            layout = next(
                (f"{app_dir}/layout.{ext}" for ext in ("tsx", "jsx", "ts", "js")
                 if (dasar / f"layout.{ext}").is_file()),
                f"{app_dir}/layout.tsx",
            )
        ext = "tsx" if any(dasar.glob("*.tsx")) else "jsx"
        c = contoh_tambah_halaman(p, app_dir, layout, ext)
        if c:
            contoh.append(c)

    for fn in (
        contoh_peta_project, contoh_gaya_expo, contoh_gaya_next,
        contoh_supabase, contoh_auth, contoh_state, contoh_express,
        contoh_three, contoh_konvensi,
    ):
        c = fn(projects)
        if c:
            contoh.append(c)

    # Buang duplikat persis.
    unik_contoh: list[Contoh] = []
    seen: set[str] = set()
    for c in contoh:
        kunci = c.user + "\x00" + c.assistant
        if kunci in seen:
            continue
        seen.add(kunci)
        unik_contoh.append(c)
    return unik_contoh, berkas_terpakai


def tulis_jsonl(path: Path, contoh: list[Contoh]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for c in contoh:
            system = SYS_PROYEK if c.kategori in {"proyek", "pola"} else SYS_GAYA
            row = {
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": c.user},
                    {"role": "assistant", "content": c.assistant},
                ]
            }
            f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def tulis_laporan(
    path: Path, projects: list[Project], terpilih: list[Project],
    contoh: list[Contoh], berkas_terpakai: dict[str, list[str]],
    roots: list[Path], dry_run: bool, manual: bool,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    waktu = time.strftime("%Y-%m-%d %H:%M:%S")
    panjang = [len(c.assistant) + len(c.user) for c in contoh]
    kategori = Counter(c.kategori for c in contoh)

    baris = [
        "# Laporan panen project — bagasai",
        "",
        f"Dibuat: **{waktu}**",
        "",
        "> Data ini **lokal dan gitignored**. Jangan commit "
        "`data/bagasai_projects.local.jsonl` ke repo publik.",
        "",
        "## Ringkasan",
        "",
        f"- Root dipindai: {', '.join(f'`{r}`' for r in roots)}",
        f"- Total project terdeteksi: **{len(projects)}**",
        f"- Project dipilih: **{len(terpilih)}**",
        f"- Contoh Q&A: **{len(contoh)}**",
        f"- Rata-rata panjang pertanyaan+jawaban: **{sum(panjang)//max(1,len(panjang))}** karakter",
        f"- Pertanyaan+jawaban terpanjang: **{max(panjang) if panjang else 0}** karakter",
        f"- Kategori: {', '.join(f'{k}={v}' for k, v in sorted(kategori.items()))}",
        "",
        "## Project terpilih",
        "",
        "| Project | Stack | Versi | Sumber | Berkas inti | Contoh |",
        "|---|---|---|---:|---|---:|",
    ]
    for p in terpilih:
        jumlah = sum(1 for c in contoh if c.proyek == p.nama)
        berkas = "<br>".join(f"`{b}`" for b in berkas_terpakai.get(p.rel, [])[:3]) or "-"
        baris.append(
            f"| `{p.nama}` | {p.primary_stack} | {versi_utama(p)} | {p.sources} "
            f"| {berkas} | {jumlah} |"
        )

    terpilih_rel = {p.rel for p in terpilih}
    baris += [
        "",
        "## Project tidak dipilih",
        "",
        "| Project | Skor | Stack | Sumber | Alasan |",
        "|---|---:|---|---:|---|",
    ]
    for p in projects:
        if p.rel in terpilih_rel:
            continue
        if manual:
            alasan = "tidak masuk daftar pilihan"
        else:
            alasan = "di luar batas project" if p.score >= 45 else "skor lebih rendah"
        if p.sensitif:
            alasan += "; domain sensitif"
        baris.append(
            f"| `{p.rel}` | {p.score} | {p.primary_stack} | {p.sources} | {alasan} |"
        )

    baris += [
        "",
        "## Redaksi & berkas dilewati",
        "",
        f"- Total penggantian rahasia: **{sum(REDAKSI_COUNT.values())}**",
    ]
    for nama, jumlah in REDAKSI_COUNT.most_common():
        baris.append(f"  - `{nama}`: {jumlah}")
    baris.append(f"- Berkas/folder dilewati: **{sum(SKIP_COUNT.values())}**")
    for nama, jumlah in SKIP_COUNT.most_common():
        baris.append(f"  - `{nama}`: {jumlah}")

    baris += [
        "",
        "## Contoh yang dihasilkan",
        "",
        "| # | Kategori | Project | Pertanyaan |",
        "|---:|---|---|---|",
    ]
    for i, c in enumerate(contoh, 1):
        tanya = c.user.replace("|", "\\|")
        if len(tanya) > 110:
            tanya = tanya[:107] + "..."
        baris.append(f"| {i} | {c.kategori} | `{c.proyek}` | {tanya} |")

    baris += [
        "",
        "## Catatan",
        "",
        "- Hanya kode dan konfigurasi yang dipakai. Berkas `.env`, kredensial, "
        "data pelanggan, database dump, dan folder sesi tidak dibaca.",
        "- Project dengan domain sensitif tetap boleh menyumbang **pola kode**, "
        "tetapi README, data, dan skema database-nya dilewati.",
        "- Periksa kembali laporan ini sebelum data dipakai untuk training.",
        "- Untuk memakai dataset: `python scripts/siapkan_data.py` "
        "(file project dimuat otomatis bila ada).",
    ]
    if dry_run:
        baris.insert(2, "\n**[DRY RUN]** Dataset tidak ditulis; laporan ini hanya pratinjau.\n")
    path.write_text("\n".join(baris) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> int:
    global MAKS_POLA
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    parser = argparse.ArgumentParser(
        description="Panen pola project lokal menjadi dataset Q&A bagasai.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--root", action="append", type=Path, default=None,
        help="Folder root project (boleh diulang).",
    )
    parser.add_argument(
        "--proyek", nargs="*", default=None,
        help="Pilih project berdasarkan potongan nama/path. Kosong = otomatis.",
    )
    parser.add_argument("--maks-proyek", type=int, default=MAKS_PROYEK)
    parser.add_argument("--maks-pola", type=int, default=MAKS_POLA)
    parser.add_argument(
        "--output", type=Path, default=DATA / "bagasai_projects.local.jsonl",
    )
    parser.add_argument(
        "--laporan", type=Path, default=OUTPUT / "laporan_proyek.md",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    MAKS_POLA = max(0, args.maks_pola)

    roots = args.root or [ROOT_PROJECTS, ROOT_BELAJAR]
    projects = pindai_project(roots)
    if not projects:
        print("[!] tidak ada project yang terdeteksi.", file=sys.stderr)
        return 1

    if args.proyek:
        terpilih = pilih_proyek_manual(projects, args.proyek)
        if not terpilih:
            print("[!] tidak ada project yang cocok dengan --proyek.", file=sys.stderr)
            return 1
    else:
        terpilih = pilih_proyek_otomatis(projects, max(1, args.maks_proyek))

    contoh, berkas_terpakai = susun_contoh(terpilih)
    if not contoh:
        print("[!] tidak ada contoh yang bisa dibuat.", file=sys.stderr)
        return 1

    tulis_laporan(
        args.laporan, projects, terpilih, contoh, berkas_terpakai, roots,
        args.dry_run, bool(args.proyek),
    )

    print(f"[OK] {len(projects)} project dipindai")
    print(f"[OK] {len(terpilih)} project dipilih:")
    for p in terpilih:
        print(f"  - {p.nama} ({p.primary_stack}, {p.sources} sumber)")
    print(f"[OK] {len(contoh)} contoh Q&A")
    panjang = [len(c.user) + len(c.assistant) for c in contoh]
    print(f"     rata-rata {sum(panjang)//len(panjang)} karakter, "
          f"terpanjang {max(panjang)}")
    print(f"[OK] laporan: {args.laporan}")
    if args.dry_run:
        print("[i] dry-run: dataset tidak ditulis.")
    else:
        tulis_jsonl(args.output, contoh)
        print(f"[OK] dataset: {args.output} ({len(contoh)} baris)")
        print("[i] file ini lokal & gitignored. Jangan commit ke repo publik.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
