/**
 * products-live.js — jembatan katalog PrestaShop -> UI homepage
 * =============================================================
 * Membaca snapshot `data/products.json` (hasil fetch_prestashop_products.py)
 * dan mengubahnya ke bentuk kartu produk yang dipakai index.html.
 *
 * Tidak ada API key di sini, dan memang tidak boleh ada: file ini jalan di
 * browser pengunjung. Yang dibacanya cuma JSON statis yang sudah disaring,
 * sama seperti gambar atau logo.
 *
 * Pemakaian di index.html:
 *   EfforiLive.load().then(({ products }) => ...)
 *
 * Kalau file JSON belum ada (katalog belum pernah ditarik), load() memberi
 * daftar kosong dan homepage tetap jalan dengan katalog contohnya.
 */
(function (w) {
  'use strict';

  var SOURCE = './data/products.json';

  // Urutan penting: pola yang lebih spesifik harus di atas. Dicocokkan ke
  // fetch_catalog_assets.py supaya brand di toko dan di homepage tidak beda.
  var BRANDS = [
    ['AVer', /\bAVer\b/i],
    ['Apple', /\bApple\b/i],
    ['Aten', /\bAten\b/i],
    ['APC', /\bAPC\b/i],
    ['B-Tech', /\bB[-\s]?Tech\b/i],
    ['Belyst', /\bBelyst\b/i],
    ['Bluestream', /\bBluestream\b/i],
    ['Clockaudio', /\bClockaudio\b/i],
    ['Crestron', /\bCrestron\b/i],
    ['Dell', /\bDell\b/i],
    ['Elmo', /\bElmo\b/i],
    ['Extron', /\bExtron\b/i],
    ['HP', /\bHP\s+Elitebook\b/i],
    ['Heckler', /\bHeckler\b/i],
    ['JK Screen', /\bJK\s+Screen\b/i],
    ['Jabra', /\bJabra\b/i],
    ['Kramer', /\bKramer\b/i],
    ['LG', /\bLG\b/i],
    ['Liberty', /\bLiberty\b|\bDigitalLinx\b/i],
    ['Lindy', /\bLindy\b/i],
    ['Logitech', /\bLogitech\b/i],
    ['Neat', /\bNeat\b/i],
    ['Pixelscreen', /\bPixelscreen\b/i],
    ['Poly', /\bPoly(com)?\b/i],
    ['Samsung', /\bSamsung\b/i],
    ['Shure', /\bShure\b/i],
    ['Sonance', /\bSonance\b/i],
    ['TP-Link', /\bTP[-\s]?Link\b/i],
    ['World Screen', /\bWorld\s+Screen\b/i],
    ['Yealink', /\bYealink\b/i],
  ];

  // Katalog contoh bawaan PrestaShop (kaos Hummingbird, poster, mug, ...).
  // Masih ada di toko dan ikut terbawa API, tapi bukan produk Effori.
  var DEMO_CATEGORIES = ['Men', 'Women', 'Art', 'Home Accessories',
                         'Stationery', 'Clothes', 'Accessories'];
  var DEMO_NAME = /hummingbird|framed poster|mountain fox|brown bear|the best is yet to come|today is a good day|the adventure begins|mug |vase|cushion|notebook|sweater|t-?shirt/i;

  function isDemo(p) {
    if (DEMO_CATEGORIES.indexOf(p.category_default) !== -1) return true;
    return DEMO_NAME.test(p.name || '');
  }

  function slug(s) {
    return String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  }

  function brandOf(name) {
    for (var i = 0; i < BRANDS.length; i++) {
      if (BRANDS[i][1].test(name)) return BRANDS[i][0];
    }
    return '';
  }

  /** Buang nama brand dari depan judul supaya kartu tidak menulisnya dua kali. */
  function modelOf(name, brand) {
    if (!brand) return name;
    var stripped = name.replace(new RegExp('^' + brand.replace(/[-[\]{}()*+?.,\\^$|#\s]/g, '\\$&') + '\\s*', 'i'), '').trim();
    return stripped || name;
  }

  function toCard(p) {
    var brand = brandOf(p.name || '');
    return {
      id: 'ps-' + p.id,
      b: brand ? slug(brand) : 'lain',
      brandName: brand || 'Lain-lain',
      n: modelOf(p.name || '', brand),
      cat: p.category_default || 'Perangkat Audio Visual',
      // Harga tetap 0: storefront memakai mode "Call". Angka asli dari toko
      // ada di p.price kalau suatu saat mau ditampilkan.
      price: 0,
      stock: typeof p.stock_qty === 'number' ? p.stock_qty : 0,
      // Produk asli belum punya ulasan. Jangan dikarang: null = blok rating
      // tidak dirender, bukan "0.0 (0 ulasan)".
      rating: null,
      reviews: null,
      ds: p.datasheet_url || null,
      img: p.image_url || '',
      shopUrl: p.product_url || '',
      sku: (p.reference || '').trim(),
      live: true,
    };
  }

  w.EfforiLive = {
    source: SOURCE,

    load: function () {
      return fetch(SOURCE, { cache: 'no-cache' })
        .then(function (r) {
          if (!r.ok) throw new Error('HTTP ' + r.status);
          return r.json();
        })
        .then(function (d) {
          var all = (d && d.products) || [];
          var kept = all.filter(function (p) { return !isDemo(p); });
          return {
            generatedAt: (d && d.generated_at) || '',
            total: all.length,
            skippedDemo: all.length - kept.length,
            products: kept.map(toCard),
          };
        })
        .catch(function (err) {
          // Belum ditarik, atau dibuka via file:// -- homepage tetap jalan.
          console.warn('[EfforiLive] ' + SOURCE + ' tidak terbaca:', err.message);
          return { generatedAt: '', total: 0, skippedDemo: 0, products: [] };
        });
    },
  };
})(window);
