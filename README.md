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
| `fetch_prestashop_products.py` | Tarik 60 produk dari PrestaShop Webservice -> `data/products.json`. |
| `api/products.js` | Vercel Function: proxy read-only ke PrestaShop API, key tetap di server. |
| `products-live.js` | Mengubah `data/products.json` jadi kartu produk untuk tab **Katalog Toko**. |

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

## Mengambil data produk dari PrestaShop

Katalog sudah terisi 60 produk di `shop.effori.co.id`. Dua cara menariknya, pilih
sesuai kebutuhan:

| | `fetch_prestashop_products.py` | `api/products.js` |
|---|---|---|
| Jenis | Snapshot build-time | Proxy live (Vercel Function) |
| Hasil | `data/products.json` + `.csv` | `GET /api/products` |
| Butuh runtime | Tidak — halaman tetap statis | Ya — serverless function |
| Kesegaran data | Sesaat skrip dijalankan | Maks. 5 menit (cache CDN) |

Untuk homepage statis ini, **snapshot yang dianjurkan**: tidak ada cold start, tidak
ada kuota function, dan halaman tetap bisa dibuka walau toko sedang maintenance.

### API key

Key PrestaShop setara akses baca/tulis seluruh toko, jadi **tidak boleh masuk ke
JavaScript frontend** — di sana siapa pun bisa membacanya dari view-source. Selain
itu `shop.effori.co.id/api` tidak mengirim header `Access-Control-Allow-Origin`,
jadi fetch lintas-origin dari browser akan diblokir CORS. Dua alasan ini yang
membuat pengambilan data harus lewat skrip atau serverless function, bukan browser.

Buat key di **Advanced Parameters → Webservice → Add new key**, beri izin **GET
saja** untuk `products`, `categories`, `stock_availables`, dan `images`.

```bash
cp .env.example .env     # .env sudah di-gitignore
# PowerShell
$env:PRESTASHOP_API_KEY = "KEY_ANDA"
# bash
export PRESTASHOP_API_KEY="KEY_ANDA"
```

### Snapshot build-time

```bash
pip install requests
python fetch_prestashop_products.py --report
```

Lalu baca dari halaman tanpa autentikasi apa pun:

```js
const { products } = await fetch('./data/products.json').then((r) => r.json());
```

### Proxy live di Vercel

```bash
vercel env add PRESTASHOP_API_KEY      # Production + Preview
vercel env add PRESTASHOP_SHOP_URL     # opsional
```

```js
const { products } = await fetch('/api/products?limit=60').then((r) => r.json());
```

Function ini hanya melayani `GET`, hanya meneruskan parameter yang ada di
allowlist, dan terkunci ke resource `products` — supaya tidak bisa dipakai menulis
atau mengintip `customers` / `orders`.

### Tampil di homepage

`products-live.js` membaca `data/products.json` dan menambah satu tab katalog
baru, **Katalog Toko**, yang jadi tab aktif saat halaman dibuka. Isinya produk
asli dari toko: nama, brand, kategori, foto, dan stok yang sebenarnya.

Katalog contoh (51 produk dummy) sengaja **tidak** ditimpa. Hero carousel, modal
brand, dan tab "Best Sellers" semuanya terkunci ke slug, copy marketing, dan
rating dari katalog contoh itu — produk asli tidak punya padanannya, dan
mengarangnya bukan pilihan. Jadi keduanya hidup berdampingan: tab Katalog Toko
untuk data asli, tab lain tetap jadi preview desain.

Produk asli tidak punya ulasan, jadi blok bintang disembunyikan untuk mereka
(bukan ditulis "0.0 (0 ulasan)"). Keranjang, quick view, dan pencarian bekerja
untuk kedua katalog.

Kalau `data/products.json` belum ada, tab Katalog Toko tidak muncul dan homepage
tetap jalan seperti biasa.

![Tab Katalog Toko](docs/katalog-live.png)

### Bentuk data

Keduanya mengeluarkan field yang sama persis, sudah dinormalkan dari bentuk asli
PrestaShop (field multi-bahasa seperti `name` datang sebagai `[{id, value}]`, bukan
string):

```json
{
  "id": 20,
  "name": "Docking Station 8 Ports USB C Hub Stand Grey",
  "link_rewrite": "docking-station-8-ports-usb-c-hub-stand-grey",
  "reference": "DOCK-8IN1",
  "price": "Call",
  "stock_qty": 3,
  "stock_status": "Limited Stock",
  "product_url": "https://shop.effori.co.id/20-docking-station-....html",
  "image_url": "https://shop.effori.co.id/img/p/1/2/3/4/1234.jpg"
}
```

Dua hal yang disengaja: `price` jadi `"Call"` kalau harga di toko `0` (di katalog ini
`0` berarti harga belum dipasang, bukan gratis), dan `stock_status` memakai ambang
yang sama dengan `fetch_catalog_assets.py` (> 10 = `Stock Available`).

## Aset pihak ketiga

Logo brand dan klien pada halaman ini adalah merek dagang milik masing-masing pemiliknya dan
dipakai sebagai materi desain. Foto produk dan ruangan masih placeholder dari
[Unsplash](https://unsplash.com) dan perlu diganti aset asli sebelum dipakai produksi.
