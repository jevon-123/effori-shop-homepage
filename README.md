# Effori Shop — Homepage Design

Prototype homepage untuk **Effori Shop**, toko online perangkat Audio Visual & Video Conference
(Logitech, Jabra, Yealink, Poly, Shure, Crestron, Extron, WyreStorm, ELMO).

> **Ini prototype desain, bukan toko yang berfungsi.**
> Keranjang, checkout, login, dan registrasi B2B hanya simulasi di browser — tidak ada backend,
> tidak ada data yang dikirim atau disimpan ke server mana pun.

## Isi repo

| File / folder | Keterangan |
|---|---|
| `index.html` | Halaman utama. Template design-canvas yang dirender oleh `support.js`. |
| `support.js` | Runtime renderer (menarik React 18 UMD dari unpkg saat halaman dibuka). |
| `image-slot.js` | Custom element `<image-slot>` untuk placeholder gambar. |
| `logos/` | 54 logo partner & klien, varian light (`logos/`) dan dark (`logos/dark/`). |
| `standalone.html` | ⚠️ **Snapshot 2 Des 2026 — tertinggal.** Versi single-file self-contained (4,2 MB) yang bisa dibuka offline. Belum memuat perbaikan Brand Section (Task 1); bundle ini hanya bisa dibangun ulang lewat design canvas, bukan dari repo. Untuk kondisi terbaru pakai `index.html`. |
| `docs/homepage-desktop.png` | Screenshot full-page sebagai acuan visual. |
| `PRESTASHOP-COMPATIBILITY.md` | **Analisa kompatibilitas ke PrestaShop + peta implementasi.** |

## Menjalankan secara lokal

`index.html` memuat `support.js` dan aset dengan path relatif, jadi perlu di-serve lewat HTTP
(bukan dibuka langsung via `file://`):

```bash
# Python
python -m http.server 8000

# atau Node
npx serve .
```

Lalu buka `http://localhost:8000`.

Kalau tidak mau menjalankan server, buka **`standalone.html`** — tapi ingat file itu snapshot
2 Des dan belum memuat perbaikan terbaru. Versi ini sudah berisi semua
aset ter-embed dan jalan dengan dobel-klik.

Butuh koneksi internet untuk React (unpkg), Google Fonts, dan foto placeholder dari Unsplash.

## Fitur yang didemokan

- Sticky header: nav kategori, search dengan dropdown hasil instan, cart badge, menu akun
- Hero carousel 4 slide: autoplay, progress bar, dots, play/pause, hold-to-pause
- Katalog 51 produk: filter kategori, "muat lebih banyak", badge stok / pre-order
- Quick view produk: galeri, zoom, tabel spesifikasi, qty stepper
- Grid brand + modal daftar produk per brand
- Section "Solusi Berdasarkan Ruangan" (Huddle / Medium / Boardroom / Personal)
- Blok B2B + alur RFQ (Minta Penawaran)
- Cart drawer + progress bar gratis ongkir
- Login & Registrasi Korporat B2B (nama PT, NPWP)
- Promo popup dengan opsi "jangan tampilkan hari ini"
- Trust logos klien & partner teknologi
- Responsive: preview Desktop dan Mobile (390 px)

## Rencana ke PrestaShop

Desainnya kompatibel, tapi kodenya tidak bisa dipakai langsung — harus dibangun ulang sebagai
child theme (Smarty). Detail lengkap, termasuk peta section → modul/template PrestaShop dan
perkiraan beban kerja, ada di **[`PRESTASHOP-COMPATIBILITY.md`](PRESTASHOP-COMPATIBILITY.md)**.

Catatan: **PrestaShop tidak bisa di-host di Vercel** (butuh PHP + MySQL). Deploy Vercel pada
repo ini murni untuk preview desain.

## Aset pihak ketiga

Logo brand dan klien pada halaman ini adalah merek dagang milik masing-masing pemiliknya dan
dipakai sebagai materi desain. Foto produk dan ruangan masih placeholder dari
[Unsplash](https://unsplash.com) dan perlu diganti aset asli sebelum dipakai produksi.
