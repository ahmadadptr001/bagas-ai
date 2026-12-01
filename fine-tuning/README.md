# Fine-tuning `bagasai` — model default bagas-ai

Folder ini berisi pipeline fine-tuning untuk menghasilkan model **bagasai**:
model lokal default bagas-ai yang menjelaskan bahwa sistem ini bernama
**bagas-ai** dan modelnya bernama **bagasai**.

Base model: **Qwen3-8B** (Apache 2.0, ~8,19B parameter).
Metode: **LoRA / QLoRA 4-bit** dengan `transformers` + `peft` + `trl`.
Hasil akhir: adapter LoRA → model merged → GGUF → model Ollama bernama
`bagasai`.

> **Nama model hasil fine-tuning adalah `bagasai`, bukan Qwen.** Qwen3-8B
> hanya model dasar. System prompt dan dataset identitas tidak menyebut Qwen;
> Qwen hanya muncul saat pengguna bertanya tentang model dasar atau lisensi.

> Status: dataset, harvester project, dan seluruh skrip pipeline sudah siap.
> Model belum dilatih karena laptop ini **tidak punya GPU/CUDA**
> (RAM 14,4 GB). Training 8B harus dijalankan di GPU, misalnya Kaggle
> (lihat `KAGGLE.md`).
>
> Dataset saat ini: **294 contoh valid** (100 identitas, 60 coding,
> 71 tool calling, 63 pola project lokal), split **265 train / 29 val**,
> plus **51 prompt eval**. `configs/bagasai-lora.yaml` memakai
> `max_seq_length` **1536**; notebook Kaggle menurunkannya ke **1024** agar
> muat di T4 16 GB.
>
> Dataset project **lokal dan gitignored**: 13 project terpilih,
> 63 contoh Q&A. Jangan pernah meng-commit `data/bagasai_projects.local.jsonl`.

---

## 1. Kenapa Qwen3-8B?

| Kandidat | Param | Unduhan HF | Lisensi | Catatan |
|---|---:|---:|---|---|
| **Qwen3-8B** | 8,19B | 5,6 jt | Apache 2.0 | Pilihan utama: reasoning + coding seimbang |
| Qwen3-4B | 4,02B | 2,9 jt | Apache 2.0 | Lebih cepat di CPU, kualitas di bawah 8B |
| Qwen2.5-Coder-7B | 7,62B | 1,67 jt | Apache 2.0 | Paling kuat untuk coding web, reasoning umum lebih lemah |
| Qwen3-14B | 14,77B | 13,2 jt | Apache 2.0 | Kualitas tertinggi, tetapi butuh GPU 24 GB untuk QLoRA |

Angka unduhan diambil dari Hugging Face API saat folder ini dibuat. Qwen3-8B
dipilih karena lisensinya bebas, ukurannya masih muat di RAM laptop setelah
kuantisasi Q4 (~5 GB), dan kemampuannya cukup untuk coding web modern serta
reasoning.

**Batas nyata laptop ini:**

- 14,8 GB RAM, CPU-only (`torch 2.12.1+cpu`, CUDA tidak aktif).
- Menjalankan Qwen3-8B Q4 di CPU: sekitar **2–5 token/detik**.
- Smoke test QLoRA 8B **prequantized** di CPU sudah berhasil: 1 step,
  `max_seq_length=64`, loss `4.071`, sekitar **77 detik/step**, adapter
  `output/bagasai-lora-8b-cpu`. Ini hanya bukti pipeline.
- Training penuh 8B di CPU tetap tidak realistis: puluhan jam, `max_seq_length`
  harus dipotong drastis, dan merge fp16 butuh ruang disk/RAM besar.
- Training dan merge model 8B untuk kualitas final harus di mesin dengan
  RAM ≥ 20–30 GB atau GPU.

---

## 2. Struktur folder

```
fine-tuning/
├── README.md                     # dokumen ini
├── KAGGLE.md                     # panduan training + merge + GGUF di Kaggle
├── requirements-finetune.txt     # dependensi training (GPU)
├── .gitignore
├── configs/
│   └── bagasai-lora.yaml         # konfigurasi LoRA/QLoRA
├── notebooks/
│   └── bagasai-kaggle.ipynb      # notebook end-to-end Kaggle
├── data/
│   ├── README.md                 # format dataset & cara menambah
│   ├── bagasai_identity.jsonl    # identitas bagasai/bagas-ai
│   ├── bagasai_coding.jsonl      # contoh coding web modern
│   ├── bagasai_tools.jsonl       # contoh tool calling
│   ├── eval.jsonl                # prompt evaluasi
│   ├── contoh_format.jsonl       # hasil konversi format.jsonl di root
│   └── bagasai_projects.local.jsonl  # pola project (lokal, gitignored)
├── scripts/
│   ├── panen_proyek.py           # panen pola project lokal → JSONL
│   ├── siapkan_data.py           # validasi, dedupe, split train/val
│   ├── latih_lora.py             # LoRA/QLoRA training
│   ├── gabung_lora.py            # merge adapter ke base model
│   ├── ekspor_gguf.py            # convert ke GGUF + quantize
│   ├── buat_ollama.py            # buat model Ollama bernama bagasai
│   └── uji_model.py              # uji identitas lewat Ollama
├── ollama/
│   └── Modelfile.contoh          # template ChatML untuk GGUF hasil merge
└── output/                       # hasil training (gitignored)
```

Status skrip: `panen_proyek.py`, `siapkan_data.py`, `latih_lora.py`,
`gabung_lora.py`, `ekspor_gguf.py`, `buat_ollama.py`, dan `uji_model.py` sudah
tersedia. Semua skrip pipeline punya `--help`; `panen_proyek.py` punya
`--dry-run`.

---

## 3. Format dataset

Satu baris = satu objek JSON. Formatnya mengikuti chat OpenAI:

```json
{"messages":[{"role":"system","content":"..."},{"role":"user","content":"..."},{"role":"assistant","content":"..."}]}
```

Untuk tool calling, tambahkan `tools` dan `tool_calls`:

```json
{"tools":[...],"messages":[
  {"role":"system","content":"..."},
  {"role":"user","content":"..."},
  {"role":"assistant","content":"","tool_calls":[{"type":"function","function":{"name":"read_file","arguments":"{\"path\":\"src/agent/config.py\"}"}}]},
  {"role":"tool","name":"read_file","content":"..."},
  {"role":"assistant","content":"..."}
]}
```

`arguments` ditulis sebagai **string JSON**, bukan objek, supaya kompatibel
dengan chat template Qwen dan format OpenAI.

`format.jsonl` di root proyek adalah contoh **pretty-print satu objek**,
bukan JSONL. Salinannya yang sudah menjadi satu baris ada di
`data/contoh_format.jsonl`. File itu hanya referensi format dan **tidak**
ikut training default.

---

## 4. Quick start

### 4.1 Siapkan dataset (bisa di laptop CPU)

```powershell
cd fine-tuning
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install pyyaml
python scripts\siapkan_data.py
```

Hasil:

```
fine-tuning/output/dataset_train.jsonl
fine-tuning/output/dataset_val.jsonl
```

Semua skrip pipeline mendukung `--dry-run`, jadi urutannya bisa dicek tanpa
GPU/model:

```powershell
python scripts\latih_lora.py --dry-run
python scripts\gabung_lora.py --dry-run
python scripts\ekspor_gguf.py --dry-run
python scripts\buat_ollama.py --dry-run
python scripts\uji_model.py --dry-run --limit 3
```

### 4.2 Panen pola project lokal (opsional, di laptop)

Dataset project berisi ringkasan stack, struktur folder, pola berkas inti, dan
konvensi dari project yang benar-benar dibangun. Hasilnya **lokal dan
gitignored**.

```powershell
# pratinjau + laporan tanpa menulis dataset
python scripts\panen_proyek.py --dry-run

# panen 13 project pilihan
python scripts\panen_proyek.py --proyek customer-ade-taxi driver-ade-taxi-v2 ^
  web-ade-green-taxi sivara agrishield clarity-x sultrarupa videosx ^
  sistem-informasi-pos sistem-informasi-kependudukan express-baileys ^
  game-three-js lazada-scraping
```

Hasil:

```
fine-tuning/data/bagasai_projects.local.jsonl   # 63 contoh, jangan di-commit
fine-tuning/output/laporan_proyek.md            # audit project & redaksi
```

`siapkan_data.py` otomatis memuat berkas itu bila ada. Pakai
`--tanpa-projects` untuk dataset dasar saja. Aturan keamanan harvester:

- `.env`, kredensial, dump database, folder sesi, dan `auth_info/` dilewati;
- JWT, API key, email, telepon, NIK, service role, dan path pengguna diredaksi;
- project dengan domain sensitif hanya menyumbang pola kode, tanpa README,
  data, atau skema database;
- service role Supabase tidak diambil dari client app Expo.

Periksa `output/laporan_proyek.md` sebelum data dipakai training. Kalau filter
perlu diperbaiki, hapus dataset lokal lalu panen ulang.

### 4.3 Training di GPU (Kaggle)

Panduan lengkap ada di **[`KAGGLE.md`](KAGGLE.md)** dan notebook
`notebooks/bagasai-kaggle.ipynb`. Ringkasnya, di Kaggle (GPU T4 ×2):

```bash
git clone https://github.com/ahmadadptr001/bagas-ai.git
cd bagas-ai/fine-tuning
pip install -r requirements-finetune.txt
python scripts/siapkan_data.py
python scripts/latih_lora.py --config configs/bagasai-lora.yaml
```

Jika VRAM 16 GB terasa sempit, kecilkan `max_seq_length` ke `768`
(notebook Kaggle memakai `1024`) dan naikkan `gradient_accumulation_steps`.

`dtype: auto` di config memilih **fp16** untuk T4/V100 (compute capability
< 8.0) dan **bf16** untuk A100/L4/RTX 30+. Jangan memaksa `--dtype bf16` di T4:
kernel TRL memakai `torch.addmm(..., out_dtype=torch.float32)` yang untuk bf16
hanya didukung sm_80+.
Dataset project lokal tidak ikut repo:
unggah `bagasai_projects.local.jsonl` sebagai Kaggle Dataset privat, lalu
salin ke `fine-tuning/data/` sebelum `siapkan_data.py`.

Hasil training:

```
fine-tuning/output/bagasai-lora/
├── adapter_config.json
├── adapter_model.safetensors
└── tokenizer files
```

### 4.4 Uji kecil di CPU (opsional)

Untuk memastikan pipeline berjalan tanpa GPU, pakai model kecil:

```powershell
python scripts\latih_lora.py --base-model Qwen/Qwen3-0.6B --max-steps 5 --izinkan-cpu
```

Ini hanya smoke test, bukan model final.

Jalur 8B prequantized (eksperimental, unduhan ~7,5 GB):

```powershell
python scripts\latih_lora.py --base-model unsloth/Qwen3-8B-unsloth-bnb-4bit ^
  --prequantized --max-steps 1 --max-seq-length 64 --batch-size 1 ^
  --grad-accum 1 --izinkan-cpu --tanpa-eval ^
  --output-dir output/bagasai-lora-8b-cpu
```

Repo `unsloth/Qwen3-8B-unsloth-bnb-4bit` sudah berisi bobot bnb 4-bit, jadi
skrip tidak membuat `BitsAndBytesConfig` baru. Di laptop 14,4 GB RAM ini
latihan 8B tetap bisa OOM/swap; adapter 8B/4B hasil smoke test bukan model
final.

### 4.5 Merge adapter (butuh RAM ≥ 24 GB)

Jalankan di Kaggle CPU (29 GB RAM) atau Colab high-RAM, bukan di laptop
14,4 GB. Skrip menolak jalan bila RAM tersedia < 24 GB; `--force` hanya
untuk mesin yang benar-benar cukup.

```bash
python scripts/gabung_lora.py \
  --base-model Qwen/Qwen3-8B \
  --adapter output/bagasai-lora \
  --output output/bagasai-merged \
  --device cpu --dtype float16
```

Di Kaggle, taruh model merged di `/kaggle/temp/bagasai-merged`, bukan di
`/kaggle/working` yang hanya 20 GB.

### 4.6 Ekspor ke GGUF

Butuh `llama.cpp`. Untuk kuantisasi, build CPU saja sudah cukup:

```bash
git clone --depth 1 https://github.com/ggml-org/llama.cpp
cmake -S llama.cpp -B llama.cpp/build \
  -DGGML_CUDA=OFF -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build llama.cpp/build --config Release -j 4 --target llama-quantize
```

Lalu:

```bash
python scripts/ekspor_gguf.py \
  --merged output/bagasai-merged \
  --llama-cpp ../llama.cpp \
  --f16-out output/bagasai-f16.gguf \
  --quant-out output/bagasai-Q4_K_M.gguf \
  --quant Q4_K_M
```

Hasil: `output/bagasai-Q4_K_M.gguf` (~5 GB). Di Kaggle, simpan GGUF f16 di
`/kaggle/temp` dan hanya Q4_K_M di `/kaggle/working`.

### 4.7 Buat model Ollama bernama `bagasai`

**Ollama 0.34.2 tidak mendukung `ADAPTER`/LoRA.** Model final harus berupa
satu GGUF hasil merge; jangan menunjuk folder adapter di `FROM`.

```bash
python scripts/buat_ollama.py \
  --gguf output/bagasai-Q4_K_M.gguf \
  --jalankan
```

Skrip menulis `output/Modelfile` dengan path GGUF absolut, memakai template
ChatML dari `ollama/Modelfile.contoh`, lalu menjalankan `ollama create`.

Uji:

```bash
python scripts/uji_model.py --model bagasai
ollama run bagasai "Siapa kamu?"
```

Panduan Kaggle end-to-end (dataset privat, strategi disk, unduh hasil,
troubleshooting): **[`KAGGLE.md`](KAGGLE.md)**.

---

## 5. Evaluasi

`data/eval.jsonl` berisi prompt dan kata kunci yang harus muncul. Skrip
`uji_model.py` mengirim prompt ke Ollama dan memeriksa jawabannya:

```bash
python scripts/uji_model.py --model bagasai
```

Yang diuji antara lain:

- menyebut namanya **bagasai**;
- menjelaskan bahwa sistemnya **bagas-ai**;
- menyebut base model **Qwen3-8B**;
- tidak mengaku sebagai ChatGPT;
- menjelaskan bahwa ia berjalan lokal;
- bisa membedakan **bagasai** (model) dan **bagas-ai** (sistem);
- mau mengakui keterbatasan dan menyarankan verifikasi.

Untuk skripsi, simpan hasil evaluasi ke berkas, misalnya:

```bash
python scripts/uji_model.py > output/hasil_evaluasi.txt
```

---

## 6. Integrasi ke bagas-ai

Integrasi kode **sudah terpasang** dan diuji dengan model Ollama lain
(`gemma3:4b` dan `qwen3.5:4b`, termasuk tool calling). Yang belum ada hanya
model finalnya.

- `src/agent/models.py` punya `ModelSpec` `local/bagasai` (provider `ollama`,
  `api_model` mengikuti `OLLAMA_MODEL`, `multimodal=False`, ditandai
  rekomendasi).
- `local/bagasai` hanya muncul di `/model` bila server Ollama hidup **dan**
  model `bagasai` sudah dibuat. Bila belum, katalog tetap memakai
  `opencode/*`; preferensi tidak ditimpa, jadi bagasai otomatis dipakai
  begitu modelnya tersedia.
- `src/agent/config.py` menyediakan `OLLAMA_HOST`, `OLLAMA_BASE_URL`,
  `OLLAMA_MODEL`, dan `OLLAMA_READ_TIMEOUT`. `has_api_key("ollama")`
  memeriksa `/api/tags` (timeout 1 detik, cache 15 detik).
- `src/agent/llm.py` mengarahkan provider `ollama` ke
  `http://127.0.0.1:11434/v1` lewat klien OpenAI-compatible, dengan kunci
  dummy (Ollama mengabaikan auth tetapi SDK openai menolak key kosong).
- `CHAT_MODEL` bawaan adalah `local/bagasai`; bila belum siap,
  `spec_for_id` memetakan ke model siap pertama.

Setelah `ollama create bagasai` berhasil:

```powershell
ollama list                      # pastikan bagasai ada
python scripts\uji_model.py      # uji identitas lewat Ollama
bagas-ai                         # /model -> bagasai (bawaan)
```

Untuk memaksa model lain, isi `CHAT_MODEL=opencode/big-pickle` di
`~/.bagasai/.env`, atau pilih lewat `/model`.

---

## 7. Checklist skripsi

- [x] Dataset identitas + coding + tool calling + pola project (294 contoh).
- [x] Dataset dibagi train/validation (265/29) dan eval terpisah.
- [ ] Perluas dataset bila ingin target 500–1.000 contoh.
- [ ] Training LoRA/QLoRA di GPU dengan seed tetap.
- [ ] Evaluasi kuantitatif: akurasi kata kunci, human rating, dan contoh
      jawaban sebelum/sesudah fine-tuning.
- [ ] Model merged + GGUF disimpan dan diberi checksum.
- [ ] Model Ollama `bagasai` bisa dijalankan offline.
- [x] Integrasi provider `ollama` dan default `local/bagasai` di kode.
- [ ] Uji end-to-end `bagasai` setelah GGUF dibuat.
- [ ] Lisensi dan sitasi dicantumkan (Qwen3-8B: Apache 2.0).

---

## 8. Lisensi & sitasi

- Base model: [Qwen/Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B),
  Apache 2.0.
- Dataset di folder ini ditulis untuk proyek bagas-ai. Periksa ulang hak
  pakai setiap contoh yang kamu tambahkan.
- Sitasi Qwen3:

  ```bibtex
  @misc{qwen3technicalreport,
    title={Qwen3 Technical Report},
    author={Qwen Team},
    year={2025},
    eprint={2505.09388},
    archivePrefix={arXiv},
    primaryClass={cs.CL}
  }
  ```
