/**
 * api/products.js — Vercel Serverless Function (Node, tanpa dependensi)
 * =====================================================================
 * Proxy read-only ke PrestaShop Webservice. Dipakai kalau frontend butuh
 * data LIVE, bukan snapshot dari fetch_prestashop_products.py.
 *
 * Kenapa perlu proxy, bukan fetch langsung dari browser:
 *   1. API key PrestaShop = akses baca/tulis seluruh toko. Di frontend,
 *      key itu terbaca siapa pun dari view-source. Di sini key tinggal di
 *      process.env, tidak pernah ikut terkirim ke browser.
 *   2. shop.effori.co.id/api tidak mengirim header Access-Control-Allow-Origin,
 *      jadi fetch lintas-origin dari browser diblokir CORS.
 *
 * SETUP
 *   vercel env add PRESTASHOP_API_KEY        (Production + Preview)
 *   vercel env add PRESTASHOP_SHOP_URL       (opsional, default di bawah)
 *
 * PAKAI DARI FRONTEND
 *   fetch('/api/products?limit=60').then(r => r.json())
 *
 * Fungsi ini sengaja HANYA melayani GET dan hanya meneruskan parameter yang
 * ada di ALLOWED_PARAMS, supaya tidak bisa dipakai menulis atau mengintip
 * resource lain (customers, orders, ...).
 */

const DEFAULT_SHOP_URL = 'https://shop.effori.co.id';
const ALLOWED_PARAMS = ['limit', 'sort', 'filter[active]', 'filter[id]', 'display'];
const MAX_LIMIT = 300;
const UPSTREAM_TIMEOUT_MS = 25000;
const CACHE_SECONDS = 300;

function pickParams(query) {
  const out = new URLSearchParams();
  out.set('output_format', 'JSON');
  out.set('display', 'full');
  out.set('sort', '[id_ASC]');
  out.set('filter[active]', '[1]');

  for (const key of ALLOWED_PARAMS) {
    const value = query[key];
    if (value === undefined || value === null || value === '') continue;
    const str = Array.isArray(value) ? value[0] : String(value);

    if (key === 'limit') {
      // Terima "60" atau "0,60"; tolak apa pun selain angka dan koma.
      if (!/^\d+(,\d+)?$/.test(str)) continue;
      const parts = str.split(',').map(Number);
      const count = Math.min(parts.length === 2 ? parts[1] : parts[0], MAX_LIMIT);
      out.set('limit', parts.length === 2 ? `${parts[0]},${count}` : String(count));
      continue;
    }
    out.set(key, str);
  }
  return out;
}

/** Field multi-bahasa PrestaShop datang sebagai [{id, value}], bukan string. */
function ml(value) {
  if (value == null) return '';
  if (typeof value === 'string') return value.trim();
  if (Array.isArray(value)) {
    const first = value[0];
    if (first && typeof first === 'object') return String(first.value ?? '').trim();
    return first == null ? '' : String(first).trim();
  }
  if (typeof value === 'object') return ml(value.language ?? value.value);
  return String(value).trim();
}

function imgUrl(shopUrl, idImage) {
  if (!idImage) return null;
  const digits = String(idImage).split('').join('/');
  return `${shopUrl}/img/p/${digits}/${idImage}.jpg`;
}

function normalize(raw, shopUrl) {
  const assoc = raw.associations || {};
  const linkRewrite = ml(raw.link_rewrite);
  const images = (assoc.images || []).map((i) => String(i.id));
  const defaultImage = String(raw.id_default_image || '').trim() || images[0] || '';
  const qty = Number.parseInt(raw.quantity, 10) || 0;
  const priceNum = Number.parseFloat(raw.price);

  return {
    id: Number.parseInt(raw.id, 10),
    name: ml(raw.name),
    link_rewrite: linkRewrite,
    reference: (raw.reference || '').trim(),
    // Harga 0 di katalog ini berarti belum dipasang, bukan gratis.
    price: !Number.isFinite(priceNum) || priceNum <= 0 ? 'Call' : priceNum.toFixed(2),
    stock_qty: qty,
    stock_status: qty > 10 ? 'Stock Available' : 'Limited Stock',
    description_short: ml(raw.description_short),
    product_url: `${shopUrl}/${raw.id}-${linkRewrite}.html`,
    image_url: imgUrl(shopUrl, defaultImage),
    image_ids: images,
  };
}

module.exports = async (req, res) => {
  if (req.method !== 'GET') {
    res.setHeader('Allow', 'GET');
    return res.status(405).json({ error: 'Hanya GET yang dilayani.' });
  }

  const apiKey = process.env.PRESTASHOP_API_KEY;
  if (!apiKey) {
    // Jangan bocorkan detail konfigurasi ke pengunjung.
    console.error('PRESTASHOP_API_KEY belum diset di environment Vercel.');
    return res.status(500).json({ error: 'Layanan katalog belum dikonfigurasi.' });
  }

  const shopUrl = (process.env.PRESTASHOP_SHOP_URL || DEFAULT_SHOP_URL).replace(/\/+$/, '');
  const params = pickParams(req.query || {});
  const upstream = `${shopUrl}/api/products?${params.toString()}`;

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), UPSTREAM_TIMEOUT_MS);

  try {
    const auth = Buffer.from(`${apiKey}:`).toString('base64');
    const r = await fetch(upstream, {
      headers: { Authorization: `Basic ${auth}`, Accept: 'application/json' },
      signal: ctrl.signal,
    });

    if (r.status === 401) {
      console.error('PrestaShop menolak API key (401).');
      return res.status(502).json({ error: 'Katalog tidak dapat diakses.' });
    }
    if (!r.ok) {
      console.error(`PrestaShop HTTP ${r.status} untuk ${upstream}`);
      return res.status(502).json({ error: 'Katalog tidak dapat diakses.' });
    }

    const text = await r.text();
    if (!text.trim()) return res.status(200).json({ count: 0, products: [] });

    let data;
    try {
      data = JSON.parse(text);
    } catch {
      console.error('Balasan PrestaShop bukan JSON:', text.slice(0, 200));
      return res.status(502).json({ error: 'Format balasan katalog tidak dikenali.' });
    }

    const products = (data.products || []).map((p) => normalize(p, shopUrl));
    res.setHeader(
      'Cache-Control',
      `public, s-maxage=${CACHE_SECONDS}, stale-while-revalidate=${CACHE_SECONDS * 2}`
    );
    return res.status(200).json({
      generated_at: new Date().toISOString(),
      count: products.length,
      products,
    });
  } catch (err) {
    const aborted = err && err.name === 'AbortError';
    console.error('Gagal menghubungi PrestaShop:', err);
    return res
      .status(aborted ? 504 : 502)
      .json({ error: aborted ? 'Katalog tidak merespons.' : 'Katalog tidak dapat diakses.' });
  } finally {
    clearTimeout(timer);
  }
};
