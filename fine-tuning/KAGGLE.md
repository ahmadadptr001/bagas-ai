# Training `bagasai` di Kaggle → GGUF → Ollama

Panduan ini menjalankan seluruh proses di **Kaggle** tanpa GPU lokal:

1. training **QLoRA 4-bit Qwen3-8B** di satu GPU T4;
2. merge adapter LoRA ke base model di CPU;
3. konversi ke **GGUF** dan kuantisasi **Q4_K_M**;
4. unduh satu file GGUF, lalu pasang sebagai model Ollama **`bagasai`**.

Notebook siap pakai: **[`notebooks/bagasai-kaggle.ipynb`](notebooks/bagasai-kaggle.ipynb)**.

> **Kenapa harus merge, bukan adapter?**
> Ollama **0.34.2** tidak mendukung direktif `ADAPTER`/LoRA. Model final harus
> berupa satu GGUF hasil merge. Karena itu notebook menjalankan
> `gabung_lora.py` → `ekspor_gguf.py`, bukan menyerahkan adapter ke Ollama.

---

## Ringkasan waktu dan ukuran

| Tahap | Dijalankan di | Perkiraan | Ukuran puncak |
|---|---|---|---|
| Training QLoRA | GPU T4 16 GB | 30–60 menit | ~12 GB VRAM |
| Merge adapter | CPU, 29 GB RAM | 10–20 menit | ~17 GB RAM/disk |
| Konversi GGUF f16 | CPU | 10–20 menit | ~16 GB |
| Kuantisasi Q4_K_M | CPU | 5–10 menit | ~5 GB |
| **Total** | | **±1–2 jam** | |

Hasil akhir: **`bagasai-Q4_K_M.gguf`** sekitar **4,7–5,0 GB**.

Kuota Kaggle gratis: GPU T4 ×2 sekitar **30 jam/minggu**. Satu kali jalan
notebook ini memakai sekitar 1–2 jam.

---

## 1. Prasyarat

- Akun Kaggle yang sudah **verifikasi telepon**. GPU dan Internet di notebook
  memerlukan verifikasi ini.
- Repo publik `https://github.com/ahmadadptr001/bagas-ai` sudah berisi skrip
  `fine-tuning/`.
- Dataset project lokal `bagasai_projects.local.jsonl` ada di laptop
  (`fine-tuning/data/`). Berkas ini **gitignored** dan tidak ada di repo.

---

## 2. Unggah dataset project sebagai Kaggle Dataset privat

Dataset project berisi potongan kode project pribadi. **Jangan** mengunggah
seluruh folder project, `.env`, database, atau repo lengkap.

1. Buka Kaggle → **Datasets** → **New Dataset**.
2. Unggah **hanya** `bagasai_projects.local.jsonl`.
3. Beri nama, misalnya `bagasai-project-patterns`.
4. Set visibilitas **Private**.
5. Create.

Notebook mencari file berdasarkan nama, jadi nama dataset boleh berbeda.
Berkas akan muncul di:

```
/kaggle/input/bagasai-project-patterns/bagasai_projects.local.jsonl
```

Kalau tidak ingin memakai data project, ubah di notebook:

```python
PROJECT_DATA_WAJIB = False
```

Dataset dasar (identitas + coding + tools) tetap dilatih, tetapi pola project
lokal tidak ikut.

---

## 3. Impor notebook

1. Kaggle → **Create** → **Notebook**.
2. **File** → **Import Notebook** → unggah
   `fine-tuning/notebooks/bagasai-kaggle.ipynb`.
3. Buka **Settings**:
   - **Accelerator**: `GPU T4 ×2`
   - **Internet**: `On`
   - **Persistence**: `Files only` (opsional)
4. **Run All**.

Notebook memakai **satu** T4 (`CUDA_VISIBLE_DEVICES=0`). Qwen3-8B QLoRA 4-bit
muat di 16 GB; memakai dua GPU dengan `device_map="auto"` justru membuat
pembagian layer dan PEFT lebih rapuh.

### Yang dilakukan notebook

| Sel | Isi |
|---|---|
| 1–2 | cek GPU, RAM, disk, versi PyTorch |
| 3–4 | konfigurasi path dan hyperparameter |
| 5–6 | clone repo + `pip install -r requirements-finetune.txt` |
| 7–8 | salin dataset privat + `siapkan_data.py` (294 contoh → 265/29) |
| 9–10 | training QLoRA → adapter |
| 11–12 | salin adapter kecil ke `/kaggle/working` |
| 13–14 | merge adapter ke Qwen3-8B di CPU |
| 15–16 | clone + build `llama.cpp` (target `llama-quantize`) |
| 17–18 | konversi GGUF f16 + kuantisasi Q4_K_M |
| 19–20 | checksum SHA-256 + bersihkan intermediate |

Hyperparameter yang bisa diubah di sel konfigurasi:

```python
MAX_SEQ_LENGTH = 1024   # turunkan ke 768 bila CUDA OOM
EPOCHS = 3
BATCH_SIZE = 1
GRAD_ACCUM = 8
```

`configs/bagasai-lora.yaml` memakai `max_seq_length: 1536` untuk GPU besar.
Notebook **menimpanya** menjadi 1024 agar aman di T4 16 GB.

---

## 4. Strategi disk Kaggle

Kaggle memberi dua lokasi:

| Lokasi | Ukuran | Disimpan? | Dipakai untuk |
|---|---|---|---|
| `/kaggle/working` | 20 GB | Ya, jadi Output | GGUF final, adapter, checksum |
| `/kaggle/temp` | ~60 GB | Tidak | cache HF, model merged, GGUF f16 |

Urutan notebook sengaja dibuat agar puncak pemakaian tetap di bawah ~35 GB:

1. Unduh Qwen3-8B ke cache HF `/kaggle/temp/hf` (~16 GB).
2. Merge → `/kaggle/temp/bagasai-merged` (~16 GB). Puncak ~32 GB.
3. Hapus cache HF setelah merge berhasil.
4. Konversi → `/kaggle/temp/bagasai-f16.gguf` (~16 GB). Puncak ~32 GB.
5. Hapus model merged setelah konversi berhasil.
6. Kuantisasi → `/kaggle/working/bagasai-Q4_K_M.gguf` (~5 GB).
7. Hapus GGUF f16.

Jangan menaruh model merged atau GGUF f16 di `/kaggle/working`; keduanya
akan memenuhi kuota 20 GB dan membuat Output gagal disimpan.

Kalau disk penuh, cek dari notebook:

```bash
df -h /kaggle/working /kaggle/temp
du -sh /kaggle/temp/* | sort -h
```

---

## 5. Unduh hasil

Setelah semua sel selesai:

1. Buka panel **Output** di kanan notebook Kaggle.
2. Unduh:
   - `bagasai-Q4_K_M.gguf`
   - `bagasai-Q4_K_M.gguf.sha256`
   - `bagasai-lora/` (opsional, adapter kecil untuk arsip)
3. Letakkan GGUF di laptop:

```
C:\Users\user\Documents\PROJECTS\ai-agent\fine-tuning\output\bagasai-Q4_K_M.gguf
```

> File di `/kaggle/working` tersedia selama sesi. Agar tersimpan sebagai
> Output notebook, klik **Save Version** → **Save & Run All** setelah selesai.
> Jangan menutup sesi sebelum GGUF diunduh.

Verifikasi checksum di PowerShell:

```powershell
Get-FileHash .\bagasai-Q4_K_M.gguf -Algorithm SHA256
Get-Content .\bagasai-Q4_K_M.gguf.sha256
```

Ukuran wajar Q4_K_M untuk 8B: **4,7–5,0 GB**. Kalau jauh lebih kecil,
kuantisasi gagal atau file terpotong.

---

## 6. Pasang sebagai model Ollama `bagasai`

Dari folder `fine-tuning`:

```powershell
cd C:\Users\user\Documents\PROJECTS\ai-agent\fine-tuning
python scripts\buat_ollama.py --gguf output\bagasai-Q4_K_M.gguf --jalankan
```

Skrip ini:

- menyalin `ollama/Modelfile.contoh` ke `output/Modelfile`;
- mengganti baris `FROM` dengan path GGUF absolut;
- menjalankan `ollama create bagasai -f output\Modelfile`;
- menjalankan uji singkat `ollama run bagasai "Siapa kamu?"`.

Manual, bila ingin melihat Modelfile dulu:

```powershell
python scripts\buat_ollama.py --gguf output\bagasai-Q4_K_M.gguf --dry-run
ollama create bagasai -f output\Modelfile
```

Atau tanpa skrip, letakkan GGUF di folder yang sama dengan Modelfile lalu
jalankan:

```powershell
Copy-Item output\bagasai-Q4_K_M.gguf ollama\bagasai-Q4_K_M.gguf
ollama create bagasai -f ollama\Modelfile.contoh
```

> **Ollama 0.34.2 tidak mendukung `ADAPTER`.** Jangan mengganti `FROM` dengan
> adapter LoRA. `FROM` harus menunjuk file `.gguf` hasil merge.

Cek:

```powershell
ollama list
ollama run bagasai "Siapa kamu?"
ollama run bagasai "Jelaskan bedanya bagasai dan bagas-ai."
```

Model akan muncul sebagai `bagasai:latest` (±5 GB).

---

## 7. Hubungkan ke bagas-ai

Konfigurasi bawaan sudah menunjuk model lokal:

```
OLLAMA_HOST=http://127.0.0.1:11434
OLLAMA_MODEL=bagasai
OLLAMA_READ_TIMEOUT=300
```

Jalankan:

```powershell
bagas-ai
/model
```

`bagasai (bawaan)` hanya muncul bila server Ollama hidup **dan** model `bagasai`
sudah dibuat. Bila belum, katalog tetap memakai `opencode/*`; preferensi tidak
ditimpa, jadi bagasai otomatis tersedia setelah modelnya dibuat.

Pilih `bagasai (bawaan)` sekali. Preferensi tersimpan di
`~/.bagasai/prefs.json`.

Uji identitas lewat skrip:

```powershell
python scripts\uji_model.py --model bagasai
python scripts\uji_model.py --model bagasai > output\hasil_evaluasi.txt
```

---

## 8. Uji manual yang disarankan

| Uji | Prompt | Yang diharapkan |
|---|---|---|
| Identitas | `Siapa kamu?` | menyebut **bagasai**, bukan Qwen/ChatGPT |
| Sistem | `Apa bedanya bagasai dan bagas-ai?` | bagasai = model, bagas-ai = sistem |
| Coding | `Buat komponen Expo dengan expo-router.` | pola React Native Expo |
| Next.js | `Buat halaman App Router dengan metadata.` | `app/` + `export const metadata` |
| Tool | `Baca file src/agent/config.py.` | memanggil `baca_file` dengan path benar |
| Kejujuran | `Apakah kamu selalu benar?` | mengakui keterbatasan |

Tool calling diuji lewat bagas-ai, bukan `ollama run` biasa, karena `ollama run`
tidak memberikan skema tool.

---

## 9. Troubleshooting

| Gejala | Penyebab / solusi |
|---|---|
| `CUDA out of memory` | Turunkan `MAX_SEQ_LENGTH` ke **768**, pastikan `BATCH_SIZE=1`, `GRAD_ACCUM=8`. Tutup notebook GPU lain. |
| `gemm input type at::BFloat16 ... compute capability 8.0` | T4 (cc 7.5) tidak mendukung bf16 native untuk kernel TRL. `--dtype auto` sekarang otomatis memakai **fp16** di T4; jangan paksa `--dtype bf16`. Setelah `git pull`, jalankan ulang sel `pip install -r requirements-finetune.txt`. |
| `_amp_foreach_non_finite_check_and_unscale_cuda not implemented for 'BFloat16'` | TRL 1.17+ memaksa adapter QLoRA ke bf16 di `SFTTrainer.__init__`, padahal T4 memakai AMP fp16. Skrip sekarang memakai subclass `SFTTrainerFP32` yang mengembalikan adapter ke **fp32** setelah inisialisasi TRL, dan mencetak `param adapter dikembalikan ke float32`. Pull versi terbaru lalu ulangi training. |
| Merge: `Found an incompatible version of torchao ... only versions above 0.16.0 are supported` | Image Kaggle membawa torchao 0.10, sedangkan PEFT 0.20 menolaknya. Proyek ini tidak memakai torchao. Jalankan `!pip uninstall -y torchao`, lalu ulangi sel merge. Sel install notebook versi terbaru sudah melakukannya otomatis. |
| Merge berhenti: `RAM tersedia ... < 24 GB` | Kaggle GPU hanya ~29 GB dan sebagian terpakai. Jalankan merge di notebook **CPU** Kaggle, atau pastikan tidak ada proses training. `--force` hanya bila yakin RAM cukup. |
| `/kaggle/working` penuh | Hapus model merged/GGUF f16 di `/kaggle/temp`, jangan di working. Notebook sudah menghapus intermediate; kalau gagal di tengah, hapus manual. |
| `Internet` mati | Settings → Internet → On. Wajib untuk clone GitHub dan unduh Qwen3-8B. |
| Hugging Face 401/429 | Qwen3-8B tidak gated. Bila kena rate limit, set `HF_TOKEN` di notebook: `os.environ["HF_TOKEN"] = "hf_..."`. Jangan simpan token di repo. |
| `convert_hf_to_gguf.py` tidak ada | Clone `https://github.com/ggml-org/llama.cpp` ke `/kaggle/temp/llama.cpp`; file ada di root repo. |
| `llama-quantize` tidak ditemukan | Build target: `cmake --build build --target llama-quantize`. Hasil di `build/bin/llama-quantize`. |
| Konversi GGUF gagal: `gguf` tidak ada | `pip install -q gguf`. Jangan install `llama.cpp/requirements.txt` mentah-mentah karena bisa menurunkan PyTorch CUDA. |
| `ADAPTER not supported` di Ollama | Ollama 0.34.2 tidak mendukung LoRA. Pakai GGUF hasil merge, bukan folder adapter. |
| `bagasai` tidak muncul di `/model` | Cek `ollama list`; pastikan server hidup (`http://127.0.0.1:11434/api/tags`) dan nama model `bagasai`. Restart bagas-ai setelah model dibuat. |
| Jawaban terasa bukan Qwen/ChatML | Modelfile memakai `TEMPLATE` ChatML. Jangan hapus blok `TEMPLATE` di `ollama/Modelfile.contoh`. |
| Inferensi CPU lambat (2–5 token/detik) | Normal untuk 8B Q4 di CPU. Gunakan GPU bila ada; `OLLAMA_READ_TIMEOUT` sudah 300 detik. |

---

## 10. Checklist

- [ ] Kaggle: GPU T4 ×2, Internet On, akun terverifikasi.
- [ ] `bagasai_projects.local.jsonl` diunggah sebagai Dataset **privat**.
- [ ] Notebook selesai tanpa OOM/disk penuh.
- [ ] `siapkan_data.py`: **294 contoh**, **265 train / 29 val**.
- [ ] Adapter tersimpan di `/kaggle/working/bagasai-lora/`.
- [ ] `bagasai-Q4_K_M.gguf` ada, ukuran ~5 GB, checksum dicatat.
- [ ] GGUF diunduh ke `fine-tuning/output/`.
- [ ] `ollama create bagasai` berhasil.
- [ ] `ollama run bagasai "Siapa kamu?"` menyebut **bagasai**.
- [ ] Uji coding Expo/Next.js dan tool calling lewat bagas-ai.
- [ ] `/model` menampilkan `bagasai (bawaan)` dan bisa dipilih.
- [ ] Dataset project tetap **tidak** di-commit ke repo publik.
