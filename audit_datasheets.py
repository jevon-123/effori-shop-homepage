#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
audit_datasheets.py
===================
Audit mutu aset katalog dan tulis daftar tinjauan ke
dataset_products/datasheet_review.csv.

Dibuat sebagai skrip, bukan daftar sekali pakai, supaya tetap akurat saat
Anda membereskan temuannya bertahap -- jalankan lagi, temuan yang sudah
beres hilang sendiri dari daftar.

Kolom "status" dan "catatan" yang Anda isi DIPERTAHANKAN antar-run.

Yang diperiksa:
  1. Duplikat byte-identik dipakai untuk produk berbeda (lintas brand = berat)
  2. Indikasi PDF farm / SEO spam (tautan ke CDN situs gratis)
  3. PDF tanpa teks sama sekali (hasil scan - isinya tak terverifikasi)
  4. Teks PDF tidak menyebut nama brand produknya
  5. Produk memakai Lembar Informasi Effori, bukan datasheet principal
  6. Produk tanpa gambar

Pemakaian:
    python audit_datasheets.py
    python audit_datasheets.py --quiet      # tanpa rincian di layar
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

OUT_DIR = Path("dataset_products")
REVIEW_CSV = "datasheet_review.csv"
FIELDS = ["id", "brand", "product_name", "keparahan", "masalah",
          "bukti", "saran_tindakan", "status", "catatan"]

# CDN pembuat situs gratis - lazim dipakai PDF farm untuk menumpang hosting
FARM_HOSTS = re.compile(
    rb"(multiscreensite|cdn-website|uploads-ssl\.webflow|weebly|wixsite|"
    rb"000webhost|blogspot|tripod\.com|angelfire)", re.IGNORECASE)

SEVERITY_ORDER = {"TINGGI": 0, "SEDANG": 1, "RENDAH": 2}


def pdf_text(path: Path, max_pages: int = 3) -> str | None:
    """Ambil teks PDF. None kalau gagal dibaca."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return None
    try:
        doc = pdfium.PdfDocument(str(path))
        return "".join(doc[i].get_textpage().get_text_range()
                       for i in range(min(len(doc), max_pages)))
    except Exception:
        return None


def load_previous(path: Path) -> dict[tuple[str, str], dict]:
    """Simpan status/catatan lama, dikunci (id, masalah)."""
    if not path.exists():
        return {}
    keep = {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            key = (str(row.get("id", "")).strip(), (row.get("masalah") or "").strip())
            keep[key] = {"status": (row.get("status") or "").strip(),
                         "catatan": (row.get("catatan") or "").strip()}
    return keep


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="Audit mutu aset katalog Effori.")
    ap.add_argument("--out", default=str(OUT_DIR))
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out)
    data = out_dir / "products_dataset.json"
    if not data.exists():
        print(f"[X] {data} tidak ada. Jalankan fetch_catalog_assets.py dulu.")
        return 1

    records = json.load(data.open(encoding="utf-8"))
    by_id = {r["id"]: r for r in records}
    findings: list[dict] = []

    def add(rec, keparahan, masalah, bukti, saran):
        findings.append({
            "id": rec["id"], "brand": rec["brand"],
            "product_name": rec["product_name"],
            "keparahan": keparahan, "masalah": masalah,
            "bukti": bukti, "saran_tindakan": saran,
        })

    # ---- 1. duplikat byte-identik -------------------------------------
    digests: dict[str, list[int]] = collections.defaultdict(list)
    for rec in records:
        p = rec.get("local_datasheet_path")
        if p and Path(p).exists():
            digests[hashlib.sha256(Path(p).read_bytes()).hexdigest()].append(rec["id"])

    for ids in digests.values():
        if len(ids) < 2:
            continue
        brands = {by_id[i]["brand"] for i in ids}
        lintas = len(brands) > 1
        pasangan = ", ".join(f"#{i} {by_id[i]['brand']}" for i in ids)
        for i in ids:
            add(by_id[i],
                "TINGGI" if lintas else "SEDANG",
                "Datasheet duplikat lintas brand" if lintas
                else "Datasheet duplikat dalam brand sama",
                f"File identik dipakai {len(ids)} produk: {pasangan}",
                "Pastikan datasheet yang benar per produk; salah satu hampir pasti keliru."
                if lintas else
                "Cek apakah memang satu dokumen keluarga; kalau bukan, ganti per varian.")

    # ---- 2-4. pemeriksaan isi PDF -------------------------------------
    for rec in records:
        p = rec.get("local_datasheet_path")
        if not p or not Path(p).exists():
            continue
        f = Path(p)
        blob = f.read_bytes()

        hosts = sorted({m.decode("latin1").lower()
                        for m in FARM_HOSTS.findall(blob)})
        if hosts:
            add(rec, "TINGGI", "Indikasi PDF farm / SEO spam",
                f"Tautan ke CDN situs gratis: {', '.join(hosts)}",
                "Jangan pakai. Hapus file, ambil datasheet dari situs principal.")

        teks = pdf_text(f)
        if teks is None:
            add(rec, "SEDANG", "PDF gagal dibaca",
                "Pustaka PDF tidak bisa membuka berkas ini.",
                "Buka manual; kalau rusak, unduh ulang dari principal.")
            continue

        bersih = " ".join(teks.split())
        if len(bersih) == 0:
            add(rec, "SEDANG", "PDF tanpa teks (hasil scan)",
                f"{f.stat().st_size // 1024} KB, 0 karakter terekstrak.",
                "Isi tidak bisa diverifikasi otomatis - periksa visual sekali.")
        else:
            kata = rec["brand"].split()[0].lower()
            if rec["brand"] != "Lain-lain" and kata not in bersih.lower():
                add(rec, "SEDANG", "Teks PDF tidak menyebut brand",
                    f"Kata '{rec['brand']}' tidak muncul di {len(bersih)} karakter pertama.",
                    "Kemungkinan datasheet produk lain - cocokkan ulang.")

    # ---- 5-6. kelengkapan aset ----------------------------------------
    for rec in records:
        if rec.get("info_sheet_path") and not rec.get("local_datasheet_path"):
            add(rec, "RENDAH", "Pakai Lembar Informasi Effori",
                "Belum ada datasheet resmi principal untuk produk ini.",
                "Ganti dengan datasheet principal bila nanti tersedia.")
        if not rec.get("local_image_path"):
            add(rec, "RENDAH", "Tidak ada foto produk",
                "Kolom local_image_path kosong.",
                "Isi image_url di manual_sources.csv lalu jalankan fetch ulang.")

    # ---- tulis ---------------------------------------------------------
    path = out_dir / REVIEW_CSV
    previous = load_previous(path)
    findings.sort(key=lambda f: (SEVERITY_ORDER.get(f["keparahan"], 9), f["id"]))

    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for f in findings:
            prev = previous.get((str(f["id"]), f["masalah"]), {})
            f["status"] = prev.get("status", "")
            f["catatan"] = prev.get("catatan", "")
            w.writerow(f)

    tally = collections.Counter(f["keparahan"] for f in findings)
    produk = len({f["id"] for f in findings})
    print(f"[v] {len(findings)} temuan pada {produk} produk (dari {len(records)}).")
    for sev in ("TINGGI", "SEDANG", "RENDAH"):
        if tally[sev]:
            print(f"      {sev:<7}: {tally[sev]}")
    print(f"[v] Ditulis ke {path}")

    if not args.quiet:
        print()
        for f in findings:
            if f["keparahan"] == "RENDAH":
                continue
            print(f"  [{f['keparahan']}] id {f['id']:>2} {f['brand']:<11} {f['masalah']}")
            print(f"            {f['bukti'][:92]}")
    sudah = sum(1 for v in previous.values() if v.get("status"))
    if sudah:
        print(f"\n[i] {sudah} baris status/catatan lama dipertahankan.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
