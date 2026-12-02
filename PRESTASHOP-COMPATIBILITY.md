# Analisa Kompatibilitas: Effori Shop Homepage → PrestaShop

**Dokumen ini untuk:** developer yang akan mengerjakan port desain ini ke PrestaShop.
**Tanggal analisa:** 2 Desember 2026
**Sumber yang dianalisa:** `index.html` (154 KB, template design-canvas), `support.js` (dc-runtime), `image-slot.js`, `logos/` (54 file terpakai)

---

## Kesimpulan singkat

| Aspek | Status |
|---|---|
| **Desain / UX / layout** | ✅ **Kompatibel.** Tidak ada satu pun komponen yang tidak bisa diwujudkan di PrestaShop. |
| **Kode frontend (HTML/CSS/JS)** | ❌ **Tidak bisa dipakai langsung.** Harus di-rebuild sebagai theme. |
| **Data produk / katalog** | ❌ Hardcoded di JavaScript, bukan dari database. |
| **Alur e-commerce (cart, checkout, login)** | ❌ Semuanya simulasi client-side, tidak ada backend. |

**Artinya:** file ini adalah **mockup desain berfungsi (clickable prototype)**, bukan kode theme.
Pakai sebagai **spesifikasi visual**, lalu bangun ulang jadi child theme PrestaShop. Jangan coba
menempelkan file ini ke dalam folder `themes/`.

---

## 1. Kenapa tidak bisa dipakai langsung

### 1.1 Bukan HTML statis — dirender oleh runtime proprietary

`index.html` bukan halaman biasa. Isinya template di dalam tag `<x-dc>` yang dirender oleh
`support.js`. Baris pertama `support.js`:

```
// GENERATED from dc-runtime/src/*.ts — do not edit. Rebuild with `cd dc-runtime && bun run build`.
```

Runtime ini menarik **React 18.3.1 UMD dari unpkg.com** saat halaman dibuka, lalu mengubah
template jadi React element. PrestaShop front office merender **server-side dengan Smarty 4**.
Dua model ini tidak bisa digabung — runtime-nya tidak bisa dijadikan theme engine PrestaShop.

### 1.2 Tag dan sintaks non-standar

| Sintaks | Jumlah pemakaian | Keterangan |
|---|---|---|
| `<sc-if value="...">` | 29 | conditional, hanya dimengerti dc-runtime |
| `<sc-for list="..." as="x">` | 14 | loop |
| `<image-slot>` | 15 | custom element placeholder gambar (`image-slot.js`) |
| `<helmet>` | 1 | injeksi `<title>`, font, `<style>` ke `<head>` |
| `style-hover="..."` | banyak | pseudo-class lewat atribut, bukan CSS |
| interpolasi kurung kurawal ganda | ratusan | binding data |

Tidak ada padanannya di Smarty. Semua harus ditulis ulang.

### 1.3 ⚠️ Konflik delimiter dengan Smarty

Ini jebakan paling praktis. **Smarty memakai kurung kurawal tunggal sebagai delimiter.**

- Interpolasi kurung kurawal ganda milik dc-runtime akan dibaca Smarty sebagai tag Smarty bersarang → syntax error.
- Blok `<style>` di dalam `<helmet>` (berisi aturan CSS dengan kurung kurawal) → setiap kurawal dianggap tag Smarty.
- 645 atribut `style="..."` yang mengandung `var(--x,#fff)` relatif aman, tapi CSS apa pun yang
  dipindah ke file `.tpl` wajib dibungkus `{literal}` ... `{/literal}`.

Konsekuensi: **copy-paste markup ini ke file `.tpl` akan langsung error**, bukan cuma tampil salah.

### 1.4 Nol CSS class — 645 inline style

```
Atribut style="..."  : 645
Atribut class="..."  : 0
```

Styling 100% inline, plus CSS custom property untuk responsive tier (`--pad`, `--h2`,
`--nav-order`, `--hdr-bg`, `--f-w`, dst). Theme PrestaShop (`classic` / `Hummingbird`) berbasis
**Bootstrap + SCSS** yang dikompilasi webpack dari folder `_dev`. Tidak ada satu selector pun
yang bisa dipetakan — stylesheet harus dibuat dari nol.

### 1.5 Responsive lewat JavaScript, bukan media query

```js
state = { w: window.innerWidth, ... }
```

Breakpoint dihitung di JS (`tier === 'm'`), lalu nilai CSS variable disuntik. Untuk halaman
server-rendered ini bermasalah: layout salah sampai JS jalan (layout shift / FOUC), dan tidak
berfungsi tanpa JS. Di PrestaShop harus diganti `@media` query biasa.

### 1.6 Data produk hardcoded

| Data | Lokasi | Jumlah |
|---|---|---|
| Produk (id, brand, nama, kategori, harga, stok, rating, jml review) | array `P` di `index.html` | **51 produk** |
| Nama brand | object `BR` | 9 brand |
| Navigasi kategori | array `NAV` | 5 kategori |
| Copy hero per produk | object `HERO` | — |

Contoh satu baris data produk:

```js
['rally-bar', 'logitech', 'Rally Bar', 'Video Bar', 62900000, 12, 4.9, 128],
```

Semua ini harus diganti variabel Smarty (`$products`, `$product.name`, `$product.price`,
`$product.quantity`, dsb.) yang diisi controller PrestaShop.

### 1.7 Semua alur transaksi cuma simulasi

| Fitur di mockup | Implementasi aslinya di mockup |
|---|---|
| Tambah ke keranjang | `state.cart` (object JS di memori) |
| Checkout | nomor order dibuat dari `Date.now()` — order palsu, tidak ada yang tersimpan |
| Login | hanya cek regex email + password minimal 6 karakter, lalu set `state.user` |
| Registrasi B2B | set flag `acSent: true`, tidak ada data terkirim |
| RFQ / Minta Penawaran | set flag `rfq[id] = true` |
| Hide promo popup | `localStorage.setItem('effori-promo-hide', ...)` |

Tidak ada satu pun HTTP request ke server.

**Catatan:** form login di prototype ini menampilkan field password tapi tidak mengirim apa pun
ke mana pun. Aman, tapi karena preview-nya publik, jangan dipromosikan tanpa label "prototype"
supaya tidak ada yang mengira itu halaman login asli.

### 1.8 Aset gambar masih placeholder

- **10 URL hotlink ke `images.unsplash.com`** untuk foto produk & ruangan.
- 15 `<image-slot>` sebagai placeholder yang bisa diisi drag-and-drop.
- Foto produk asli (Logitech Rally Bar, Shure MXA920, dll) **belum ada** — harus disiapkan.
- Logo klien & partner: **54 file lokal sudah lengkap** di `logos/dark/` (varian light ada di `logos/`).

### 1.9 SEO: fatal kalau tidak di-port

Seluruh konten dirender JavaScript. Tanpa JS, halaman kosong. Untuk toko online ini tidak bisa
diterima (crawler, share preview, Core Web Vitals). Begitu di-port ke PrestaShop masalah ini
hilang sendiri karena Smarty merender di server.

### 1.10 Format mata uang manual

Rupiah diformat sendiri lewat helper `this.rp()`. Di PrestaShop wajib pakai formatting bawaan
supaya ikut setting currency, pajak, dan multi-shop.

---

## 2. Yang BISA dipakai langsung

Ini bagian yang berharga dan bisa diangkut tanpa perubahan.

**Design token**

| Token | Nilai |
|---|---|
| Hitam / teks utama | `#0a0a0a` |
| Navy aksen (link, CTA) | `#133a53` |
| Lime aksen (brand) | `#b8e102` |
| Abu latar section | `#f5f7f9` |
| Garis / border | `#e9edf0`, `#e3e8ec`, `#c3ced6` |
| Teks sekunder | `#5b6772`, `#4a5661` |
| Font heading | `Plus Jakarta Sans` 600–800, letter-spacing `-.025em` / `-.03em` |
| Font body | `Montserrat` 400–600 |
| Container | `max-width: 1320px`, padding `40px` (desktop) |
| Radius | 5–12 px |

**Aset & konten**

- 54 logo partner/klien (SVG + PNG, varian dark & light) → langsung ke `themes/<theme>/assets/img/`
- Seluruh copywriting Bahasa Indonesia tiap section
- `docs/homepage-desktop.png` sebagai acuan visual full-page
- Struktur & urutan section

---

## 3. Peta implementasi ke PrestaShop

Target: **child theme** (PrestaShop 9 → base `Hummingbird`; PrestaShop 8 → base `classic`).

| Section mockup | Cara implementasi di PrestaShop |
|---|---|
| Sticky header: logo, nav kategori, search, cart, akun | `templates/_partials/header.tpl` di child theme + hook `displayNav1`/`displayNav2` |
| Nav kategori (All / New / Best Seller / VC / Audio) | modul `ps_mainmenu`; "New Arrivals" & "Best Sellers" → `ps_newproducts`, `ps_bestsellers` |
| Search + dropdown hasil instan (foto, brand, harga, tombol +keranjang) | `ps_searchbar` + live/ajax search, template override |
| Hero carousel 4 slide, autoplay, progress bar, dots, play/pause | `ps_imageslider` dengan template kustom, atau modul carousel (progress bar & play/pause = custom JS) |
| Katalog grid + filter kategori + tombol "Muat lebih banyak" | `templates/catalog/listing/category.tpl` + `ps_facetedsearch`; load-more = pagination ajax |
| Product card: brand, rating, stok, badge Pre-order/Garansi | `templates/catalog/_partials/miniatures/product.tpl` |
| Quick view: galeri 3 foto, zoom, tabel spesifikasi, qty stepper | Quick view native PrestaShop (ajax) + override `product.tpl`; spesifikasi → Features/Attributes |
| "Pilih Berdasarkan Brand" + modal produk per brand | fitur **Manufacturers** native (`ps_brandlist` + `manufacturer.tpl`) |
| "Solusi Berdasarkan Ruangan" (4 kartu: Huddle, Medium, Boardroom, Personal) | kategori atau CMS block + `ps_customtext` / modul banner |
| Blok B2B + tombol "Minta Penawaran (RFQ)" | ⚠️ **butuh modul kustom** (atau modul RFQ pihak ketiga). PrestaShop punya B2B mode + customer group pricing, tapi RFQ/quotation **tidak native** |
| Cart drawer + progress "gratis ongkir" | `ps_shoppingcart` (template override) + Cart Rule free shipping; progress bar = custom JS |
| Login + "Registrasi Korporat B2B" (nama PT, NPWP) | `templates/customer/authentication.tpl`; field NPWP → custom customer field via modul |
| Toast "Ditambahkan ke keranjang" | callback ajax `ps_shoppingcart` |
| Promo popup "FREE 3 Months Maintenance" + "jangan tampilkan hari ini" | modul popup atau modul kustom kecil (logika localStorage bisa diangkut apa adanya) |
| Trust logos klien & partner teknologi | `ps_customtext` atau modul kustom di hook `displayHome` |
| Footer + kontak + WhatsApp | `templates/_partials/footer.tpl` + `ps_linklist`, `ps_contactinfo` |
| Tombol WhatsApp (`wa.me`) | link statis — bisa dipakai apa adanya |

### Perkiraan beban kerja (kasar)

| Blok pekerjaan | Perkiraan |
|---|---|
| Setup child theme + design token jadi SCSS | 1–2 hari |
| Header, nav, search, footer | 2–3 hari |
| Hero carousel (dengan progress/autoplay) | 1–2 hari |
| Katalog, product card, faceted filter, load-more | 3–4 hari |
| Quick view + halaman produk | 2–3 hari |
| Brand grid + modal per brand | 1–2 hari |
| Cart drawer + free-shipping progress | 2–3 hari |
| Login + registrasi B2B (field NPWP) | 2–3 hari |
| **Modul RFQ/quotation (custom)** | 4–7 hari |
| Section statis (ruangan, trust logo, promo popup) | 2–3 hari |
| Input data: 51 produk, 9 brand, foto produk asli | tergantung ketersediaan aset |
| QA responsive + cross-browser | 2–3 hari |

Angka di atas kasar dan belum termasuk pengadaan foto produk.

---

## 4. Catatan hosting

**PrestaShop tidak bisa jalan di Vercel.** PrestaShop butuh PHP + MySQL/MariaDB dengan
filesystem yang bisa ditulis. Vercel hanya untuk static dan serverless JS.

Deploy Vercel pada repo ini **hanya untuk preview desain** — bukan toko yang berfungsi.
Toko aslinya perlu hosting PHP (VPS, cPanel, atau PrestaShop Hosting).

---

## 5. Rekomendasi

1. **Jangan** masukkan file ini ke folder `themes/`. Pakai sebagai spesifikasi.
2. Mulai dari **child theme Hummingbird** kalau pakai PrestaShop 9. Kalau perubahan markup
   terlalu dalam, devdocs PrestaShop justru menyarankan fork Hummingbird langsung daripada
   child theme.
3. Konversi design token (bagian 2) jadi variabel SCSS lebih dulu, sebelum menyentuh template.
4. Ganti responsive berbasis JS dengan `@media` query.
5. Pisahkan **scope native** (katalog, cart, checkout, login, manufacturer, search) dari
   **scope custom** (RFQ, field NPWP, progress gratis ongkir, promo popup, modal brand).
   Scope custom inilah yang menentukan timeline.
6. Siapkan foto produk asli 51 SKU — ini sering jadi bottleneck, bukan kodingnya.

---

## Referensi

- [PrestaShop 9 — Theme structure](https://devdocs.prestashop-project.org/9/themes/concepts/theme-structure/)
- [PrestaShop 9 — Templates](https://devdocs.prestashop-project.org/9/themes/concepts/templates/)
- [PrestaShop 9 — Parent/child theme](https://devdocs.prestashop-project.org/9/themes/reference/template-inheritance/parent-child-feature)
- [PrestaShop 9 — Creating a child theme](https://devdocs.prestashop-project.org/9/themes/create-a-theme/child-theme/)
- [PrestaShop 9 — Starting from Hummingbird](https://devdocs.prestashop-project.org/9/themes/create-a-theme/from-hummingbird/)
- [PrestaShop 9 — theme.yml](https://devdocs.prestashop-project.org/9/themes/getting-started/theme-yml)
