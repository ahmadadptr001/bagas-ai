# Dataset fine-tuning `bagasai`

Semua berkas di folder ini adalah **JSONL**: satu baris = satu objek JSON.
Jangan menulis satu objek yang di-pretty-print seperti `format.jsonl` di root
proyek; berkas itu hanya contoh, bukan format dataset yang valid.

## Berkas

| Berkas | Isi | Dipakai training |
|---|---|---|
| `bagasai_identity.jsonl` | Identitas bagasai/bagas-ai, kemampuan, batasan, lisensi | Ya |
| `bagasai_coding.jsonl` | Contoh coding web modern, Python, SQL, debugging | Ya |
| `bagasai_tools.jsonl` | Contoh tool calling dengan nama tool bagas-ai | Ya |
| `bagasai_projects.local.jsonl` | Pola, stack, dan konvensi project lokal Bagas (**lokal, gitignored**) | Ya, bila ada |
| `eval.jsonl` | Prompt evaluasi + kata kunci yang harus muncul | Tidak |
| `contoh_format.jsonl` | Konversi `format.jsonl` root ke JSONL yang valid | Tidak (referensi) |

`scripts/siapkan_data.py` menggabungkan berkas training, memvalidasi,
membuang duplikat, lalu membagi hasilnya menjadi
`output/dataset_train.jsonl` dan `output/dataset_val.jsonl`.
`bagasai_projects.local.jsonl` dimuat otomatis bila ada; pakai
`--tanpa-projects` untuk mengabaikannya, atau `--files` untuk memilih berkas
secara manual.

## Dataset project lokal

`bagasai_projects.local.jsonl` dibuat oleh `scripts/panen_proyek.py`, bukan
ditulis tangan. Skrip itu memindai `PROJECTS` dan `TEMPAT-BELAJAR`, memilih
project terbaik, mengambil beberapa berkas inti, meredaksi rahasia, lalu
menyusun contoh Q&A bergaya chat.

```powershell
python scripts\panen_proyek.py --dry-run
python scripts\panen_proyek.py
python scripts\panen_proyek.py --proyek customer-ade-taxi clarity-x
```

Hasil default (13 project terpilih) berisi **63 contoh**: ringkasan project,
versi/stack, pola berkas inti, cara menambah halaman, dan konvensi lintas
project. Laporan lengkap ada di `output/laporan_proyek.md`.

**Berkas ini tidak boleh di-commit.** Isinya kode dan konteks project pribadi;
`.gitignore` sudah mengecualikan `data/*.local.jsonl`. Yang boleh masuk repo
hanya skrip harvester, laporan contoh (setelah diperiksa), dan dokumentasi.

Skrip harvester:

- melewati `.env`, kredensial, database dump, folder sesi, `auth_info/`, dan
  seluruh folder data;
- meredaksi JWT, API key, email, telepon, NIK, service role, dan path pengguna;
- melewati README serta skema database untuk project dengan domain sensitif;
- tidak mengajari service role Supabase dari client app Expo;
- mendorong berkas template (`use-color-scheme`, `use-theme-color`,
  lockfile, `__init__.py`) ke belakang atau membuangnya.

Periksa `output/laporan_proyek.md` sebelum dataset dipakai. Kalau ada contoh
yang tidak layak, perbaiki filter di `panen_proyek.py`, hapus
`bagasai_projects.local.jsonl`, lalu panen ulang.

## Skema satu contoh

```json
{"messages":[
  {"role":"system","content":"Kamu adalah bagasai, ..."},
  {"role":"user","content":"Siapa kamu?"},
  {"role":"assistant","content":"Saya bagasai, ..."}
]}
```

Urutan role yang dilatih:

1. `system` — selalu baris pertama.
2. `user` — permintaan pengguna.
3. `assistant` — jawaban yang ingin ditiru.
4. Bila ada tool: `assistant` dengan `tool_calls`, lalu `tool`, lalu
   `assistant` lagi untuk jawaban akhir.

Contoh tool calling:

```json
{"tools":[{"type":"function","function":{"name":"read_file","description":"...","parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}}],"messages":[
  {"role":"system","content":"Kamu adalah bagasai, ..."},
  {"role":"user","content":"Baca src/agent/config.py"},
  {"role":"assistant","content":"","tool_calls":[{"type":"function","function":{"name":"read_file","arguments":"{\"path\":\"src/agent/config.py\"}"}}]},
  {"role":"tool","name":"read_file","content":"..."},
  {"role":"assistant","content":"..."}
]}
```

### Aturan yang divalidasi

- Setiap baris harus objek JSON, bukan array.
- `messages` harus array dan tidak kosong.
- Role yang diterima: `system`, `user`, `assistant`, `tool`.
- `content` setiap pesan harus string (boleh kosong untuk assistant yang
  memanggil tool).
- `tool_calls[].function.arguments` **wajib string JSON**, bukan objek.
  Contoh benar: `"arguments":"{\"path\":\"src/agent/config.py\"}"`.
- Pesan `tool` harus punya `name` yang cocok dengan tool call sebelumnya.
- Contoh terakhir harus `assistant` dengan jawaban akhir.
- `tools` opsional; bila ada, harus array skema fungsi OpenAI.

## Aturan identitas

- **Nama model adalah `bagasai`.** Jangan menulis jawaban yang mengaku
  "Saya Qwen" atau menjadikan Qwen sebagai nama diri.
- **System prompt tidak boleh menyebut Qwen.** Cukup sebut bagasai dan
  bagas-ai. Ini menjaga agar identitas bagasai dominan.
- **Qwen3-8B hanya boleh muncul di jawaban** saat pengguna bertanya tentang
  model dasar, lisensi, atau asal teknologi. Contoh: "Model dasar saya
  Qwen3-8B, tetapi nama dan identitas saya bagasai."
- Saat ditanya "Siapa kamu?", jawaban harus dimulai dengan **bagasai**,
  bukan Qwen.

## Cara menambah contoh

1. Tambahkan satu baris JSON ke berkas yang sesuai. Jangan mengubah berkas
   lain.
2. Jaga variasi: pertanyaan berbeda, panjang jawaban berbeda, dan jangan
   menyalin jawaban yang sama berkali-kali.
3. Untuk contoh tool, pakai nama tool yang benar-benar ada di
   `src/agent/tools/` dan argumen yang sesuai signature-nya.
4. Jalankan:

   ```powershell
   python scripts\siapkan_data.py
   ```

5. Periksa ringkasan: jumlah contoh, duplikat, dan split train/val.

## Evaluasi

`eval.jsonl` memakai skema berbeda:

```json
{"id":"identitas-01","kategori":"identitas","prompt":"Siapa kamu?","wajib":["bagasai"],"opsional":["bagas-ai","lokal"]}
```

- `wajib`: semua kata kunci ini harus muncul (case-insensitive).
- `opsional`: hanya untuk skor tambahan, tidak menggugurkan.
- `scripts/uji_model.py` mengirim `prompt` ke Ollama dan menghitung skor.

## Lisensi dan privasi

- Base model: Qwen3-8B, Apache 2.0.
- Contoh di folder ini ditulis untuk proyek bagas-ai. Periksa ulang hak pakai
  setiap contoh yang kamu tambahkan dari sumber lain.
- **Jangan pernah commit `bagasai_projects.local.jsonl`.** Berkas itu berisi
  pola kode project pribadi dan hanya untuk training lokal.
- Jangan memasukkan data pribadi, token, API key, atau isi percakapan nyata
  tanpa izin. Dataset dasar ikut tersimpan di repositori.
