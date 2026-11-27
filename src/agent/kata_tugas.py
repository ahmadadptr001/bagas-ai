"""Kata tugas & ekstraksi kata kunci untuk pencarian sasaran berkas.

Modul ini SENGAJA ringan (hanya `re`) dan tidak mengimpor apa pun dari
bagas-ai. Dulu fungsi yang sama tinggal di `mcp_server.py`, sehingga
`tools/kerja.py` — yang selalu dimuat saat chat — ikut menarik SDK MCP
dan membangun server FastMCP hanya untuk memakai satu regex.
"""
from __future__ import annotations

import re

# Kata tugas/isi umum yang BUKAN sasaran — dipakai sasaran() untuk mempertajam
# peringkat. Kata di bawah ini hampir tak pernah menjadi target (kata kerja,
# kata sambung, isi umum), jadi membuangnya membuat peringkat jauh lebih tajam.
# Ditulis lengkap, bukan ditebak lewat stemming — bahasa Indonesia & Inggris.
KATA_TUGAS = frozenset("""
yang dan di ke dari untuk pada dengan agar supaya bisa dapat mau ingin harus
sudah belum tidak jangan ini itu ada adalah akan juga lalu maka atau jika kalau
karena tapi namun sementara saat ketika sehingga meski walau
buat membuat bikin perbaiki memperbaiki betulkan ubah mengubah ganti tambah
menambah hapus menghapus baca membaca tulis menulis cari mencari buka membuka
jalankan menjalankan kerjakan selesaikan tolong saya aku kami kita kamu anda gue
pakai memakai gunakan menggunakan lihat melihat tunjukkan kasih beri berikan
kode file berkas fungsi tool error gagal benar salah cek periksa uji tes test
fix add change remove update read write search open close make create delete
refactor improve please the and for with that this from have has not are was
were will would can could should your you our their what when where which why
how about into over after before between out up down off on in at by to of is
it its as or be been being do does did done need needs want wants
""".split())


def kata_kunci(tugas: str) -> list[str]:
    """Token 3+ karakter dari kalimat tugas, minus kata tugas/isi umum."""
    toks = re.findall(r"[A-Za-z0-9_.-]+", (tugas or "").lower())
    return [t for t in toks if len(t) >= 3 and t not in KATA_TUGAS]
