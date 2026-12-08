#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_prestashop_products.py
============================
Tarik katalog produk dari PrestaShop Webservice API lalu tulis ke
`data/products.json` (+ `data/products.csv`) supaya bisa dibaca langsung
oleh index.html tanpa backend dan tanpa membocorkan API key.

KENAPA DI SINI, BUKAN DI BROWSER
--------------------------------
Dua alasan yang masing-masing sudah cukup untuk menolak fetch dari browser:

  1. API key PrestaShop = akses baca/tulis seluruh toko. Kalau ditaruh di
     JavaScript frontend, siapa pun bisa membacanya dari view-source.
  2. shop.effori.co.id/api TIDAK mengirim header Access-Control-Allow-Origin
     (sudah diperiksa), jadi fetch lintas-origin dari browser akan diblokir
     CORS walaupun key-nya kita abaikan.

Jadi skrip ini jalan di mesin Anda / di CI, bukan di browser pengunjung.

CARA PAKAI
----------
  1. PrestaShop admin -> Advanced Parameters -> Webservice -> Add new key
     Izinkan GET untuk: products, categories, stock_availables, images,
     manufacturers (secukupnya; jangan beri izin tulis).

  2. Set key sebagai environment variable (JANGAN ditulis di dalam file):

       PowerShell : $env:PRESTASHOP_API_KEY = "KEY_ANDA"
       bash       : export PRESTASHOP_API_KEY="KEY_ANDA"

  3. Jalankan:

       python fetch_prestashop_products.py
       python fetch_prestashop_products.py --limit 60 --report
       python fetch_prestashop_products.py --shop-url https://shop.effori.co.id

Aman diulang: file lama ditimpa utuh, tidak ada state tersembunyi.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests

# --------------------------------------------------------------------------
# KONFIGURASI
# --------------------------------------------------------------------------
DEFAULT_SHOP_URL = "https://shop.effori.co.id"
DEFAULT_OUT_DIR = "data"
PAGE_SIZE = 50              # PrestaShop tersendat kalau display=full diminta sekaligus
STOCK_THRESHOLD = 10        # samakan dengan fetch_catalog_assets.py
REQUEST_TIMEOUT = 45
RETRY_ATTEMPTS = 3
RETRY_BACKOFF = 2.0

ENV_KEY = "PRESTASHOP_API_KEY"


# --------------------------------------------------------------------------
# BENTUK DATA PRESTASHOP
# --------------------------------------------------------------------------
def ml(value: Any) -> str:
    """
    Ambil nilai dari field multi-bahasa PrestaShop.

    Dengan output_format=JSON, field seperti `name` datang sebagai
    [{"id": "1", "value": "Nama Produk"}] -- bukan string biasa. Diamkan
    saja kalau ternyata sudah string (bentuknya beda antar versi PS).
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):                       # {"language": {...}}
        return ml(value.get("language", value.get("value")))
    if isinstance(value, list):
        if not value:
            return ""
        first = value[0]
        if isinstance(first, dict):
            return str(first.get("value", "")).strip()
        return str(first).strip()
    return str(value).strip()


def ids_of(assoc: Any) -> list[str]:
    """associations.images -> ["12", "13"]."""
    if not isinstance(assoc, list):
        return []
    out = []
    for item in assoc:
        if isinstance(item, dict) and item.get("id") is not None:
            out.append(str(item["id"]))
        elif isinstance(item, (str, int)):
            out.append(str(item))
    return out


def img_path_url(shop_url: str, id_image: str | int) -> str:
    """
    URL gambar yang SELALU valid, tidak bergantung setelan Friendly URL:
    id 1234 -> /img/p/1/2/3/4/1234.jpg
    """
    digits = "/".join(str(id_image))
    return f"{shop_url.rstrip('/')}/img/p/{digits}/{id_image}.jpg"


def img_friendly_url(shop_url: str, id_image: str | int,
                     link_rewrite: str, image_type: str = "home_default") -> str:
    """URL gambar versi Friendly URL: /{id_image}-{type}/{link_rewrite}.jpg"""
    return (f"{shop_url.rstrip('/')}/{id_image}-{image_type}/"
            f"{link_rewrite or 'product'}.jpg")


def stock_status(qty: int) -> str:
    if qty == 0:
        return "Out of Stock"
    return "Stock Available" if qty > STOCK_THRESHOLD else "Limited Stock"


def display_price(raw: Any) -> str:
    """
    Katalog ini dijual dengan skema "Call", jadi harga 0 bukan gratis --
    artinya harga belum dipasang. Jangan pernah tampilkan "Rp 0".
    """
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return "Call"
    return "Call" if value <= 0 else f"{value:.2f}"


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
class WebserviceError(RuntimeError):
    pass


def make_session(api_key: str) -> requests.Session:
    s = requests.Session()
    s.auth = (api_key, "")          # key jadi username, password kosong
    s.headers.update({
        "Accept": "application/json",
        "User-Agent": "effori-catalog-sync/1.0",
    })
    return s


def get_json(session: requests.Session, shop_url: str, resource: str,
             params: dict[str, Any] | None = None) -> dict:
    url = urljoin(shop_url.rstrip("/") + "/api/", resource.lstrip("/"))
    params = dict(params or {})
    params["output_format"] = "JSON"

    last_err = ""
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            r = session.get(url, params=params, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            last_err = f"{type(exc).__name__}: {exc}"
            if attempt < RETRY_ATTEMPTS:
                time.sleep(RETRY_BACKOFF * attempt)
                continue
            raise WebserviceError(f"{url} gagal diakses -- {last_err}") from exc

        if r.status_code == 401:
            raise WebserviceError(
                "401 Unauthorized. API key salah, belum aktif, atau resource "
                f"'{resource}' belum dicentang GET-nya di Advanced Parameters "
                "-> Webservice."
            )
        if r.status_code == 404:
            return {}                                   # resource kosong
        if r.status_code in (429, 500, 502, 503, 504) and attempt < RETRY_ATTEMPTS:
            time.sleep(RETRY_BACKOFF * attempt)
            continue
        if r.status_code >= 400:
            raise WebserviceError(f"HTTP {r.status_code} dari {url}\n{r.text[:400]}")

        if not r.content.strip():
            return {}
        try:
            return r.json()
        except ValueError:
            # PrestaShop kadang balas XML walau diminta JSON (mis. halaman error)
            raise WebserviceError(
                f"Balasan dari {url} bukan JSON. 400 karakter pertama:\n{r.text[:400]}"
            ) from None
    raise WebserviceError(f"{url} gagal setelah {RETRY_ATTEMPTS} percobaan -- {last_err}")


# --------------------------------------------------------------------------
# PENGAMBILAN
# --------------------------------------------------------------------------
def fetch_categories(session: requests.Session, shop_url: str) -> dict[str, str]:
    """{id_category: nama} supaya produk bisa menampilkan nama, bukan angka."""
    data = get_json(session, shop_url, "categories", {"display": "[id,name]"})
    out: dict[str, str] = {}
    for cat in data.get("categories", []) or []:
        out[str(cat.get("id"))] = ml(cat.get("name"))
    return out


def fetch_products(session: requests.Session, shop_url: str,
                   limit: int | None, include_inactive: bool) -> list[dict]:
    products: list[dict] = []
    offset = 0
    while True:
        page = PAGE_SIZE if limit is None else min(PAGE_SIZE, limit - len(products))
        if page <= 0:
            break
        params: dict[str, Any] = {
            "display": "full",
            "limit": f"{offset},{page}",
            "sort": "[id_ASC]",
        }
        if not include_inactive:
            params["filter[active]"] = "[1]"

        data = get_json(session, shop_url, "products", params)
        batch = data.get("products", []) or []
        if not batch:
            break
        products.extend(batch)
        print(f"  [v] {len(products)} produk terambil...")
        if len(batch) < page:
            break
        offset += page
    return products


def normalize(raw: dict, categories: dict[str, str], shop_url: str) -> dict:
    assoc = raw.get("associations") or {}
    link_rewrite = ml(raw.get("link_rewrite"))
    cat_ids = ids_of(assoc.get("categories"))
    image_ids = ids_of(assoc.get("images"))

    default_image = str(raw.get("id_default_image") or "").strip()
    if not default_image and image_ids:
        default_image = image_ids[0]

    try:
        qty = int(float(raw.get("quantity") or 0))
    except (TypeError, ValueError):
        qty = 0

    default_cat = str(raw.get("id_category_default") or "")
    cat_names = [categories.get(c, "") for c in cat_ids]
    cat_names = [c for c in cat_names if c and c.lower() not in ("root", "home")]

    return {
        "id": int(raw.get("id") or 0),
        "name": ml(raw.get("name")),
        "link_rewrite": link_rewrite,
        "reference": (raw.get("reference") or "").strip(),
        "active": str(raw.get("active") or "") in ("1", "true", "True"),
        "category_default": categories.get(default_cat, ""),
        "categories": cat_names,
        "price": display_price(raw.get("price")),
        "price_raw": raw.get("price"),
        "stock_qty": qty,
        "stock_status": stock_status(qty),
        "description_short": ml(raw.get("description_short")),
        "product_url": f"{shop_url.rstrip('/')}/{raw.get('id')}-{link_rewrite}.html",
        "image_url": img_path_url(shop_url, default_image) if default_image else None,
        "image_url_friendly": (
            img_friendly_url(shop_url, default_image, link_rewrite)
            if default_image else None
        ),
        "image_ids": image_ids,
        "manufacturer_id": str(raw.get("id_manufacturer") or "") or None,
    }


# --------------------------------------------------------------------------
# EKSPOR
# --------------------------------------------------------------------------
CSV_FIELDS = ["id", "name", "link_rewrite", "reference", "category_default",
              "price", "stock_qty", "stock_status", "product_url", "image_url"]


def export(items: list[dict], out_dir: Path, shop_url: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "products.json"
    csv_path = out_dir / "products.csv"

    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": f"{shop_url.rstrip('/')}/api/products",
        "count": len(items),
        "products": items,
    }
    with json_path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)

    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        w.writeheader()
        for it in items:
            w.writerow(it)

    return json_path, csv_path


def print_report(items: list[dict]) -> None:
    print("\n" + "-" * 78)
    print(f"{'ID':>4}  {'Nama':<44} {'Qty':>4}  {'Status':<16} Harga")
    print("-" * 78)
    for it in items:
        print(f"{it['id']:>4}  {it['name'][:44]:<44} {it['stock_qty']:>4}  "
              f"{it['stock_status']:<16} {it['price']}")
    print("-" * 78)


# --------------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(
        description="Tarik produk dari PrestaShop Webservice ke data/products.json")
    ap.add_argument("--shop-url", default=os.environ.get("PRESTASHOP_SHOP_URL",
                                                         DEFAULT_SHOP_URL))
    ap.add_argument("--out", default=DEFAULT_OUT_DIR)
    ap.add_argument("--limit", type=int, default=None,
                    help="ambil maksimal N produk (default: semua)")
    ap.add_argument("--include-inactive", action="store_true",
                    help="ikutkan produk non-aktif")
    ap.add_argument("--report", action="store_true",
                    help="cetak tabel ringkas seluruh produk")
    args = ap.parse_args()

    api_key = os.environ.get(ENV_KEY, "").strip()
    if not api_key:
        print(f"[x] Environment variable {ENV_KEY} belum diset.\n", file=sys.stderr)
        print("    PowerShell : $env:PRESTASHOP_API_KEY = \"KEY_ANDA\"", file=sys.stderr)
        print("    bash       : export PRESTASHOP_API_KEY=\"KEY_ANDA\"\n", file=sys.stderr)
        print("    Buat key di PrestaShop admin -> Advanced Parameters -> Webservice.",
              file=sys.stderr)
        print("    Jangan tulis key di dalam file skrip atau di JavaScript frontend.",
              file=sys.stderr)
        return 2

    shop_url = args.shop_url.rstrip("/")
    print(f"[i] Toko   : {shop_url}")
    print(f"[i] API key: ...{api_key[-4:]} (dari {ENV_KEY}, tidak dicetak utuh)")

    session = make_session(api_key)
    try:
        print("[1/3] Ambil daftar kategori...")
        categories = fetch_categories(session, shop_url)
        print(f"      [v] {len(categories)} kategori")

        print("[2/3] Ambil produk (display=full)...")
        raw_products = fetch_products(session, shop_url, args.limit,
                                      args.include_inactive)
    except WebserviceError as exc:
        print(f"\n[x] {exc}", file=sys.stderr)
        return 1

    if not raw_products:
        print("\n[!] Tidak ada produk terambil. Cek filter aktif / izin resource.",
              file=sys.stderr)
        return 1

    items = [normalize(p, categories, shop_url) for p in raw_products]
    items.sort(key=lambda r: r["id"])

    print("[3/3] Tulis hasil...")
    json_path, csv_path = export(items, Path(args.out), shop_url)

    if args.report:
        print_report(items)

    no_image = [it["id"] for it in items if not it["image_url"]]
    no_cat = [it["id"] for it in items if not it["category_default"]]

    print("\n" + "=" * 66)
    print(f"[v] Produk       : {len(items)}")
    print(f"[v] Kategori     : {len(categories)}")
    print(f"[v] Tanpa gambar : {len(no_image)}" + (f" -> id {no_image}" if no_image else ""))
    print(f"[v] Tanpa kategori: {len(no_cat)}" + (f" -> id {no_cat}" if no_cat else ""))
    print(f"[v] JSON         : {json_path}")
    print(f"[v] CSV          : {csv_path}")
    print("=" * 66)
    return 0


if __name__ == "__main__":
    sys.exit(main())
