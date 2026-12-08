#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_catalog_assets.py
=======================
Menyiapkan katalog produk PrestaShop dari rekap dead stock Effori.

Alur:
  1. Baca file Excel rekap dead stock (header di baris 5, data mulai baris 6).
  2. Deteksi Brand tiap item, kelompokkan ke folder dataset_products/<Brand>/.
  3. Cari + download gambar produk (.jpg/.png) dan datasheet (.pdf) resmi.
  4. Tulis products_dataset.csv dan products_dataset.json siap import PrestaShop.

Pemakaian:
    python fetch_catalog_assets.py                 # parse + coba ambil aset
    python fetch_catalog_assets.py --skip-assets   # hanya bangun CSV/JSON (cepat)
    python fetch_catalog_assets.py --only AVer     # proses satu brand saja
    python fetch_catalog_assets.py --report        # cetak ringkasan aset yang hilang

CATATAN PENTING soal pencarian otomatis
---------------------------------------
Mesin pencari publik (DuckDuckGo, Bing, Google, Startpage, Ecosia) MEMBLOKIR
akses programatik dari mesin ini -- DuckDuckGo membalas HTTP 202 halaman
anti-bot, Bing membalas halaman tanpa hasil organik. Jadi scraping mesin
pencari TIDAK bisa diandalkan dan skrip ini tidak memakainya sebagai sumber
utama. Urutan sumber aset yang dipakai:

    1. manual_sources.csv   <- URL yang Anda isi sendiri (prioritas tertinggi)
    2. file lokal           <- file yang Anda drop ke folder brand
    3. search API           <- hanya jika SERPER_API_KEY / GOOGLE_CSE_* diisi

Semua file yang terdownload DIVALIDASI (magic bytes + ukuran minimum), jadi
halaman error HTML tidak akan pernah tersimpan sebagai .jpg atau .pdf.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import pandas as pd
import requests

# --------------------------------------------------------------------------
# KONFIGURASI
# --------------------------------------------------------------------------
EXCEL_FILE = os.environ.get(
    "EFFORI_EXCEL",
    r"C:\Users\rudit\Downloads\Rekap Dead Stock Diatas 120 hari as per 30 November 2026.xlsx",
)
OUTPUT_DIR = Path("dataset_products")
HEADER_ROW = 4          # 0-indexed -> baris ke-5 di Excel
COL_NAME = "Item Name"
COL_STOCK = "Stock"
STOCK_THRESHOLD = 10    # > 10 => "Stock Available", <= 10 => "Limited Stock"

REQUEST_TIMEOUT = 20
POLITE_DELAY = 1.0      # jeda antar item agar tidak kena rate-limit
MIN_IMAGE_BYTES = 3 * 1024
MIN_PDF_BYTES = 10 * 1024

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9,id;q=0.8",
}

# Brand yang benar-benar muncul di rekap, diurutkan dari pola paling spesifik.
# Format: (nama brand kanonik, daftar pola regex pendeteksi)
BRAND_PATTERNS: list[tuple[str, list[str]]] = [
    ("AVer",        [r"\bAVer\s+Information\b", r"\bAVer\b"]),
    ("Apple",       [r"\bApple\b"]),
    ("Aten",        [r"\bAten\b"]),
    ("APC",         [r"\bAPC\b"]),
    ("B-Tech",      [r"\bB[-\s]?Tech\b"]),
    ("Belyst",      [r"\bBelyst\b"]),
    ("Bluestream",  [r"\bBluestream\b"]),
    ("Clockaudio",  [r"\bClockaudio\b"]),
    ("Crestron",    [r"\bCrestron\b"]),
    ("Dell",        [r"\bNB\s*-\s*Dell\b", r"\bDell\b"]),
    ("Elmo",        [r"\bElmo\b"]),
    ("Extron",      [r"\bExtron\b"]),
    ("HP",          [r"\bNB\s*-\s*HP\b", r"\bHP\s+Elitebook\b"]),
    ("Heckler",     [r"\bHeckler\b"]),
    ("JK Screen",   [r"\bJK\s+Screen\b"]),
    ("Jabra",       [r"\bJabra\b"]),
    ("Kramer",      [r"\bKramer\b"]),
    ("LG",          [r"\bLG\b"]),
    ("Liberty",     [r"\bLiberty\b", r"\bDigitalLinx\b"]),
    ("Lindy",       [r"\bLindy\b"]),
    ("Logitech",    [r"\bLogitech\b"]),
    ("Neat",        [r"\bNeat\s+(Pad|Bar|Board|Frame)\b", r"\bNeat\b"]),
    ("Pixelscreen", [r"\bPixelscreen\b"]),
    ("Poly",        [r"\bPoly\b", r"\bPolycom\b"]),
    ("Samsung",     [r"\bSamsung\b"]),
    ("Shure",       [r"\bShure\b"]),
    ("Sonance",     [r"\bSonance\b"]),
    ("TP-Link",     [r"\bTP[-\s]?Link\b"]),
    ("World Screen",[r"\bWorld\s+Screen\b"]),
    ("Yealink",     [r"\bYealink\b"]),
]
UNKNOWN_BRAND = "Lain-lain"

# Kategori produk untuk PrestaShop: NAMA TEKS, bukan ID angka.
# PrestaShop menolak ID 1 dan 2 (Root / Home), jadi kolom category wajib
# berisi nama kategori. Urutan penting - aturan pertama yang cocok menang,
# jadi penanda perangkat yang kuat (Transmitter, Receiver, DM Lite) harus
# diperiksa SEBELUM kata umum seperti "Cable" atau "Extension".
CATEGORY_RULES: list[tuple[str, str]] = [
    # 1. penanda perangkat spesifik - menang atas kata generik
    ("Switcher & Extender",
     r"DM Lite|Transmitter|Receiver|Splitter|Switcher|Matrix|Scaler|"
     r"CrossPoint|NetworkHD|Encoder|\bKVM\b|Extender"),
    ("Presentasi Nirkabel", r"RoomCast|Wireless Presentation|Presentation System"),
    ("Layar Proyeksi",
     r"Motorized Screen|Screen Projector|Projector Manual|Pixelscreen|"
     r"JK Screen|World Screen|Screen Motorized"),
    ("Visual Presenter", r"Visual Presenter|Document Camera|MX-P|OX-1"),
    # 2. aksesori fisik
    ("Docking & Hub", r"Docking|\bHub\b"),
    ("Kabel & Adapter", r"\bCable\b|\bKabel\b|\bCord\b|\bAdapter|Extension|Tether|USBC"),
    ("Jaringan & Switch", r"Gigabit|Desktop Switch|TL-SG|Ethernet Module"),
    ("Switcher & Extender", r"\bSwitch\b"),
    ("Mounting & Bracket",
     r"\bMount\b|Mounting|Bracket|VESA|Ring Kit|Table Stand|Wall Mount|\bStand\b"),
    # 3. perangkat utama
    ("Video Bar", r"Video Bar|MeetUp|Rally Bar"),
    ("Kamera Konferensi", r"\bCam\d|\bVC\d|PanaCast|\bPTZ\b|Camera|Kamera|Cam520|VB342|\b34\d\+"),
    ("Touch Panel & Kontrol",
     r"Touch Screen|Touch Panel|Console|Controller|Neat Pad|TST-|scheduling display"),
    ("Mikrofon", r"Microphone|Mikrofon|Bodypack|Handheld|Lavalier|PG58|\bCVL\b|MXA"),
    ("Speaker & Audio", r"Speaker|Loudspeaker|Soundbar|Invisible Series|Amplifier"),
    ("Monitor & Signage", r"\bMonitor\b|Signage|\bDisplay\b|Player Box"),
    ("Komputer & Aksesori", r"Mac Mini|Battery Set|\bNB\s*-"),
]
DEFAULT_CATEGORY = "Perangkat Audio Visual"

# Catatan kerja internal - tidak pernah diekspor ke CSV/JSON katalog.
INTERNAL_FIELDS = {"search_query", "asset_note"}

# --------------------------------------------------------------------------
# BATAS PANJANG NAMA / SLUG
# --------------------------------------------------------------------------
# PrestaShop menolak produk kalau link_rewrite > 128 karakter. Kita pakai 120
# supaya masih ada ruang untuk suffix anti-duplikat.
NAME_LIMIT = 128
LINK_REWRITE_LIMIT = 120

# Nama hasil copy-paste marketplace yang kelewat panjang. Kuncinya nama ASLI
# dari Excel (bukan id), supaya tetap cocok walau urutan baris berubah.
NAME_OVERRIDES: dict[str, str] = {
    "Docking Station 8 Ports USB C Hub Alumunium Adjustable HD 4K USB3.0 "
    "Multifunction 8 in 1 USB C HUB Laptop Docking Station Stand, color: "
    "8 in 1 docking stand (HD, USBx2, USB C, PD,TF,SD) Grey":
        "Docking Station 8 Ports USB C Hub Stand Grey",
}


def clean_name(name: str, cap: int = NAME_LIMIT) -> str:
    """
    Rapikan nama produk TANPA mengubah makna: buang ekor "color: ..." dan
    suffix "_12" gaya marketplace, lalu potong di batas kata kalau masih
    lebih panjang dari cap.

    Catatan: sengaja TIDAK melakukan dedup frasa. Percobaan dedup merusak arti
    (mis. "DisplayPort to HDMI, Mini DisplayPort to HDMI" jadi "DisplayPort
    Mini") -- untuk katalog AV beda itu penting.
    """
    s = re.sub(r",?\s*color\s*:\s*.*$", "", name, flags=re.IGNORECASE)
    s = re.sub(r"_\d+$", "", s)
    s = normalize_spaces(s).strip(" ,-")
    if len(s) <= cap:
        return s
    cut = s[:cap]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.strip(" ,-") or name[:cap]


def make_link_rewrite(name: str, used: set[str], cap: int = LINK_REWRITE_LIMIT) -> str:
    """Slug URL <= cap karakter, dijamin unik di seluruh katalog."""
    base = slugify(name, maxlen=cap)
    if len(base) >= cap and "-" in base:
        base = base[: base.rfind("-")]
    base = base.strip("-").lower() or "item"
    slug = base
    n = 2
    while slug in used:
        suffix = f"-{n}"
        slug = base[: cap - len(suffix)].strip("-") + suffix
        n += 1
    used.add(slug)
    return slug


def detect_category(item_name: str) -> str:
    """Kategori teks untuk PrestaShop. Tidak pernah mengembalikan ID angka."""
    for category, pattern in CATEGORY_RULES:
        if re.search(pattern, item_name, re.IGNORECASE):
            return category
    return DEFAULT_CATEGORY


def to_public_url(local_path: str | None, base_url: str = "") -> str | None:
    """
    Ubah path lokal Windows (dataset_products\\AVer\\001-x.png) menjadi URL
    yang bisa diunduh PrestaShop. Backslash -> slash; diberi awalan base_url
    kalau diisi. Tanpa base_url hasilnya path relatif, yang HANYA berguna
    bila folder dataset_products benar-benar disajikan di web root.
    """
    if not local_path:
        return None
    rel = str(local_path).replace("\\", "/").lstrip("./")
    if not base_url:
        return rel
    return f"{base_url.rstrip('/')}/{rel}"

# Domain resmi per brand -- dipakai untuk memberi skor hasil search API,
# supaya aset "resmi" diprioritaskan di atas marketplace / blog.
OFFICIAL_DOMAINS: dict[str, list[str]] = {
    "AVer": ["aver.com", "averusa.com"],
    "Apple": ["apple.com"],
    "Aten": ["aten.com"],
    "APC": ["apc.com", "se.com"],
    "B-Tech": ["btechavmounts.com"],
    "Bluestream": ["bluestreamtech.com"],
    "Clockaudio": ["clockaudio.com"],
    "Crestron": ["crestron.com"],
    "Dell": ["dell.com"],
    "Elmo": ["elmousa.com", "elmoeurope.com"],
    "Extron": ["extron.com"],
    "HP": ["hp.com"],
    "Heckler": ["hecklerdesign.com"],
    "Jabra": ["jabra.com"],
    "Kramer": ["kramerav.com"],
    "LG": ["lg.com"],
    "Liberty": ["libertycable.com", "digitallinx.com"],
    "Lindy": ["lindy.co.uk", "lindy.com"],
    "Logitech": ["logitech.com"],
    "Neat": ["neat.no"],
    "Poly": ["poly.com", "hp.com"],
    "Samsung": ["samsung.com"],
    "Shure": ["shure.com"],
    "Sonance": ["sonance.com"],
    "TP-Link": ["tp-link.com"],
    "Yealink": ["yealink.com"],
}


# --------------------------------------------------------------------------
# UTIL
# --------------------------------------------------------------------------
def _setup_console() -> None:
    """Pastikan stdout bisa menampilkan simbol unicode di Windows."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def normalize_spaces(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"\s+", " ", text).strip()


def detect_brand(item_name: str) -> str:
    for brand, patterns in BRAND_PATTERNS:
        for pat in patterns:
            if re.search(pat, item_name, re.IGNORECASE):
                return brand
    return UNKNOWN_BRAND


def extract_reference(item_name: str) -> str:
    """
    Ambil part number produsen dari tanda kurung terakhir, mis.
    '... (HD-RX-101-C-E)' -> 'HD-RX-101-C-E'. Berguna sebagai 'reference'
    di PrestaShop dan membuat query pencarian jauh lebih akurat.
    """
    candidates = re.findall(r"\(([^()]{3,40})\)", item_name)
    for cand in reversed(candidates):
        c = cand.strip()
        # part number: ada angka, tidak mengandung spasi berlebih / kata umum
        if re.search(r"\d", c) and len(c.split()) <= 2 and not re.search(
            r"\b(ex|stock|unit|inch|in\.|cm|mm|m|pcs|set|m\)|M\)|F\))\b", c, re.IGNORECASE
        ):
            return c
    return ""


def slugify(text: str, maxlen: int = 80) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")
    text = re.sub(r"-{2,}", "-", text)
    return text[:maxlen].strip("-").lower() or "item"


def safe_dirname(text: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "_", text).strip() or "Lain-lain"


def stock_status(qty: int) -> str:
    return "Stock Available" if qty > STOCK_THRESHOLD else "Limited Stock"


# --------------------------------------------------------------------------
# RETRY  (jaringan di sini terbukti flaky: ~1 dari 6 request gagal sesaat)
# --------------------------------------------------------------------------
RETRY_ATTEMPTS = 3
RETRY_BACKOFF = 2.0


def request_with_retry(session: requests.Session, method: str, url: str, **kwargs):
    """
    Jalankan request dengan retry + backoff untuk error koneksi sementara.
    Mengembalikan (response, error_string). Salah satunya pasti None.
    """
    last = ""
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            resp = session.request(method, url, **kwargs)
            # 429 / 5xx layak dicoba lagi; 4xx lain tidak akan berubah
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < RETRY_ATTEMPTS:
                last = f"HTTP {resp.status_code}"
                time.sleep(RETRY_BACKOFF * attempt)
                continue
            return resp, None
        except Exception as exc:
            last = f"{type(exc).__name__}"
            if attempt < RETRY_ATTEMPTS:
                time.sleep(RETRY_BACKOFF * attempt)
    return None, f"{last} setelah {RETRY_ATTEMPTS}x percobaan"


# --------------------------------------------------------------------------
# VALIDASI FILE  (inilah yang mencegah halaman HTML tersimpan sebagai .jpg)
# --------------------------------------------------------------------------
IMAGE_SIGNATURES = {
    b"\xff\xd8\xff": "jpg",
    b"\x89PNG\r\n\x1a\n": "png",
    b"GIF87a": "gif",
    b"GIF89a": "gif",
}


def sniff_image(blob: bytes) -> str | None:
    for sig, ext in IMAGE_SIGNATURES.items():
        if blob.startswith(sig):
            return ext
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        return "webp"
    return None


def is_pdf(blob: bytes) -> bool:
    return blob[:5] == b"%PDF-"


def looks_like_html(blob: bytes) -> bool:
    head = blob[:1024].lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html") or b"<body" in head


def download_validated(url: str, kind: str, dest_dir: Path, stem: str,
                       session: requests.Session) -> tuple[Path | None, str]:
    """
    Download lalu validasi isi file. Mengembalikan (path, keterangan).
    kind: 'image' atau 'pdf'.
    """
    resp, err = request_with_retry(
        session, "GET", url, headers=HEADERS, timeout=REQUEST_TIMEOUT,
        stream=True, allow_redirects=True)
    if err:
        return None, f"request gagal: {err}"

    if resp.status_code != 200:
        return None, f"HTTP {resp.status_code}"

    # batasi unduhan agar tidak menarik file raksasa
    chunks, total = [], 0
    try:
        for chunk in resp.iter_content(chunk_size=65536):
            chunks.append(chunk)
            total += len(chunk)
            if total > 40 * 1024 * 1024:
                break
    except Exception as exc:
        return None, f"stream putus: {type(exc).__name__}"
    blob = b"".join(chunks)

    if looks_like_html(blob):
        return None, "server mengirim halaman HTML, bukan file"

    if kind == "image":
        ext = sniff_image(blob)
        if not ext:
            return None, "bukan file gambar yang valid"
        if len(blob) < MIN_IMAGE_BYTES:
            return None, f"gambar terlalu kecil ({len(blob)} B)"
        out = dest_dir / f"{stem}.{ext}"
    else:
        if not is_pdf(blob):
            return None, "bukan file PDF yang valid"
        if len(blob) < MIN_PDF_BYTES:
            return None, f"PDF terlalu kecil ({len(blob)} B)"
        out = dest_dir / f"{stem}-datasheet.pdf"

    out.write_bytes(blob)
    return out, f"{len(blob)//1024} KB"


# --------------------------------------------------------------------------
# SUMBER ASET
# --------------------------------------------------------------------------
MANUAL_CSV = "manual_sources.csv"
MANUAL_FIELDS = ["id", "product_name", "brand", "image_url", "datasheet_url"]


def load_manual_sources(out_dir: Path) -> dict[int, dict]:
    """Baca manual_sources.csv -> {id: {'image_url':..., 'datasheet_url':...}}."""
    path = out_dir / MANUAL_CSV
    if not path.exists():
        return {}
    table: dict[int, dict] = {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            try:
                pid = int(str(row.get("id", "")).strip())
            except (TypeError, ValueError):
                continue
            table[pid] = {
                "image_url": (row.get("image_url") or "").strip(),
                "datasheet_url": (row.get("datasheet_url") or "").strip(),
            }
    return table


def write_manual_template(out_dir: Path, records: list[dict]) -> Path:
    """
    Tulis/segarkan template manual_sources.csv berisi item yang asetnya belum
    lengkap, supaya tinggal ditempel URL resminya lalu skrip dijalankan ulang.
    URL yang sudah diisi sebelumnya dipertahankan.
    """
    path = out_dir / MANUAL_CSV
    existing = load_manual_sources(out_dir)
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANUAL_FIELDS)
        writer.writeheader()
        for rec in records:
            if rec["local_image_path"] and rec["local_datasheet_path"]:
                continue  # sudah lengkap, tidak perlu diisi manual
            prev = existing.get(rec["id"], {})
            writer.writerow({
                "id": rec["id"],
                "product_name": rec["product_name"],
                "brand": rec["brand"],
                "image_url": prev.get("image_url", ""),
                "datasheet_url": prev.get("datasheet_url", ""),
            })
    return path


def find_local_asset(brand_dir: Path, stem: str, kind: str) -> Path | None:
    """Pungut file yang sudah ada di folder brand (hasil run sebelumnya / drop manual)."""
    exts = ["jpg", "jpeg", "png", "webp", "gif"] if kind == "image" else ["pdf"]
    suffix = "" if kind == "image" else "-datasheet"
    for ext in exts:
        cand = brand_dir / f"{stem}{suffix}.{ext}"
        if cand.exists() and cand.stat().st_size >= (
            MIN_IMAGE_BYTES if kind == "image" else MIN_PDF_BYTES
        ):
            return cand
    return None


def search_api(query: str, kind: str, brand: str, session: requests.Session) -> str | None:
    """
    Cari URL aset lewat search API berbayar/berkuota, HANYA jika kredensial ada.
    Didukung: Serper.dev (SERPER_API_KEY) dan Google Programmable Search
    (GOOGLE_CSE_KEY + GOOGLE_CSE_CX). Tanpa kredensial -> None.
    """
    serper = os.environ.get("SERPER_API_KEY")
    cse_key, cse_cx = os.environ.get("GOOGLE_CSE_KEY"), os.environ.get("GOOGLE_CSE_CX")
    official = OFFICIAL_DOMAINS.get(brand, [])
    urls: list[str] = []

    try:
        if serper:
            endpoint = "https://google.serper.dev/images" if kind == "image" else "https://google.serper.dev/search"
            payload = {"q": query if kind == "image" else f"{query} datasheet filetype:pdf"}
            r, err = request_with_retry(
                session, "POST", endpoint,
                headers={"X-API-KEY": serper, "Content-Type": "application/json"},
                json=payload, timeout=REQUEST_TIMEOUT)
            if err:
                return None
            if r.status_code in (401, 403):
                raise RuntimeError(
                    f"Serper menolak API key (HTTP {r.status_code}). "
                    "Periksa nilai SERPER_API_KEY."
                )
            if r.status_code == 200:
                data = r.json()
                if kind == "image":
                    urls = [i.get("imageUrl", "") for i in data.get("images", [])]
                else:
                    urls = [i.get("link", "") for i in data.get("organic", [])]
        elif cse_key and cse_cx:
            params = {"key": cse_key, "cx": cse_cx, "num": 10,
                      "q": query if kind == "image" else f"{query} datasheet filetype:pdf"}
            if kind == "image":
                params["searchType"] = "image"
            r, err = request_with_retry(
                session, "GET", "https://www.googleapis.com/customsearch/v1",
                params=params, timeout=REQUEST_TIMEOUT)
            if err:
                return None
            if r.status_code == 200:
                urls = [i.get("link", "") for i in r.json().get("items", [])]
        else:
            return None
    except RuntimeError:
        raise
    except Exception:
        return None

    urls = [u for u in urls if u and u.startswith("http")]
    if kind == "pdf":
        urls = [u for u in urls if ".pdf" in u.lower()]
    if not urls:
        return None
    # prioritaskan domain resmi brand
    urls.sort(key=lambda u: 0 if any(d in u.lower() for d in official) else 1)
    return urls[0]


def acquire_asset(kind: str, rec: dict, brand_dir: Path, stem: str,
                  manual: dict, session: requests.Session) -> tuple[str | None, str | None, str]:
    """
    Dapatkan satu aset. Mengembalikan (url_sumber, path_lokal, keterangan).
    Urutan sumber: file lokal -> manual_sources.csv -> search API.
    """
    field = "image_url" if kind == "image" else "datasheet_url"

    # 1. sudah ada di disk?
    local = find_local_asset(brand_dir, stem, kind)
    if local:
        return manual.get(rec["id"], {}).get(field) or None, str(local), "sudah ada"

    # 2. URL manual dari user
    url = (manual.get(rec["id"], {}) or {}).get(field, "")
    if url:
        path, note = download_validated(url, kind, brand_dir, stem, session)
        if path:
            return url, str(path), f"manual, {note}"
        return url, None, f"manual gagal: {note}"

    # 3. search API (kalau kredensial tersedia)
    url = search_api(rec["search_query"], kind, rec["brand"], session)
    if url:
        path, note = download_validated(url, kind, brand_dir, stem, session)
        if path:
            return url, str(path), f"search, {note}"
        return url, None, f"search gagal: {note}"

    return None, None, "tidak ada sumber"


def rescan_existing_assets(records: list[dict], out_dir: Path) -> int:
    """
    Isi kembali path/URL aset dari keadaan nyata di disk + dataset sebelumnya.

    read_catalog() selalu mengembalikan record dengan path kosong. Tanpa
    pemulihan ini, setiap run akan menimpa kolom aset dengan None walau
    file-nya masih ada -- persis yang terjadi saat --skip-assets dipakai
    untuk sekadar membangun ulang CSV/JSON.

    Disk adalah sumber kebenaran untuk path; URL diambil dari dataset lama
    karena tidak bisa disimpulkan dari nama file.
    """
    prev: dict[int, dict] = {}
    json_path = out_dir / "products_dataset.json"
    if json_path.exists():
        try:
            for old in json.load(json_path.open(encoding="utf-8")):
                prev[int(old["id"])] = old
        except Exception:
            prev = {}

    restored = 0
    for rec in records:
        brand_dir = out_dir / safe_dirname(rec["brand"])
        stem = f"{rec['id']:03d}-{slugify(rec.get('product_name_full') or rec['product_name'])}"
        old = prev.get(rec["id"], {})

        img = find_local_asset(brand_dir, stem, "image")
        if img:
            rec["local_image_path"] = str(img)
            rec["image_url"] = rec.get("image_url") or old.get("image_url")
            restored += 1

        pdf = find_local_asset(brand_dir, stem, "pdf")
        if pdf:
            rec["local_datasheet_path"] = str(pdf)
            rec["datasheet_url"] = rec.get("datasheet_url") or old.get("datasheet_url")
            restored += 1

        # kolom dari skrip lain (lembar informasi) ikut dipulihkan ke record
        if old.get("info_sheet_path") and not rec.get("info_sheet_path"):
            if Path(old["info_sheet_path"]).exists():
                rec["info_sheet_path"] = old["info_sheet_path"]

        # URL yang pernah ditemukan tetap dicatat walau unduhannya gagal,
        # supaya jejak pencariannya tidak hilang antar-run.
        if not rec.get("image_url"):
            rec["image_url"] = old.get("image_url")
        if not rec.get("datasheet_url"):
            rec["datasheet_url"] = old.get("datasheet_url")

    return restored


# --------------------------------------------------------------------------
# BACA EXCEL
# --------------------------------------------------------------------------
def read_catalog(excel_path: str) -> list[dict]:
    df = pd.read_excel(excel_path, header=HEADER_ROW, engine="openpyxl")
    df.columns = [str(c).strip() for c in df.columns]

    missing = [c for c in (COL_NAME, COL_STOCK) if c not in df.columns]
    if missing:
        raise SystemExit(
            f"Kolom {missing} tidak ditemukan. Kolom yang terbaca: {list(df.columns)}"
        )

    df = df.dropna(subset=[COL_NAME]).copy()
    df[COL_NAME] = df[COL_NAME].astype(str).map(normalize_spaces)

    # Buang baris total/subtotal -- di file ini baris 66 berisi 'Total Item Name'
    # dengan Stock 141, yang kalau ikut terbaca akan jadi "produk" palsu.
    before = len(df)
    df = df[~df[COL_NAME].str.match(r"^(total|grand\s*total|subtotal)\b", case=False, na=False)]
    df = df[df[COL_NAME].str.len() > 2]
    dropped = before - len(df)
    if dropped:
        print(f"[i] {dropped} baris total/ringkasan dibuang (bukan produk).")

    records: list[dict] = []
    used_slugs: set[str] = set()
    for i, (_, row) in enumerate(df.iterrows(), start=1):
        name_full = row[COL_NAME]
        # Nama tampil dipendekkan; nama asli tetap disimpan karena dipakai
        # untuk membentuk nama file aset (kalau berubah, file jadi yatim).
        name = NAME_OVERRIDES.get(name_full) or clean_name(name_full)
        try:
            qty = int(float(row[COL_STOCK]))
        except (TypeError, ValueError):
            qty = 0
        brand = detect_brand(name_full)
        reference = extract_reference(name_full)

        # query pencarian: brand + part number kalau ada, kalau tidak nama bersih
        base = re.sub(r"\s*\([^()]*\)\s*", " ", name_full)     # buang keterangan kurung
        base = normalize_spaces(base)
        query = f"{brand} {reference}".strip() if reference else base

        records.append({
            "id": i,
            "product_name": name,
            "product_name_full": name_full,
            "link_rewrite": make_link_rewrite(name, used_slugs),
            "brand": brand,
            "category": detect_category(name_full),
            "reference": reference,
            # SKU internal: PrestaShop mencocokkan baris impor lewat kolom
            # Reference. Kalau dibiarkan kosong, SEMUA baris tanpa part number
            # dianggap produk yang sama dan saling menimpa -- itu yang membuat
            # 18 baris menyusut jadi 1 produk di impor pertama. Jangan petakan
            # kolom `reference` ke Reference; petakan `sku`.
            "sku": reference or f"EFF-{i:03d}",
            "stock_status": stock_status(qty),
            "stock_qty": qty,
            "price": "Call",
            "search_query": query,
            "image_url": None,
            "local_image_path": None,
            "datasheet_url": None,
            "local_datasheet_path": None,
            "asset_note": "",
        })
    return records


# --------------------------------------------------------------------------
# EKSPOR
# --------------------------------------------------------------------------
# Kolom yang diminta untuk import PrestaShop, berikut beberapa kolom bantu
# (id / reference / path lokal) yang memudahkan mapping saat import.
EXPORT_FIELDS = [
    "id",
    "product_name",        # sudah dipendekkan: <= NAME_LIMIT karakter
    "link_rewrite",        # slug URL <= LINK_REWRITE_LIMIT karakter
    "product_name_full",   # nama asli dari Excel (referensi, bukan untuk impor)
    "brand",
    "category",            # NAMA TEKS - jangan petakan kolom angka ke Category
    "reference",          # part number principal; boleh kosong
    "sku",                # PETAKAN INI ke kolom Reference PrestaShop
    "stock_status",
    "stock_qty",
    "price",
    "image_url",           # URL sumber asli (sering hotlink-protected)
    "image_public_url",    # URL siap diunduh PrestaShop saat impor
    "local_image_path",
    "datasheet_url",
    "datasheet_public_url",
    "local_datasheet_path",
]


def export_dataset(records: list[dict], out_dir: Path) -> tuple[Path, Path]:
    json_path = out_dir / "products_dataset.json"
    csv_path = out_dir / "products_dataset.csv"

    # Pertahankan kolom tambahan yang ditulis skrip lain (mis. info_sheet_path
    # dari generate_missing_datasheets.py). Tanpa ini, menjalankan ulang skrip
    # ini akan menghapus kolom tersebut dan membuat file PDF-nya jadi yatim.
    extra: dict[int, dict] = {}
    if json_path.exists():
        try:
            for old_rec in json.load(json_path.open(encoding="utf-8")):
                leftovers = {k: v for k, v in old_rec.items()
                             if k not in EXPORT_FIELDS
                             and k not in INTERNAL_FIELDS and v is not None}
                if leftovers:
                    extra[int(old_rec["id"])] = leftovers
        except Exception:
            extra = {}

    extra_cols: list[str] = []
    for vals in extra.values():
        for k in vals:
            if k not in extra_cols:
                extra_cols.append(k)
    # kolom tambahan yang baru dihitung di run ini (mis. info_sheet_public_url).
    # INTERNAL_FIELDS sengaja tidak ikut: itu catatan kerja, bukan data katalog.
    for rec in records:
        for k, v in rec.items():
            if (k not in EXPORT_FIELDS and k not in extra_cols
                    and k not in INTERNAL_FIELDS and v is not None):
                extra_cols.append(k)
    if extra_cols:
        print(f"[i] Kolom tambahan dipertahankan: {', '.join(extra_cols)}")

    fields = EXPORT_FIELDS + extra_cols
    payload = []
    for rec in records:
        row = {k: rec.get(k) for k in EXPORT_FIELDS}
        kept = extra.get(rec["id"], {})
        for k in extra_cols:
            row[k] = rec.get(k, kept.get(k))
        payload.append(row)

    with json_path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=4, ensure_ascii=False)

    # utf-8-sig supaya Excel di Windows membuka CSV tanpa merusak karakter
    pd.DataFrame(payload, columns=fields).to_csv(
        csv_path, index=False, encoding="utf-8-sig"
    )
    return csv_path, json_path


def export_asset_report(records: list[dict], out_dir: Path) -> Path:
    path = out_dir / "assets_report.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["id", "brand", "product_name", "punya_gambar",
                         "punya_datasheet", "keterangan"])
        for rec in records:
            writer.writerow([
                rec["id"], rec["brand"], rec["product_name"],
                "ya" if rec["local_image_path"] else "tidak",
                "ya" if rec["local_datasheet_path"] else "tidak",
                rec["asset_note"],
            ])
    return path


# --------------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------------
def main() -> int:
    _setup_console()
    ap = argparse.ArgumentParser(description="Siapkan katalog produk Effori untuk PrestaShop.")
    ap.add_argument("--excel", default=EXCEL_FILE, help="path file Excel rekap")
    ap.add_argument("--out", default=str(OUTPUT_DIR), help="folder output")
    ap.add_argument("--skip-assets", action="store_true",
                    help="hanya bangun CSV/JSON, tanpa download aset")
    ap.add_argument("--only", default=None, help="proses satu brand saja (mis. AVer)")
    ap.add_argument("--public-base-url", default=os.environ.get("EFFORI_PUBLIC_BASE_URL", ""),
                    help="awalan URL publik tempat folder dataset_products disajikan, "
                         "mis. https://toko.effori.co.id -- dipakai mengisi "
                         "image_public_url/datasheet_public_url agar PrestaShop "
                         "bisa mengunduh aset saat impor")
    ap.add_argument("--report", action="store_true",
                    help="cetak ringkasan aset yang masih kosong lalu keluar")
    args = ap.parse_args()

    excel_path = Path(args.excel)
    if not excel_path.exists():
        print(f"[X] File Excel tidak ditemukan: {excel_path}")
        return 1

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[*] Membaca Excel : {excel_path.name}")
    records = read_catalog(str(excel_path))
    print(f"[*] {len(records)} produk terbaca.")

    # ringkasan brand
    counts: dict[str, int] = {}
    for rec in records:
        counts[rec["brand"]] = counts.get(rec["brand"], 0) + 1
    print(f"[*] {len(counts)} brand terdeteksi: "
          + ", ".join(f"{b} ({n})" for b, n in sorted(counts.items(), key=lambda x: -x[1])))

    # siapkan folder brand
    for brand in counts:
        (out_dir / safe_dirname(brand)).mkdir(parents=True, exist_ok=True)

    manual = load_manual_sources(out_dir)
    if manual:
        print(f"[*] {len(manual)} baris manual_sources.csv dimuat.")

    # Pulihkan aset yang SUDAH ada sebelum apa pun ditulis ulang.
    # read_catalog() selalu mengembalikan path kosong, jadi tanpa langkah ini
    # setiap run (terutama --skip-assets, atau --only yang melewati brand lain)
    # akan mengosongkan kolom aset walau file-nya masih utuh di disk.
    restored = rescan_existing_assets(records, out_dir)
    if restored:
        print(f"[i] {restored} path aset dipulihkan dari file yang sudah ada di disk.")

    if not args.skip_assets:
        has_api = bool(os.environ.get("SERPER_API_KEY")
                       or (os.environ.get("GOOGLE_CSE_KEY") and os.environ.get("GOOGLE_CSE_CX")))
        if not has_api and not manual:
            print("[!] Tidak ada search API key maupun manual_sources.csv.")
            print("[!] Mesin pencari publik memblokir akses otomatis, jadi tidak ada")
            print("[!] sumber gambar/datasheet. CSV & JSON tetap dibuat lengkap;")
            print("[!] template manual_sources.csv akan ditulis untuk diisi.\n")

        session = requests.Session()

        # Preflight: pastikan API key valid SEBELUM memproses 60 item,
        # supaya tidak gagal di tengah jalan.
        if has_api:
            try:
                search_api("test", "image", "AVer", session)
                print("[*] Search API siap dipakai.")
            except RuntimeError as exc:
                print(f"[X] {exc}")
                return 2

        total = len(records)
        for n, rec in enumerate(records, start=1):
            if args.only and rec["brand"].lower() != args.only.lower():
                continue
            brand_dir = out_dir / safe_dirname(rec["brand"])
            brand_dir.mkdir(parents=True, exist_ok=True)
            stem = f"{rec['id']:03d}-{slugify(rec.get('product_name_full') or rec['product_name'])}"

            print(f"[{n}/{total}] [{rec['brand']}] {rec['product_name'][:62]}")

            notes = []
            try:
                img_url, img_path, img_note = acquire_asset(
                    "image", rec, brand_dir, stem, manual, session)
            except RuntimeError as exc:
                print(f"[X] {exc}")
                return 2
            rec["image_url"], rec["local_image_path"] = img_url, img_path
            notes.append(f"gambar: {img_note}")
            print(f"      {'[v]' if img_path else '[ ]'} gambar    - {img_note}")

            try:
                pdf_url, pdf_path, pdf_note = acquire_asset(
                    "pdf", rec, brand_dir, stem, manual, session)
            except RuntimeError as exc:
                print(f"[X] {exc}")
                return 2
            rec["datasheet_url"], rec["local_datasheet_path"] = pdf_url, pdf_path
            notes.append(f"datasheet: {pdf_note}")
            print(f"      {'[v]' if pdf_path else '[ ]'} datasheet - {pdf_note}")

            rec["asset_note"] = "; ".join(notes)
            if img_url or pdf_url:
                time.sleep(POLITE_DELAY)   # sopan: hanya menjeda saat benar-benar request

    # Susun URL publik dari path lokal. Backslash Windows diubah ke slash,
    # dan diberi awalan --public-base-url kalau ada.
    base = args.public_base_url
    for rec in records:
        rec["image_public_url"] = to_public_url(rec.get("local_image_path"), base)
        rec["datasheet_public_url"] = to_public_url(rec.get("local_datasheet_path"), base)
        if rec.get("info_sheet_path"):
            rec["info_sheet_public_url"] = to_public_url(rec["info_sheet_path"], base)
    if base:
        print(f"[i] URL publik memakai awalan: {base}")
    else:
        print("[!] --public-base-url kosong: kolom *_public_url berisi path RELATIF.")
        print("[!] PrestaShop hanya bisa mengunduh gambar dari URL absolut yang")
        print("[!] benar-benar dapat diakses publik.")

    csv_path, json_path = export_dataset(records, out_dir)
    report_path = export_asset_report(records, out_dir)
    manual_path = write_manual_template(out_dir, records)

    n_img = sum(1 for r in records if r["local_image_path"])
    n_pdf = sum(1 for r in records if r["local_datasheet_path"])

    print("\n" + "=" * 66)
    print(f"[v] Produk diproses   : {len(records)}")
    print(f"[v] Brand             : {len(counts)}")
    print(f"[v] Gambar tersimpan  : {n_img}/{len(records)}")
    print(f"[v] Datasheet tersimpan: {n_pdf}/{len(records)}")
    print(f"[v] CSV               : {csv_path}")
    print(f"[v] JSON              : {json_path}")
    print(f"[v] Laporan aset      : {report_path}")
    print(f"[v] Isi manual di     : {manual_path}")
    print("=" * 66)

    if args.report or n_img < len(records) or n_pdf < len(records):
        print("\nLangkah berikutnya untuk melengkapi aset:")
        print(f"  1. Buka {manual_path}")
        print("  2. Tempel URL gambar & datasheet resmi dari situs principal / distributor.")
        print("  3. Jalankan ulang: python fetch_catalog_assets.py")
        print("     (file yang sudah valid dilewati, jadi aman diulang)")
        print("  Alternatif otomatis penuh: set SERPER_API_KEY atau GOOGLE_CSE_KEY+GOOGLE_CSE_CX.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
