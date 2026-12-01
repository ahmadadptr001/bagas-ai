"""Konfigurasi terpusat untuk bagas-ai.

Dirancang agar bekerja dari terminal mana pun (seperti CLI global):
- API key & pengaturan dibaca dari (urutan prioritas):
    1. environment variable asli (mis. diset di sistem)
    2. ~/.bagasai/.env   <- lokasi config global
    3. ./.env            <- folder tempat perintah dijalankan
    4. .env di root repo <- untuk pengembangan
- Root project = folder terminal saat `bagasai` dipanggil (cwd); di situlah
  agent membaca/menulis file & menjalankan kode (override: BAGASAI_PROJECT_ROOT).
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

APP_NAME = "bagas-ai"

# Lokasi config global (seperti ~/.claude untuk Claude CLI).
CONFIG_HOME = Path(os.getenv("BAGASAI_HOME", Path.home() / ".bagasai"))
CONFIG_HOME.mkdir(parents=True, exist_ok=True)

# Root repo (untuk mode pengembangan): src/agent/config.py -> naik 2 level.
ROOT_DIR = Path(__file__).resolve().parents[2]

# Muat .env dari beberapa lokasi. load_dotenv TIDAK menimpa variabel yang sudah
# ada, jadi yang dimuat lebih dulu menang (kecuali env var asli yang selalu menang).
# Urutan: .env di folder saat ini > .env di root repo > ~/.bagasai/.env (fallback global).
for _candidate in (
    Path.cwd() / ".env",
    ROOT_DIR / ".env",
    CONFIG_HOME / ".env",
):
    if _candidate.is_file():
        load_dotenv(_candidate, override=False)

# ROOT PROJECT = folder tempat terminal berada saat `bagasai` dipanggil.
# Inilah yang dianggap "project" oleh agent: tempat ia baca/tulis file &
# menjalankan kode (mirip Claude Code yang bekerja di folder yang sedang dibuka).
PROJECT_ROOT = Path(os.getenv("BAGASAI_PROJECT_ROOT", Path.cwd())).resolve()

# Lokasi penyimpanan sesi percakapan (per folder project) & memory jangka panjang.
SESSIONS_DIR = CONFIG_HOME / "sessions"
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
MEMORY_FILE = CONFIG_HOME / "memory.json"
ACTIVE_FILE = CONFIG_HOME / "active.json"

# "Script memory": skrip reusable yang ditulis agent sendiri (scraping, konversi
# PDF, dll) agar bisa dipakai lagi di kemudian hari.
SCRIPTS_DIR = CONFIG_HOME / "scripts"
SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
SCRIPTS_INDEX = SCRIPTS_DIR / "index.json"


def _get_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "y", "on"}


# --- Model ---
# bagas-ai mendukung TIGA jalur model:
#  1. Browser-based (web/...) — login sekali lewat Chrome, kredensial milik
#     sendiri. Seluruh entrinya sedang DITUNDA (models._DITUNDA).
#  2. CLI OpenCode (opencode/...) — GRATIS lewat `opencode run` (butuh binary
#     `opencode` di PATH; OPENCODE_API_KEY tidak disyaratkan — models.py).
#  3. Ollama lokal (local/bagasai) — model hasil fine-tuning, lewat endpoint
#     OpenAI-compatible di http://127.0.0.1:11434/v1.
#
# Model API NVIDIA dan OpenRouter sudah DIHAPUS dari katalog. Variabel di bawah
# hanya dipertahankan sebagai jaring pengaman untuk sisa kode penyedia di
# llm.py; jangan menganggapnya sebagai jalur yang didukung.
#
# Default: local/bagasai bila server Ollama hidup DAN model `bagasai` sudah
# dibuat; bila belum, spec_for_id memetakan ke model siap pertama (openCode).
# Pilih lewat /model; pilihan terakhir tersimpan.
NVIDIA_API_KEY: str = os.getenv("NVIDIA_API_KEY", "").strip()
NVIDIA_BASE_URL: str = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").strip()
OPENROUTER_API_KEY: str = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_BASE_URL: str = os.getenv(
    "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip()
# Konfigurasi OpenCode (untuk model opencode/*). Jalur UTAMA kini lewat CLI
# `opencode run` (TERUKUR 2026-09-23) — tanpa API key sama sekali; yang
# disyaratkan hanya binary `opencode` ada di PATH (lihat has_api_key). Key
# di bawah masih dibaca untuk cadangan HTTP bila CLI dipakai lewat jalur lama
# dan untuk `opencode auth login` yang menyimpan kredensial di auth.json
# (lihat _baca_key_opencode).
OPENCODE_API_KEY: str = os.getenv("OPENCODE_API_KEY", "").strip()
OPENCODE_BASE_URL: str = os.getenv(
    "OPENCODE_BASE_URL", "https://opencode.ai/zen/v1").strip()
# Ollama lokal: dipakai model `local/bagasai` hasil fine-tuning. Basis tanpa
# /v1 untuk probe /api/tags; klien OpenAI memakai /v1 di bawah.
OLLAMA_HOST: str = os.getenv(
    "OLLAMA_HOST", "http://127.0.0.1:11434").strip().rstrip("/")
OLLAMA_BASE_URL: str = os.getenv(
    "OLLAMA_BASE_URL", f"{OLLAMA_HOST}/v1").strip().rstrip("/")
OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "bagasai").strip() or "bagasai"
OLLAMA_READ_TIMEOUT: float = max(
    1.0, float(os.getenv("OLLAMA_READ_TIMEOUT", "300")))


def _baca_key_opencode() -> str:
    """Key OpenCode Zen dari auth.json milik CLI `opencode`, bila ada.

    `opencode auth login` (atau /connect di TUI-nya) menyimpan kredensial di
    auth.json — skemanya {<providerID>: {type:"api", key} | {type:"oauth",
    access, expires}} dan ID penyedia Zen adalah "opencode". Membacanya berarti
    pengguna cukup login SEKALI lewat CLI itu dan model opencode/* langsung
    jalan di bagas-ai tanpa menyalin-tempel apa pun ke .env.

    Kunci OAuth BISA KEDALUWARSA (`expires`, detik epoch); yang lewat masa
    berlakunya diabaikan — penyegarannya memang hanya dikerjakan CLI-nya.
    Semua kegagalan (berkas tak ada, JSON rusak, skema berubah) diam-diam
    mengembalikan "": env .env tetap menang, dan tak ada yang rusak.
    """
    try:
        import json
        import time
        base = os.getenv("XDG_DATA_HOME") or ""
        kandidat = [
            Path(base) / "opencode" / "auth.json" if base else None,
            Path.home() / ".local" / "share" / "opencode" / "auth.json",
        ]
        berkas = next((p for p in kandidat if p and p.is_file()), None)
        if berkas is None:
            return ""
        entri = json.loads(berkas.read_text(encoding="utf-8")).get("opencode")
        if not isinstance(entri, dict):
            return ""
        if entri.get("type") == "api":
            return str(entri.get("key") or "").strip()
        if entri.get("type") == "oauth":
            kedalu = entri.get("expires") or 0
            try:
                masih_hidup = int(kedalu) > time.time()
            except (TypeError, ValueError):
                masih_hidup = False
            return str(entri.get("access") or "").strip() if masih_hidup else ""
    except Exception:  # noqa: BLE001 — ini pemulia, bukan syarat
        return ""
    return ""


if not OPENCODE_API_KEY:
    OPENCODE_API_KEY = _baca_key_opencode()
# Model default jalur HTTP lama (jaring pengaman bila api_model kosong).
# Katalog nvidia/* sudah dihapus; nilai ini tak dipakai jalur CLI opencode.
#
# SENGAJA nemotron, bukan deepseek. TERUKUR 2026-08-23: deepseek-v4-flash butuh
# 106-169 detik sebelum kata pertama keluar dan 4 dari 8 permintaan uji habis
# waktu di 240 detik. Sebagai bawaan, itu berarti pengguna baru menunggu
# menit-menitan lalu gagal, dan menyimpulkan bagas-ai yang rusak.
NVIDIA_DEFAULT_MODEL: str = os.getenv(
    "NVIDIA_DEFAULT_MODEL", "nvidia/nemotron-3-ultra-550b-a55b").strip()

CHAT_MODEL: str = os.getenv("CHAT_MODEL", "local/bagasai").strip()
_ALLOWED_PREFIX = ("web/", "opencode/", "local/")
if not CHAT_MODEL.startswith(_ALLOWED_PREFIX):
    CHAT_MODEL = "local/bagasai"

# --- Telegram ---
TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()


def _parse_ids(raw: str) -> set[int]:
    out: set[int] = set()
    for part in (raw or "").replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.add(int(part))  # menerima '123' & '-100...'; token aneh dilewati
        except ValueError:
            pass
    return out


# Daftar chat/user ID Telegram yang BOLEH mengontrol bagas-ai (pisah koma). Karena
# lewat Telegram bagas-ai bisa menjalankan perintah & menulis file di laptopmu,
# batasi HANYA ke ID milikmu. Bila kosong, bot memakai "trust-on-first-use":
# pengirim PERTAMA otomatis jadi pemilik (dan diberi tahu ID-nya untuk disimpan).
TELEGRAM_ALLOWED_IDS: set[int] = _parse_ids(os.getenv("TELEGRAM_ALLOWED_IDS", ""))

# --- Pembaruan manual (samakan dengan installer install.sh/install.ps1) ---
# Dipakai `bagas-ai update` untuk menyiapkan/menarik pembaruan dari GitHub, bahkan
# bila instalasi berupa salinan (pip install biasa) tanpa repo git penopang.
REPO_URL: str = os.getenv(
    "BAGASAI_REPO", "https://github.com/ahmadadptr001/bagas-ai"
).strip()
REPO_BRANCH: str = os.getenv("BAGASAI_BRANCH", "master").strip()

# --- Perilaku agent ---
MAX_TOOL_ITERATIONS: int = int(os.getenv("MAX_TOOL_ITERATIONS", "8"))
# Jaring pengaman anti-loop-liar: berapa kali panggilan tool yang PERSIS SAMA
# (atau kegagalan beruntun) boleh terjadi sebelum agent dipaksa berhenti memakai
# tool & menyimpulkan. Mencegah AI mengulang-ulang pekerjaan tanpa henti.
MAX_DUPLICATE_TOOL_CALLS: int = int(os.getenv("MAX_DUPLICATE_TOOL_CALLS", "3"))

# --- Setelan khusus endpoint API (cadangan HTTP; jalur CLI punya setelannya sendiri) ---
# Jalur browser tak memakai satu pun dari ini: batas waktunya ada di
# WebConnector (start_timeout/answer_timeout), penantian saat server penuh
# ditangani WebBusyError, dan penjaga anti-mengoceh ada di _MAX_REPLY_CHARS.
TEMPERATURE: float = float(os.getenv("TEMPERATURE", "1.0"))
TOP_P: float = float(os.getenv("TOP_P", "0.95"))
# Batas waktu satu permintaan (dipakai klien openai untuk panggilan non-stream).
REQUEST_TIMEOUT: float = float(os.getenv("REQUEST_TIMEOUT", "600"))

# Batas baca per operasi socket untuk penyedia selain NVIDIA.
# Berlaku sebelum token pertama maupun ketika streaming. Tanpa watchdog
# antar-token dan tanpa pengiriman ulang otomatis.
TTFT_TIMEOUT: float = float(os.getenv("BAGASAI_TTFT_TIMEOUT", "300"))
# NVIDIA bisa lama mengantre/bernalar tanpa mengirim byte. Tetap terbatas,
# tetapi terpisah dari penyedia lain; ini bukan interval retry.
NVIDIA_READ_TIMEOUT: float = max(
    1.0, float(os.getenv("NVIDIA_READ_TIMEOUT", "900")))
# Anggaran total panggilan tool dalam SATU giliran (jaring pengaman anti-liar).
MAX_TOOL_CALLS: int = int(os.getenv("MAX_TOOL_CALLS", "40"))
# Berapa kali bagas-ai boleh MENAIKKAN effort sendiri dalam satu giliran saat
# model terdeteksi mengulang / membalas kosong. Hanya effort — TIDAK berpindah
# model (lihat catatan _escalate di core.py).
MAX_ESCALATIONS: int = int(os.getenv("MAX_ESCALATIONS", "2"))

# --- Keamanan ---
ALLOW_CODE_EXEC: bool = _get_bool("ALLOW_CODE_EXEC", True)
# Tool web_preview DIHAPUS dari registry (bukan sekadar dijeda): model wajib
# memverifikasi sendiri lewat run_command / take_screenshot. Flag di bawah
# masih dibaca berkas tools/web_preview.py bila dimuat langsung, tapi tool
# tidak lagi terdaftar — WEB_PREVIEW=true TIDAK mengaktifkannya kembali.
WEB_PREVIEW: bool = _get_bool("WEB_PREVIEW", False)
CODE_EXEC_TIMEOUT: int = int(os.getenv("CODE_EXEC_TIMEOUT", "30"))
# Timeout untuk perintah shell (run_command) — lebih longgar karena bisa lama
# (mis. install dependency / scaffolding). Perintah dijalankan NON-INTERAKTIF
# (stdin ditutup) & seluruh pohon prosesnya dibunuh bila melewati batas ini.
COMMAND_TIMEOUT: int = int(os.getenv("COMMAND_TIMEOUT", "300"))
# Lewati seluruh permintaan izin saat agent menyentuh berkas DI LUAR root
# project & folder konteks (lihat permissions.py). Setara dengan menjalankan
# `bagas-ai --skip-permissions`, tapi berlaku untuk semua sesi — termasuk mode
# telegram/api yang memang tak punya siapa pun untuk ditanyai di terminal.
#
# Sengaja default FALSE: dengan ini menyala, satu perintah keliru dari model
# bisa menulis atau menghapus di mana saja di laptop tanpa satu pun konfirmasi.
SKIP_PERMISSIONS: bool = _get_bool("BAGASAI_SKIP_PERMISSIONS", False)

# Cek sintaks OTOMATIS tiap kali write_file menulis file kode (.py/.js/.json/dll).
# Ringan (hanya parsing, tak menjalankan kode) & memastikan bagas-ai selalu
# memverifikasi hasil ngoding-nya. Matikan dengan AUTO_SYNTAX_CHECK=false.
AUTO_SYNTAX_CHECK: bool = _get_bool("AUTO_SYNTAX_CHECK", True)

# --- Connector web-AI (fitur /model kimi-web, qwen-web via browser) ---
# Default (false): jendela Chrome MUNCUL sekali untuk login lalu DI-MINIMIZE —
# semua proses & jawaban tampil di TERMINAL, pengguna tak menyentuh browser.
# Jendela tetap ada (bukan headless) karena Cloudflare di situs chat AI menolak
# sesi headless. Set CONNECTOR_HEADLESS=true untuk memaksa headless sejati (tanpa
# jendela sama sekali) — hanya cocok untuk situs yang lolos tanpa Cloudflare.
CONNECTOR_HEADLESS: bool = _get_bool("CONNECTOR_HEADLESS", False)
# Biarkan jendela browser TERLIHAT untuk SEMUA connector (jangan disembunyikan
# ke latar sesudah login). Berguna saat ingin MENGAMATI seluruh proses menjawab
# — langkah berpikir, pencarian web, pengetikan jawaban — bukan cuma hasil
# akhirnya di terminal. Tiap connector juga bisa meminta ini sendiri lewat
# atribut `show_window` (Kimi memakainya secara bawaan).
CONNECTOR_SHOW: bool = _get_bool("CONNECTOR_SHOW", False)
# Browser yang dipakai connector: browser ASLI yang terpasang di mesin ini,
# bukan Chromium bawaan Playwright — Chromium bundel lebih sering diblok
# Cloudflare. Nilai yang dikenali: "brave", "chrome", "chrome-beta", "msedge".
# Bila yang diminta tak terpasang, otomatis jatuh ke Chromium bawaan.
# Kosongkan ("") untuk memaksa Chromium bawaan.
#
# Bawaannya BRAVE, atas permintaan pengguna. Catatan jujur yang menyertainya
# (TERUKUR, bukan dugaan): Brave lebih mudah dikenali situs daripada Chrome,
# bukan lebih sulit. Ia mengumumkan dirinya lewat `navigator.brave` dan
# userAgentData.brands, lalu MEMALSUKAN hardwareConcurrency (16 -> 2) dan
# deviceMemory (16 -> 4) sementara WebGL-nya tetap membocorkan GPU aslinya.
# Ketidakcocokan seperti itu persis yang dicari mesin penilai risiko. Ganti ke
# "chrome" lewat .env bila captcha jadi lebih sering.
CONNECTOR_BROWSER_CHANNEL: str = os.getenv("CONNECTOR_BROWSER_CHANNEL", "brave").strip()
# Tiap sesi bagas-ai membuat SATU percakapan baru di situs AI web, jadi lama-lama
# menumpuk. Batas ini menyimpan hanya N percakapan TERBARU yang dibuat bagas-ai;
# sisanya dihapus otomatis. HANYA menyentuh chat buatan bagas-ai (tercatat di
# ~/.bagasai/browser/<service>_chats.json) — percakapan pribadimu tak disentuh.
# 0 = jangan pernah hapus otomatis (bersihkan manual lewat /web).
CONNECTOR_KEEP_CHATS: int = int(os.getenv("CONNECTOR_KEEP_CHATS", "20"))

# --- /compact: riwayat percakapan disimpan jadi berkas ---
# Berapa KARAKTER TERAKHIR percakapan (pesan bagas-ai + balasan model, apa
# adanya, termasuk kode & hasil tool) yang ikut disimpan ke berkas memory.
# Diambil dari EKOR, bukan dari awal: yang menentukan langkah berikutnya adalah
# pekerjaan terakhir, sedangkan pembukaan sesi sudah diwakili blok konteks yang
# ikut di berkas yang sama.
#
# Boleh dinaikkan — batas sebenarnya bukan di sini, melainkan berapa banyak
# yang sanggup DIBACA situsnya (lihat dua setelan di bawah). Ancar-ancar:
# 200 rb karakter ≈ 50 rb token, dan sesudah dirakit jadi JSON ia memakan
# ±280 KB, pas untuk 7 berkas riwayat @40 KB + 1 berkas konteks.
COMPACT_RIWAYAT_CHARS: int = int(
    os.getenv("BAGASAI_COMPACT_RIWAYAT_CHARS", "200000"))

# Percakapan di situs AI tak punya penghitung yang bisa dibaca dari luar, jadi
# bagas-ai menghitung sendiri: karakter yang IA kirim & terima di percakapan
# itu. Begitu melewati ambang ini, riwayatnya OTOMATIS disimpan ke berkas
# (tanpa mengirim apa pun ke situs & tanpa membuka chat baru) lalu pengguna
# diberi tahu bahwa lanjutan bersihnya tinggal satu perintah.
#
# Ambangnya kasar: 80 rb karakter ≈ 20 rb token, sementara pesan pembuka
# bagas-ai saja (aturan protokol + peta proyek) sudah ±25 rb karakter. 0 =
# matikan simpanan otomatis (tetap bisa manual lewat /compact).
AUTO_COMPACT_CHARS: int = int(os.getenv("BAGASAI_AUTO_COMPACT_CHARS", "80000"))

# Konteks (peta proyek, memori, riwayat) dikirim sebagai BERKAS JSON yang
# DILAMPIRKAN ke pesan pembuka — bukan diketik ke kotak pesan. Lihat
# agent/konteks.py untuk alasan & jaring pengamannya. Matikan bila situsnya
# bermasalah dengan unggahan berkas: BAGASAI_KONTEKS_BERKAS=false.
KONTEKS_BERKAS: bool = _get_bool("BAGASAI_KONTEKS_BERKAS", True)
KONTEKS_DIR = CONFIG_HOME / "konteks"

# Besar MAKSIMAL satu berkas ingatan, dalam byte — yaitu ambang PEMECAHAN.
# Di bawah angka ini berkasnya SATU, apa pun isinya; dipecah hanya kalau lewat.
#
# DITETAPKAN PENGGUNA: 1 MB, dan tak boleh dipecah sebelum melewatinya.
#
# Catatan pengukuran, supaya ada yang bisa dilihat kalau nanti ingatannya
# terasa tak nyambung — di chat.z.ai berkas besar TIDAK ditolak melainkan
# dipotong diam-diam: dari berkas 300 KB dengan penanda di kedalaman
# 1/5/10/20/40/60/80/100 persen, yang sampai ke model cuma sampai 10%. Karena
# itu bagas-ai selalu MEMERIKSA (kode periksa di ujung tiap berkas) dan
# mengabarkan kalau isinya tak sampai — bukan diam lalu bekerja dari ingatan
# yang bolong. Kalau kabar itu muncul, turunkan angka ini (mis. 40000) supaya
# ingatannya dipecah jadi beberapa berkas yang terbukti terbaca utuh.
KONTEKS_MAKS_BYTES: int = int(
    os.getenv("BAGASAI_KONTEKS_MAKS_BYTES", str(1024 * 1024)))

# Berapa BERKAS paling banyak dikirim sekaligus BILA ingatannya sampai dipecah.
# Diukur di chat.z.ai: 8 berkas @39 KB (±320 KB) dalam SATU pesan terbaca
# semuanya sampai baris terakhir. Batas atasnya jatah berkas per percakapan di
# situs (chat.z.ai: 10) yang juga dipakai screenshot pratinjau.
KONTEKS_MAKS_BAGIAN: int = int(os.getenv("BAGASAI_KONTEKS_MAKS_BAGIAN", "8"))

# --- /voice: seberapa jauh mikrofon boleh mendengar ---
# "dekat" | "normal" | "jauh". Bawaannya JAUH: cukup untuk memberi perintah
# sambil rebahan atau dari ruangan sebelah, bukan cuma dari depan laptop.
#
# Yang disetel ini AMBANG, bukan volume — lihat dengar.JANGKAUAN untuk angkanya
# beserta alasan tiap angka. Ongkos "jauh" itu nyata tapi terbatas: lebih
# banyak potongan derau ikut dikirim ke pengenal suara, sementara ketepatannya
# tak berubah (yang tak memuat nama bagas-ai dibuang sebelum jadi perintah).
# Turun ke "normal"/"dekat" bila mikrofonmu jadi terlalu sering menyangka kipas
# sedang bicara. Ukur dulu dari tempatmu duduk: `/voice jangkau`.
VOICE_JANGKAUAN: str = os.getenv("VOICE_JANGKAUAN", "jauh").strip().lower()

# --- /voice: model Whisper untuk pengenalan suara --------------------------
# Ukuran model faster-whisper yang dipakai mengenali suara. Bawaannya "small":
# cukup tepat untuk bahasa Indonesia, ±460 MB (sekali unduh, tersimpan di
# cache HuggingFace), dan masih nyaman di CPU. Pilihan lain:
#   tiny    ±75 MB, tercepat, akurasi turun — cukup untuk komputer lambat
#   base    ±140 MB, tengah-tengah
#   medium  ±1,5 GB, paling tepat, hanya nyaman bila ada GPU/ RAM besar
# Installer/updater wajib mengunduh dan menguji model ini. Jika model gagal
# dimuat, /voice menampilkan galat dan tidak mengirim audio ke layanan luar.
VOICE_STT_MODEL: str = os.getenv("VOICE_STT_MODEL", "small").strip().lower()
VOICE_STT_LANGUAGE: str = os.getenv("VOICE_STT_LANGUAGE", "id").strip().lower() or "id"
# Kosong memakai input sistem; nama atau nomor perangkat memilih mic tertentu.
VOICE_INPUT_DEVICE: str = os.getenv("VOICE_INPUT_DEVICE", "").strip()

# Bunyi penanda "tugas selesai" pilihan sendiri (path ke berkas WAV). Kosong =
# pakai bawaan di ~/.bagasai/suara/ (lihat tanda.py). Cara lain tanpa menyentuh
# .env: taruh berkasnya di ~/.bagasai/suara/selesai-punyaku.wav.
SUARA_SELESAI: str = os.getenv("BAGASAI_SUARA_SELESAI", "").strip()

ENV_FILE = CONFIG_HOME / ".env"

# Nama env var kredensial per penyedia API — dipakai pesan galat & label menu
# supaya semua tempat menyebut NAMA YANG SAMA tanpa menyalin string manual.
_PROVIDER_KEY_ENV = {
    "nvidia": "NVIDIA_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "opencode": "OPENCODE_API_KEY",
    "ollama": "OLLAMA_HOST",
}


def api_key_env(provider: str = "") -> str:
    """Nama env var kunci untuk satu penyedia ('nvidia'/'openrouter'/'opencode')."""
    return _PROVIDER_KEY_ENV.get(provider, "NVIDIA_API_KEY")


_opencode_cli_ada: bool | None = None  # cache hasil deteksi binary `opencode`


def opencode_cli_tersedia() -> bool:
    """True bila binary CLI `opencode` bisa ditemukan di PATH (di-cache)."""
    global _opencode_cli_ada
    if _opencode_cli_ada is None:
        import shutil
        _opencode_cli_ada = shutil.which("opencode") is not None
    return _opencode_cli_ada


# Hasil probe /api/tags: (waktu_monotonic, nama model | None).
# None = server tidak merespons; frozenset kosong = server hidup tanpa model.
_ollama_status: tuple[float, frozenset[str] | None] | None = None


def _cocok_model_ollama(nama: str, target: str) -> bool:
    """True bila `nama` dari /api/tags merujuk model yang diminta.

    Ollama menambahkan tag `:latest` saat nama polos didaftarkan, jadi
    `bagasai` harus cocok dengan `bagasai:latest`; sebaliknya `bagasai:q4`
    hanya cocok persis.
    """
    if nama == target:
        return True
    if ":" not in target:
        return nama.split(":", 1)[0] == target
    return False


def _daftar_model_ollama() -> frozenset[str] | None:
    """Nama semua model di /api/tags, atau None bila server tak merespons.

    Satu probe dipakai untuk SELURUH model lokal (katalog kini bisa memuat
    lebih dari satu: bagasai dan bonsai-2:2b). Hasilnya di-cache 15 detik:
    fungsi ini dipanggil saat import katalog, jadi tidak boleh menahan
    startup ketika Ollama mati.
    """
    global _ollama_status
    import time
    sekarang = time.monotonic()
    if _ollama_status is not None and sekarang - _ollama_status[0] < 15:
        return _ollama_status[1]

    daftar: set[str] = set()
    hidup = False
    if OLLAMA_HOST:
        try:
            import json
            import urllib.request
            with urllib.request.urlopen(
                f"{OLLAMA_HOST}/api/tags", timeout=1.0
            ) as resp:
                data = json.loads(resp.read(2_000_000).decode("utf-8"))
            hidup = isinstance(data, dict)
            models = data.get("models") if hidup else []
            for m in models or []:
                if not isinstance(m, dict):
                    continue
                for k in ("name", "model"):
                    nama = str(m.get(k) or "").strip()
                    if nama:
                        daftar.add(nama)
        except Exception:  # noqa: BLE001 — probe, bukan syarat startup
            hidup = False
    hasil = frozenset(daftar) if hidup else None
    _ollama_status = (sekarang, hasil)
    return hasil


def ollama_server_aktif() -> bool:
    """True bila server Ollama menjawab /api/tags (model apa pun)."""
    return _daftar_model_ollama() is not None


def ollama_model_tersedia(nama: str) -> bool:
    """True bila model `nama` benar-benar terpasang di server Ollama.

    Server hidup tetapi model belum ada tetap dianggap belum siap — memilih
    model yang belum dibuat hanya akan gagal saat giliran pertama.
    """
    daftar = _daftar_model_ollama()
    if not daftar:
        return False
    return any(_cocok_model_ollama(v, nama) for v in daftar)


def ollama_tersedia() -> bool:
    """True bila server Ollama hidup DAN model OLLAMA_MODEL sudah dibuat."""
    return ollama_model_tersedia(OLLAMA_MODEL)


def has_api_key(provider: str = "") -> bool:
    """True bila penyedia itu SIAP dipakai (kunci terisi, atau CLI tersedia).

    Kredensial ini TIDAK wajib: bagas-ai tetap jalan penuh dengan model lain.
    Ia hanya syarat untuk model API — karena itu pemeriksaannya berupa
    pertanyaan (has_), bukan syarat mati saat startup.

    opencode/*: jalur utama kini lewat CLI `opencode run` (2026-09-23), jadi
    cukup binary `opencode` ada di PATH — OPENCODE_API_KEY tidak disyaratkan
    (akses anonim HTTP ke Zen sudah ditutup penyedianya, tapi CLI diizinkan).
    """
    if provider == "openrouter":
        return bool(OPENROUTER_API_KEY)
    if provider == "opencode":
        return opencode_cli_tersedia() or bool(OPENCODE_API_KEY)
    if provider == "ollama":
        # Cukup SERVER-nya hidup: model lokal mana yang benar-benar ada
        # diperiksa per entri katalog (models._model_siap), karena katalog
        # kini memuat lebih dari satu model Ollama.
        return ollama_server_aktif()
    if provider == "nvidia":
        return bool(NVIDIA_API_KEY)
    return (bool(NVIDIA_API_KEY) or bool(OPENROUTER_API_KEY)
            or opencode_cli_tersedia() or bool(OPENCODE_API_KEY)
            or ollama_server_aktif())


def require_api_key(provider: str = "") -> None:
    """Pastikan penyedia siap (kunci terisi atau CLI tersedia); kalau tidak, jelaskan.

    Pesannya menyebut jalan keluar yang TIDAK butuh kredensial (CLI OpenCode
    gratis, atau pindah ke model lain) supaya pengguna tak merasa terkunci
    hanya karena memilih model API tanpa punya key.
    """
    env_name = api_key_env(provider)
    if has_api_key(provider):
        return
    if provider == "opencode":
        raise RuntimeError(
            "Model opencode/* lewat CLI `opencode run`, tapi binary "
            "`opencode` tidak ditemukan di PATH. Install dulu "
            "(npm i -g opencode-ai), atau isi OPENCODE_API_KEY untuk "
            f"jalur cadangan HTTP di {ENV_FILE}."
        )
    if provider == "ollama":
        raise RuntimeError(
            f"Model lokal butuh server Ollama di {OLLAMA_HOST} yang "
            "merespons. Jalankan `ollama serve`, lalu pastikan modelnya "
            "sudah terpasang (`ollama list`). Untuk bagasai: "
            "`python fine-tuning/scripts/buat_ollama.py --gguf <file.gguf> "
            "--jalankan` (lihat fine-tuning/KAGGLE.md)."
        )
    raise RuntimeError(
        f"Model ini lewat API dan butuh {env_name}, yang belum diisi. "
        f"Isi di {ENV_FILE} (baris: {env_name}=...) — atau ketik /model "
        "lalu pilih model browser, yang tak butuh key sama sekali."
    )
