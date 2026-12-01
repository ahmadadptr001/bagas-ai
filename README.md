# bagas-ai — AI Agent Serbaguna untuk Terminal

**bagas-ai** adalah AI agent Python yang berjalan **gratis** dan bisa benar-benar
mengambil tindakan lewat **tool calling** (mencari web, mengelola file,
menjalankan kode, menganalisis gambar). Setelah dipasang, panggil `bagas-ai`
dari **terminal mana pun** — mirip CLI `claude`.

---
.
## ✨ Kemampuann

| | |
|---|---|
| 💬 **Chat + reasoning** | Percakapan multi-giliran dengan riwayat & mode berpikir (`/effort`). |
| 🔎 **Pencarian web** | Cari info terkini via DuckDuckGo (tanpa API key). |
| 📁 **File** | Baca, tulis, dan daftar file di folder kerja. |
| 🖥️ **Eksekusi kode** | Jalankan Python & perintah shell (dengan timeout, bisa dimatikan). |
| 🖼️ **Gambar lokal + multimodal** | `/image <path>` membaca metadata, warna, struktur, QR, dan OCR secara lokal tanpa upload; model vision tetap tersedia untuk analisis semantik. |
| 📹 **Layar** | `/video on` membuka galeri thumbnail dan nama jendela untuk memilih sumber. BLIP INT8 merangkum visual; UI Automation/OCR membaca teks, dan Gemma memeriksa detail bila diperlukan. Hasil disimpan selama gambar belum berubah. `/video pilih` memilih atau mengganti sumber; `/live` menjadi alias. |
| 🧠 **Memori** | Ingat preferensi & fakta penting lintas sesi; simpan skrip reusable. |
| 🔁 **Banyak model** | Ganti model kapan pun lewat `/model`. |

Satu core agent, tiga antarmuka:

- **CLI** — chat di terminal
- **Bot Telegram**
- **API** (FastAPI) — sekaligus bisa dipakai sebagai **library** Python

---

## 🚀 Pasang — satu perintah

Installer akan memeriksa Python, memeriksa kecocokan sistem (OS, RAM, ruang
disk ±3,7 GB, internet) dan menampilkan Ketentuan & Kebijakan sebelum
memasang apa pun, lalu memasang perintah global `bagas-ai`, mengatur PATH,
dan menuntun proses **login**.

**Linux / macOS / Git-Bash**
```bash
curl -fsSL https://raw.githubusercontent.com/ahmadadptr001/bagas-ai/master/install.sh | bash
```

**Windows (PowerShell)**
```powershell
irm https://raw.githubusercontent.com/ahmadadptr001/bagas-ai/master/install.ps1 | iex
```

> Sudah punya foldernya? Jalankan dari dalam proyek: `bash install.sh`
> (atau `./install.ps1` di PowerShell).

**Termux (Android)**
```bash
pkg install git
git clone https://github.com/ahmadadptr001/bagas-ai
cd bagas-ai
bash install-termux.sh
```
Installer Termux memasang paket `pkg` (Python, Pillow, numpy, psutil,
Tesseract), dependensi murni-Python dari `requirements-termux.txt`, lalu
binary **OpenCode Android aarch64** dari `guysoft/opencode-termux`. `install.sh`
otomatis beralih ke jalur ini bila mendeteksi Termux.

Yang sengaja tidak tersedia di Android/bionic:

- **Playwright/Chromium** — otomasi browser dan model `web/*` tidak jalan;
  model berjalan lewat CLI OpenCode.
- **Ollama/Gemma vision & BLIP** — vision lokal digantikan model yang bisa
  melihat gambar lewat chat.
- **faster-whisper/sounddevice** — mode `/voice` kontinu tidak tersedia. Dikte
  (F4 / `/voice tekan`) memakai mesin STT Android `termux-speech-to-text`.
- **PyMuPDF, openai, pydantic, fastapi, mcp** — pratinjau PDF dan perintah
  `bagas-ai api`/`mcp` tidak terpasang. Chat, Telegram, berkas, screenshot,
  OCR, notifikasi, clipboard, dan suara TTS Android tetap berjalan.
- **ddgs/primp** — pencarian web tidak tersedia karena `primp` belum punya
  wheel untuk Android/bionic.

Untuk dikte, notifikasi, clipboard, getar, dan membuka berkas, pasang paket
`termux-api` **dan** aplikasi **Termux:API** dari F-Droid.

Menjalankan installer kembali akan memakai paket, browser, model suara, dan
model gambar yang sudah siap. Unduhan sumber disimpan di `~/.bagasai/downloads`;
output teknis pemasangan ada di `~/.bagasai/logs`. Installer memakai sumber
yang tersimpan; gunakan `bagas-ai update` untuk mengambil versi aplikasi terbaru.

Klik file pada sidebar untuk membuka editor dengan warna sintaks. Gambar dan
PDF dibuka dalam jendela pratinjau; PDF mendukung navigasi halaman serta mode
teks/visual. Dokumen Office, arsip, dan media memiliki pratinjau hanya-baca.
Tombol **Buka** memakai aplikasi bawaan perangkat untuk format yang didukung.

<details>
<summary>Pasang manual (tanpa installer)</summary>

```bash
pip install -e .     # dari folder proyek
bagas-ai login        # masukkan API key
```

**Windows — jika `bagas-ai` tidak dikenali:** tambahkan folder `Scripts` Python
ke **Environment Variables → Path** (user), lalu buka terminal baru.
</details>

---

## 🔑 Login

Installer menjalankan wizard login otomatis. Kapan pun bisa diulang:

```bash
bagas-ai login
```

Wizard akan:

1. Menanyakan apakah mau **menghubungkan Telegram**; jika ya, minta token
   [@BotFather](https://t.me/BotFather) dan memvalidasinya juga.
2. Menyimpan semuanya secara aman ke config global.

> Tidak ada API key yang diminta: model yang tersedia berjalan gratis lewat
> CLI OpenCode atau lokal lewat Ollama. Config global tersimpan di
> `~/.bagasai/` (Windows: `C:\Users\<nama>\.bagasai\`).

### Model gratis: OpenCode CLI dan Ollama lokal

Jalur utama **gratis TANPA API key** adalah CLI `opencode run`. Syaratnya cuma
satu: binary `opencode` ada di PATH (`npm i -g opencode-ai`). Katalog `/model`
mengikuti daftar hidup `opencode models` — hanya model provider `opencode/*`
yang ditampilkan; provider lain diabaikan. Daftar disegarkan saat `/model`
dibuka, jadi model baru langsung muncul tanpa restart.

Katalog juga menampilkan **`bagasai (bawaan)`** bila server Ollama hidup dan
model `bagasai` sudah dibuat. Model ini adalah hasil fine-tuning Qwen3-8B
milik proyek ini; panduan membuat dan memasangnya ada di
[`fine-tuning/KAGGLE.md`](fine-tuning/KAGGLE.md). Bila model vision 2B
`bonsai-2:2b` juga terpasang (`ollama pull bonsai-2:2b`), ia muncul sebagai
**`bonsai-2:2b (vision)`** — ringan, bisa menerima gambar, dan cocok untuk
tugas singkat; untuk tugas agen sehari-hari tetap pilih bagasai atau
`opencode/*`. Bila model lokal belum ada, katalog tetap memakai `opencode/*`
tanpa menimpa preferensi.

```bash
npm i -g opencode-ai
opencode models             # lihat katalog yang tersedia
bagas-ai                    # lalu pilih lewat /model
```

Setiap giliran memakai `opencode run --format json --thinking`. Flag
`--thinking` WAJIB: tanpa itu CLI tidak memancarkan event `reasoning`, dan
blok **💭 pikiran** di TUI/CLI tidak akan pernah terisi. Dengan flag itu,
pikiran model mengalir realtime ke `ThinkingBlock` (buka/tutup dengan klik di
TUI atau Tab di CLI) sebelum jawaban final.

Akses anonim tetap mempunyai kuota bersama/per-IP. Jika Zen membalas HTTP 429
`FreeUsageLimitError`, itu berarti kuota gratis jaringan tersebut sedang habis,
bukan kerusakan tool. Bagas-AI menampilkan penyebab ini secara spesifik dan
tidak mengulang request yang sama terus-menerus. Tunggu kuota tersedia, atau
pakai kredensial akun lewat `OPENCODE_API_KEY`.

Ingin kuota pribadi alih-alih kuota anonim per-IP? `OPENCODE_API_KEY`
opsional: ambil gratis di **https://opencode.ai/auth**, lalu tulis
`OPENCODE_API_KEY=...` di `~/.bagasai/.env` — atau cukup jalankan
`opencode auth login` bila CLI opencode terpasang (bagas-ai membaca key-nya
otomatis dari auth.json CLI itu).

Model API NVIDIA dan OpenRouter sudah dihapus dari katalog. Sisa kode
penyedianya hanya jaring pengaman lama di `llm.py`/`config.py`.

---

## ▶️ Jalankan

```bash
bagas-ai              # chat di terminal (default)
bagas-ai --resume     # lanjutkan percakapan terakhir di folder ini
bagas-ai login        # masukkan / ganti API key (+ Telegram)
bagas-ai update       # cek & terapkan pembaruan dari GitHub
bagas-ai telegram     # bot Telegram
bagas-ai api          # server API di http://localhost:8000
bagas-ai help         # bantuan
```

### Perintah dalam chat

`/menu` `/model` `/effort` `/live` `/video` `/stream` `/mic` `/voice` `/image`
`/new` `/delete` `/reset` `/memory` `/scripts` `/clear` `/update` `/help` `/exit`

`/live on` hanya dapat diaktifkan jika model terpilih mendukung vision dan
jalur lampiran gambar. Selama aktif, bagas-ai mengambil satu screenshot tepat
sebelum setiap pertanyaan biasa dikirim; `/live off` menghentikannya dan
menghapus screenshot sementara. `/video` mempunyai perilaku yang sama.

`/mic on` membacakan kabar proses dan jawaban akhir; gunakan `/mic tes` untuk
memeriksa suara. Tekan `F4` atau jalankan `/voice` untuk
membuka layar voice dengan orb besar yang bergerak saat mendengar maupun saat
AI berbicara. Bicara langsung tanpa menyebut “bagas ai”; jeda sunyi menutup
satu ucapan dan mengirimnya. `Esc` atau tombol `⌵` menutup layar sekaligus
mikrofon. Transkrip pengguna dan jawaban AI tetap dicatat di chat utama—layar
voice hanya menampilkan animasi. Mikrofon selalu mati pada sesi baru.
Audio Windows diambil lewat WASAPI pada sample rate asli perangkat, kemudian
SoXR menjaga kontinuitas dan menyaring alias sebelum audio diubah ke 16 kHz.
WebRTC meredam bising dan mengatur gain; Silero mendeteksi ucapan per 32 ms.
Di Windows, referensi keluaran WASAPI dipakai WebRTC AEC untuk membatalkan
gema speaker. Input sistem seperti Stereo Mix tidak dipilih sebagai mikrofon.
Jika AEC tidak tersedia, mikrofon dijeda selama TTS untuk mencegah jawaban
masuk lagi sebagai prompt. Efektivitasnya tetap bergantung pada perangkat dan ruangan.
Whisper membaca ulang hasil yang meragukan dengan penyaringan ucapan tambahan.
Model Whisper `small` (±460 MB) wajib diunduh dan diuji
saat instalasi maupun pembaruan; ukurannya diatur lewat `VOICE_STT_MODEL`.
`VOICE_STT_LANGUAGE=id` mengutamakan bahasa Indonesia; `auto` mendeteksi bahasa.
`VOICE_INPUT_DEVICE` dapat diisi nama atau nomor mikrofon tertentu.

`/help` menampilkan perintah utama; `/help semua` membuka daftar lengkap.
Autocomplete `/` memuat perintah aktif yang sering dipakai; daftar bisa digulir
dan `/effort` hanya ditawarkan jika model mendukungnya.
Hasil tool dan penalaran dapat dibuka dengan klik. Perubahan file tampil
langsung sebagai kartu diff dengan nomor baris lama/baru dan statistik perubahan.
Hasil tool memperlihatkan dua baris awal; klik chevron untuk membuka atau
menciutkan hasilnya. Drop gambar menambahkan lampiran pada draf yang ada;
pratinjau dan tombol hapus tersedia pada baris lampiran. Menghapus penanda
`[foto]` dari draf juga melepas lampiran dan preview-nya. Baris lampiran tetap
ringkas; klik untuk melihat thumbnail tanpa memenuhi area percakapan.
Penalaran memakai satu baris saat tertutup dan viewport 2–3 baris saat dibuka.
Gulir pada area penalaran untuk membaca lanjutannya. Penalaran dari beberapa
tahap disimpan dalam satu entri, sehingga tidak memenuhi footer atau riwayat.
Loading memakai satu baris status dengan animasi kecil dan waktu tunggu bila
ruang cukup. `Esc` menutup menu/popup teratas; pembatalan menu memulihkan draf
tanpa menghentikan tugas agen. Editor tetap melindungi perubahan yang belum disimpan.
Untuk penulisan OpenCode, versi lama diambil dari file yang telah dibaca pada
giliran tersebut atau metadata diff; versi yang tidak tersedia tidak direkayasa.
Popup `/btw` memakai tema chat, mendukung Markdown, dan menjaga draf saat
menunggu jawaban. Jika OpenCode berhenti setelah pemeriksaan saja atau keluarannya
terpotong, kelanjutannya memakai ID sesi yang sama dengan batas pengingat.

Tombol `ϟ` dan `/effort` membaca varian dari katalog OpenCode lokal. Pilihan
tersimpan dan dipakai mulai pesan berikutnya, lewat `model#variant` pada V2
atau `--variant` pada V1. Model tanpa varian tetap memakai setelan bawaannya.

`/image "path gambar.png"` membuka gambar langsung melalui Python/Pillow di
laptop dan menampilkan format, dimensi, frame, transparansi, warna dominan,
kecerahan, sketsa luminans, QR (jika OpenCV tersedia), serta OCR (Tesseract;
di Windows dipasang otomatis oleh installer & `bagas-ai update` lewat winget).
Tidak ada byte gambar yang dikirim ke provider.
Tool agent dengan perilaku yang sama bernama `read_image_local`. Karena ini
bukan model vision lokal, pengenalan objek atau makna adegan yang mendalam tetap
memerlukan model vision dan lampiran gambar.

---

## 🧩 Pakai sebagai API / library

**Panggil server API:**
```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d "{\"message\": \"Cari berita AI terbaru\", \"session_id\": \"u1\"}"
```

**Sebagai library Python:**
```python
import sys; sys.path.insert(0, "src")
from agent import Agent

agent = Agent()
print(agent.run("Hitung 15% dari 2.400.000 dan jelaskan caranya"))
```

> Mode pengembangan tanpa install: `python run.py [chat|telegram|api]`.

---

## 🧠 Konteks kerja & pengujian (tanpa baca ulang)

Tiga tool bawaan yang membuat AI bekerja lebih efektif di proyek ini:

- **`kerja_terakhir()`** — ingat kembali apa yang barusan dilakukan sesi ini
  (setiap tool call tercatat otomatis di worklog), **tanpa membaca ulang berkas**.
  `catat_kerja("...")` menambah catatan sadar (penyebab error, keputusan desain).
- **`sasaran(tugas)`** — hitung berkas paling relevan untuk satu tugas (dari
  peta proyek + kata kunci) lengkap dengan alasannya, supaya AI tidak membuka
  berkas asal-asalan.
- **Verifikasi mandiri** — tool bantu `test_function` / `validate_project` /
  `run_tests` / `web_preview` DIHAPUS; AI wajib menemukan sendiri cara cek &
  menjalankan proyek (`run_command` / `run_python` / `take_screenshot`),
  layaknya tester. `read_file` selalu mengirim isi segar
  (anti-baca-ulang dilepas — model bebas membaca ulang bila perlu).

---

## 🎯 Server MCP — sasaran tepat untuk AI

`bagas-ai mcp` menjalankan server **MCP** (Model Context Protocol, transport
stdio) yang menegakkan dua disiplin kerja saat AI menangani proyek ini:

1. **Sasaran tepat** — tool `sasaran(tugas)` menghitung berkas yang relevan
   untuk tugas itu (dari peta proyek + kata kunci) lengkap dengan alasannya,
   jadi AI langsung tahu berkas mana yang boleh disentuh, bukan menebak.
2. **Tidak asal buka file** — begitu `sasaran` dipanggil, `baca` MENOLAK
   berkas di luar daftar; perpanjangan hanya lewat `perluas_sasaran` dengan
   alasan. (Anti-baca-ulang dilepas: isi selalu segar, model bebas membaca
   ulang bila perlu.)

Server ini memakai mesin yang sama dengan agent (peta proyek `projectindex`,
batas folder aman `workspace`, logika `read_file`), jadi perilakunya konsisten.

**Jalankan:**
```bash
bagas-ai mcp
```

**Hubungkan dari klien MCP** (mis. Claude Desktop → Settings → Developer →
Edit Config):
```json
{
  "mcpServers": {
    "bagas-ai": {
      "command": "bagas-ai",
      "args": ["mcp"]
    }
  }
}
```

Tool yang tersedia: `sasaran(tugas)` · `perluas_sasaran(paths, alasan)` ·
`sasaran_aktif()` · `tutup_sasaran()` · `baca(path, ...)` · `cari(query)` — plus
resource `peta://proyek` (peta proyek) dan `peta://sasaran` (sasaran aktif).

---

## ⚙️ Konfigurasi

Semua opsional — model aktif tidak membutuhkan API key. Disimpan di
`~/.bagasai/.env`.

| Variabel | Keterangan |
|---|---|
| `CHAT_MODEL` | Model chat default (`local/bagasai` bila Ollama siap; bila belum, otomatis jatuh ke `opencode/big-pickle`). Ganti kapan pun lewat `/model`. |
| `OLLAMA_HOST` | Alamat server Ollama (default `http://127.0.0.1:11434`). |
| `OLLAMA_MODEL` | Nama model Ollama untuk `local/bagasai` (default `bagasai`). |
| `OLLAMA_READ_TIMEOUT` | Batas baca streaming Ollama (default 300 detik; CPU bisa lebih lambat). |
| `OPENCODE_API_KEY` | Opsional — hanya untuk kuota akun/cadangan HTTP. Jalur utama lewat CLI `opencode run` tanpa key. |
| `BAGASAI_TTFT_TIMEOUT` | Batas baca streaming penyedia API (default 300 detik). |
| `CONNECTOR_BROWSER_CHANNEL` | Browser yang dipakai connector: `brave` (default), `chrome`, `chrome-beta`, `msedge`. Kalau yang diminta belum terpasang, browser asli lain dipakai otomatis. Tiap browser punya profil login sendiri, jadi berganti berarti login ulang. |
| `VOICE_JANGKAUAN` | Seberapa jauh mikrofon `/voice` boleh mendengar: `jauh` (default — bisa dari kasur / ruangan sebelah), `normal`, `dekat`. Ukur dari tempat dudukmu sendiri lewat `/voice jangkau`. |
| `VOICE_STT_MODEL` | Model Whisper untuk `/voice`: `tiny` (±75 MB, tercepat), `base`, `small` (default, ±460 MB), `medium` (±1,5 GB). |
| `VISION_MODEL` | Model untuk analisis gambar. |
| `TELEGRAM_BOT_TOKEN` | Token bot untuk mode `telegram`. |
| `MAX_TOOL_ITERATIONS` | Batas loop tool per giliran (default 8). |
| `ALLOW_CODE_EXEC` | `true`/`false` — aktifkan eksekusi kode. |
| `CODE_EXEC_TIMEOUT` | Timeout eksekusi kode (detik). |

---

## 🗑️ Mencopot

```bash
bagas-ai uninstall
```

Menghapus **paket** dan **seluruh data** di `~/.bagasai` sekaligus: sesi
percakapan, memory jangka panjang, script memory, profil login browser, dan
`.env`. Berkas proyekmu sendiri tidak disentuh. Ada konfirmasi (ketik `HAPUS`);
lewati dengan `--yes`.

| Opsi | Efek |
|---|---|
| `--yes` / `-y` | Jangan tanya konfirmasi |
| `--data-only` | Hapus data saja, paket tetap terpasang |
| `--keep-data` | Copot paket saja, data tetap disimpan |

> **`pip uninstall bagasai` tidak menghapus datamu.** Bukan kelalaian: pip
> memang **tidak punya hook uninstall** — saat mencopot, ia hanya menghapus
> berkas yang tercatat di RECORD paket dan tak menjalankan kode apa pun dari
> paket itu (wheel melarangnya). Karena `~/.bagasai` berada di luar RECORD,
> folder itu selalu tertinggal. `bagas-ai uninstall` ada justru untuk
> menutup celah tersebut. Kalau paket sudah terlanjur dicopot lewat pip,
> hapus manual: `rm -rf ~/.bagasai` (Windows: `Remove-Item -Recurse -Force
> $HOME\.bagasai`).

Pencopotan paket berjalan **beberapa detik setelah perintah selesai** lewat
proses pendamping — pip tak bisa menghapus `bagasai.exe` selagi ia dipakai
menjalankan perintah ini. Hasilnya ditulis ke `bagasai_uninstall.log` di
folder TEMP.

---

## 🔒 Keamanan

- Tool file & shell **dibatasi ke folder kerja** (mitigasi path traversal).
- Berkas **di luar** folder kerja butuh **izinmu** — lihat bagian di bawah.
- Eksekusi kode punya **timeout** dan bisa **dimatikan** (`ALLOW_CODE_EXEC=false`).
- File `.env` (berisi key) sudah masuk `.gitignore` — **jangan pernah di-commit**.

### 🛡️ Izin akses folder luar

bagas-ai hanya menyentuh **folder proyek** (folder terminal saat dipanggil) dan
folder konteks yang kamu tambahkan lewat `add-dir`. Begitu ia butuh berkas di
luar itu, kamu ditanya lebih dulu:

```
╭──────────────────────────────────────────────────
│
│  Izinkan bagas-ai MENULIS di luar folder proyek?
│  C:\Users\kamu\Downloads\aset\logo.png
│
│  ❯ 1. Izinkan sekali ini saja
│    2. Izinkan folder ini selama sesi
│    3. Izinkan permanen (jadikan folder konteks)
│    4. Tolak
╰──────────────────────────────────────────────────
```

Pertanyaannya menyebut **tindakannya** (membaca / MENULIS / MENGHAPUS) dan
jawabannya diingat **per folder**, jadi kamu tak ditanya berulang untuk folder
yang sama. Penolakan juga diingat — agent tak bisa menghujanimu dengan
pertanyaan yang sama. Kalau tak ada yang bisa ditanya (mode `api`), jawabannya
otomatis **tolak**, bukan izinkan.

Mau tanpa gangguan?

```bash
bagas-ai --skip-permissions      # semua folder boleh, tanpa konfirmasi
```

> Flag ini membuang lapisan pengaman: satu langkah keliru bisa menulis atau
> menghapus di mana saja di laptopmu. Selama aktif, statusnya tampil merah di
> banner sesi. Untuk permanen (termasuk mode `telegram`/`api`), set
> `BAGASAI_SKIP_PERMISSIONS=true` di `~/.bagasai/.env`.

---

## 🗂️ Struktur

```
src/agent/
  config.py      # baca .env & path config
  llm.py         # klien model tanpa retry otomatis
  core.py        # Agent: loop tool-calling
  memory.py      # riwayat percakapan
  prompts.py     # system prompt
  tools/         # web_search, files, shell, vision
  interfaces/    # cli, telegram_bot, api
  __main__.py    # dispatcher perintah `bagas-ai`
pyproject.toml   # definisi perintah global
run.py           # entry point mode pengembangan
```

---

## ➕ Menambah tool baru

Buat fungsi dengan dekorator `@tool` di `src/agent/tools/`, lalu import di
`src/agent/tools/__init__.py`. Skema untuk model dibuat **otomatis** dari
type hints + docstring — tak perlu menulis JSON manual.
