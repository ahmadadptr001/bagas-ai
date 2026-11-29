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

> Status: dataset dan seluruh skrip pipeline sudah siap. Model belum
> dilatih karena laptop ini **tidak punya GPU/CUDA** (RAM 14,8 GB).
> Training 8B harus dijalankan di GPU, misalnya Google Colab atau Kaggle.
>
> Dataset saat ini: **231 contoh valid** (100 identitas, 60 coding,
> 71 tool calling), split **208 train / 23 val**, plus **51 prompt eval**.
> `max_seq_length` disetel **1536** agar dua contoh terpanjang tidak
> terpotong.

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
├── requirements-finetune.txt     # dependensi training (GPU)
├── .gitignore
├── configs/
│   └── bagasai-lora.yaml         # konfigurasi LoRA/QLoRA
├── data/
│   ├── README.md                 # format dataset & cara menambah
│   ├── bagasai_identity.jsonl    # identitas bagasai/bagas-ai
│   ├── bagasai_coding.jsonl      # contoh coding web modern
│   ├── bagasai_tools.jsonl       # contoh tool calling
│   ├── eval.jsonl                # prompt evaluasi
│   └── contoh_format.jsonl       # hasil konversi format.jsonl di root
├── scripts/
│   ├── siapkan_data.py           # validasi, dedupe, split train/val
│   ├── latih_lora.py             # LoRA/QLoRA training
│   ├── gabung_lora.py            # merge adapter ke base model
│   ├── ekspor_gguf.py            # convert ke GGUF + quantize
│   ├── buat_ollama.py            # buat model Ollama bernama bagasai
│   └── uji_model.py              # uji identitas lewat Ollama
├── ollama/
│   └── Modelfile.contoh          # template system prompt & parameter
└── output/                       # hasil training (gitignored)
```

Status skrip: `siapkan_data.py`, `latih_lora.py`, `gabung_lora.py`,
`ekspor_gguf.py`, `buat_ollama.py`, dan `uji_model.py` sudah tersedia.
Semua skrip pipeline punya `--help` dan `--dry-run` (kecuali
`siapkan_data.py`, yang langsung memvalidasi dataset).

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

### 4.2 Training di GPU (Colab / Kaggle)

Contoh di Kaggle (2×T4, 30 jam/minggu):

```bash
git clone https://github.com/ahmadadptr001/bagas-ai.git
cd bagas-ai/fine-tuning
pip install -r requirements-finetune.txt
python scripts/siapkan_data.py
python scripts/latih_lora.py --config configs/bagasai-lora.yaml
```

Di Colab, pilih runtime **GPU T4** lalu jalankan perintah yang sama. Jika
VRAM 16 GB terasa sempit, kecilkan `max_seq_length` ke `512` dan
`per_device_train_batch_size` ke `1` (sudah default), serta naikkan
`gradient_accumulation_steps`.

Hasil training:

```
fine-tuning/output/bagasai-lora/
├── adapter_config.json
├── adapter_model.safetensors
└── tokenizer files
```

### 4.3 Uji kecil di CPU (opsional)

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

### 4.4 Merge adapter (butuh RAM ≥ 20 GB)

Jalankan di Kaggle CPU (30 GB RAM) atau Colab high-RAM, bukan di laptop
14,8 GB:

```bash
python scripts/gabung_lora.py \
  --base-model Qwen/Qwen3-8B \
  --adapter output/bagasai-lora \
  --output output/bagasai-merged
```

### 4.5 Ekspor ke GGUF

Butuh `llama.cpp`:

```bash
git clone https://github.com/ggml-org/llama.cpp
cd llama.cpp
cmake -B build -DGGML_NATIVE=ON
cmake --build build --config Release -j
cd ..
```

Lalu:

```bash
python scripts/ekspor_gguf.py \
  --merged output/bagasai-merged \
  --llama-cpp ../llama.cpp \
  --quant Q4_K_M
```

Hasil: `output/bagasai-Q4_K_M.gguf`.

### 4.6 Buat model Ollama bernama `bagasai`

```bash
python scripts/buat_ollama.py \
  --gguf output/bagasai-Q4_K_M.gguf \
  --jalankan
```

Uji:

```bash
python scripts/uji_model.py
ollama run bagasai "Siapa kamu?"
```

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

Saat ini `src/agent/models.py` hanya menampilkan model `opencode/*` dan
model web yang ditunda. Model lokal `bagasai` belum otomatis menjadi default
karena kode provider lokal belum ditambahkan. Setelah GGUF dan model Ollama
siap, integrasi yang diperlukan:

1. Tambahkan `ModelSpec` baru di `src/agent/models.py`:

   ```python
   "bagasai": ModelSpec(
       id="local/bagasai",
       label="bagasai (lokal)",
       provider="ollama",
       api_model="bagasai",
       multimodal=False,
       note="Model default bagas-ai hasil fine-tuning Qwen3-8B",
   ),
   ```

2. Ajarkan `config.has_api_key("ollama")` untuk memeriksa apakah Ollama
   tersedia (mis. `shutil.which("ollama")` atau server di
   `http://127.0.0.1:11434`).
3. Arahkan klien OpenAI-compatible di `src/agent/llm.py` ke
   `http://127.0.0.1:11434/v1` untuk provider `ollama`.
4. Jadikan `local/bagasai` sebagai `DEFAULT_ID`/`config.CHAT_MODEL` setelah
   model tersedia, dengan fallback ke `opencode/*` bila Ollama mati.

Perubahan ini sengaja **belum** dilakukan sekarang karena modelnya belum
ada. Setelah training selesai, integrasi bisa dikerjakan dan diuji.

---

## 7. Checklist skripsi

- [x] Dataset identitas + coding + tool calling tersedia (231 contoh).
- [x] Dataset dibagi train/validation (208/23) dan eval terpisah.
- [ ] Perluas dataset bila ingin target 300–1.000 contoh.
- [ ] Training LoRA/QLoRA di GPU dengan seed tetap.
- [ ] Evaluasi kuantitatif: akurasi kata kunci, human rating, dan contoh
      jawaban sebelum/sesudah fine-tuning.
- [ ] Model merged + GGUF disimpan dan diberi checksum.
- [ ] Model Ollama `bagasai` bisa dijalankan offline.
- [ ] Integrasi `bagasai` sebagai model default bagas-ai.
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
