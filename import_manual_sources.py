#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
import_manual_sources.py
========================
Impor manual_sources.xlsx (yang diisi di Excel) menjadi manual_sources.csv
yang dibaca fetch_catalog_assets.py.

Sekaligus membersihkan URL yang umum salah tempel:
  * https://www.google.com/url?...&url=<asli>   -> diambil <asli>-nya
  * https://...gstatic.com/images?q=tbn:...     -> ditolak (thumbnail hasil
    pencarian, biasanya <10 KB; tidak layak jadi foto katalog)
  * URL yang jelas halaman HTML (bukan file)    -> tetap ditulis, tapi diberi
    peringatan karena hampir pasti ditolak validator

Pemakaian:
    python import_manual_sources.py
    python import_manual_sources.py --dry-run
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import urllib.parse
from pathlib import Path

import openpyxl

OUT_DIR = Path("dataset_products")
FIELDS = ["id", "product_name", "brand", "image_url", "datasheet_url"]
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif")


def unwrap(url: str) -> tuple[str, str | None]:
    """Buka bungkus redirect. Mengembalikan (url_bersih, catatan)."""
    url = (url or "").strip()
    if not url:
        return "", None

    # redirect Google: ambil parameter url=
    if re.match(r"https?://(www\.)?google\.[a-z.]+/url", url):
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        target = (qs.get("url") or qs.get("q") or [""])[0]
        if target:
            return target, "redirect Google dibuka"
        return "", "redirect Google tanpa target"

    # thumbnail hasil pencarian - terlalu kecil untuk katalog
    if "gstatic.com/images" in url or "encrypted-tbn" in url:
        return "", "ditolak: thumbnail hasil pencarian, bukan foto produk"

    return url, None


def looks_like_page(url: str, kind: str) -> bool:
    """True kalau URL tampak sebagai halaman HTML, bukan berkas aset."""
    if not url:
        return False
    path = urllib.parse.urlparse(url).path.lower()
    if kind == "pdf":
        return not path.endswith(".pdf") and "pdf" not in url.lower()
    return not path.endswith(IMG_EXT) and not re.search(
        r"(image|img|media|cdn|photo|resize|/file/)", url, re.IGNORECASE)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="Impor manual_sources.xlsx -> .csv")
    ap.add_argument("--xlsx", default=str(OUT_DIR / "manual_sources.xlsx"))
    ap.add_argument("--out", default=str(OUT_DIR / "manual_sources.csv"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    xlsx = Path(args.xlsx)
    if not xlsx.exists():
        print(f"[X] Tidak ada: {xlsx}")
        return 1

    ws = openpyxl.load_workbook(xlsx, data_only=True).active
    header = [str(ws.cell(1, c).value or "").strip() for c in range(1, ws.max_column + 1)]
    idx = {name: header.index(name) + 1 for name in FIELDS if name in header}
    missing = [f for f in FIELDS if f not in idx]
    if missing:
        print(f"[X] Kolom tidak ditemukan di xlsx: {missing}")
        print(f"    Header terbaca: {header}")
        return 1

    rows, notes = [], []
    for r in range(2, ws.max_row + 1):
        raw_id = ws.cell(r, idx["id"]).value
        if raw_id is None or str(raw_id).strip() == "":
            continue
        try:
            pid = int(float(str(raw_id).strip()))
        except ValueError:
            continue

        row = {"id": pid}
        for f in ("product_name", "brand"):
            row[f] = str(ws.cell(r, idx[f]).value or "").strip()

        for f, kind in (("image_url", "image"), ("datasheet_url", "pdf")):
            url, note = unwrap(str(ws.cell(r, idx[f]).value or ""))
            if note:
                notes.append((pid, f, note))
            if url and looks_like_page(url, kind):
                notes.append((pid, f, "peringatan: tampak halaman HTML, bukan berkas"))
            row[f] = url
        rows.append(row)

    print(f"[*] {len(rows)} baris terbaca dari {xlsx.name}")
    n_img = sum(1 for r in rows if r["image_url"])
    n_pdf = sum(1 for r in rows if r["datasheet_url"])
    print(f"[*] URL terisi: {n_img} gambar, {n_pdf} datasheet")
    if notes:
        print("\n[!] Catatan pembersihan URL:")
        for pid, field, note in notes:
            print(f"    #{pid:<3} {field:<14} {note}")

    if args.dry_run:
        print("\n[dry-run] manual_sources.csv tidak ditulis.")
        return 0

    out = Path(args.out)
    if out.exists():
        backup = out.with_suffix(".csv.bak")
        backup.write_bytes(out.read_bytes())
        print(f"\n[i] Versi lama dicadangkan ke {backup.name}")

    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"[v] {out} ditulis ({len(rows)} baris).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
