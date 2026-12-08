#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
generate_missing_datasheets.py
==============================
Membuat LEMBAR INFORMASI PRODUK (PDF) untuk item yang belum punya datasheet
resmi dari principal.

PENTING - APA YANG DOKUMEN INI BUKAN
------------------------------------
Dokumen yang dihasilkan **bukan datasheet resmi** dan sengaja dibuat supaya
tidak bisa dikira begitu:

  * Tidak memakai logo atau identitas principal. Yang tampil hanya identitas
    PT Effori Prospero Solusi, penerbit dokumen ini.
  * Nama file berakhiran "-info.pdf", bukan "-datasheet.pdf".
  * Dicatat di kolom terpisah `info_sheet_path`, bukan `datasheet_url`,
    supaya tidak pernah tertukar dengan 48 datasheet asli yang sudah diunduh.
  * Ada pernyataan tegas di halaman pertama bahwa ini bukan dokumen principal.

SEMUA ISINYA BERASAL DARI DATA YANG SUDAH ADA - TIDAK ADA YANG DIKARANG.
Spesifikasi diekstrak dari nama produk pada rekap inventaris Anda sendiri
(mis. "0.5m USB 2.0 Type C to B" -> panjang 0,5 m, USB 2.0, Type C ke Type B).
Field yang datanya tidak ada ditulis "Belum diverifikasi", BUKAN ditebak.
Voltage, daya, dan material tidak akan pernah muncul kecuali memang tertulis
di nama produk.

Pemakaian:
    python generate_missing_datasheets.py
    python generate_missing_datasheets.py --dry-run   # lihat hasil ekstraksi saja
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

OUT_DIR = Path("dataset_products")
COMPANY = "PT Effori Prospero Solusi"
COMPANY_TAG = "System Integrator Audio Visual, Smart Meeting Room & Keamanan Sistem"

NAVY = colors.HexColor("#123F5E")
LIME = colors.HexColor("#A8C62B")
INK = colors.HexColor("#1B2733")
MUTED = colors.HexColor("#6B7785")
RULE = colors.HexColor("#D8DEE5")
WARNBG = colors.HexColor("#FDF3E3")
WARNBD = colors.HexColor("#E0A33A")


# --------------------------------------------------------------------------
# EKSTRAKSI SPESIFIKASI  (hanya dari teks nama produk - tidak ada tebakan)
# --------------------------------------------------------------------------
def extract_specs(name: str, reference: str) -> list[tuple[str, str]]:
    """
    Tarik atribut yang benar-benar tertulis di nama produk.
    Mengembalikan list (label, nilai). Tidak pernah menebak.
    """
    specs: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(label: str, value: str) -> None:
        if label not in seen and value:
            specs.append((label, value)); seen.add(label)

    # panjang kabel / jarak jangkauan
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m|M)\b(?!\w)", name)
    if m: add("Panjang / jangkauan", f"{m.group(1).replace(',', '.')} meter")
    m = re.search(r"\((\d+(?:[.,]\d+)?)\s*[mM]\)", name)
    if m: add("Panjang / jangkauan", f"{m.group(1).replace(',', '.')} meter")

    # ukuran layar / diagonal
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:in\.|inch|Inch|\")", name)
    if m: add("Ukuran / diagonal", f"{m.group(1)} inci")

    # rasio aspek
    m = re.search(r"\b(\d{1,2}\s*:\s*\d{1,2})\b", name)
    if m: add("Rasio aspek", m.group(1).replace(" ", ""))

    # resolusi
    m = re.search(r"\b(8K|4K|UHD|FHD|1080p|720p)\b", name, re.IGNORECASE)
    if m: add("Resolusi didukung", m.group(1).upper())

    # standar USB
    m = re.search(r"USB\s*(\d(?:\.\d)?)\s*(Gen\s*\d(?:x\d)?)?", name, re.IGNORECASE)
    if m:
        v = f"USB {m.group(1)}" + (f" {m.group(2)}" if m.group(2) else "")
        add("Standar USB", v.strip())
    # pola "Type C to B" / "Type A to B" -> pasangan konektor, bukan satu sisi saja
    m = re.search(r"Type[-\s]?([ABC])\s+to\s+([ABC])\b", name, re.IGNORECASE)
    if m:
        add("Konektor USB", f"Type-{m.group(1).upper()} ke Type-{m.group(2).upper()}")
    m = re.search(r"Type[-\s]?([ABC])\s*\(M\)\s*to\s*(?:HDMI|DisplayPort)", name, re.IGNORECASE)
    if m:
        add("Konektor USB", f"Type-{m.group(1).upper()} (male)")
    conn = []
    if re.search(r"Type[-\s]?C|USB[-\s]?C", name, re.IGNORECASE): conn.append("Type-C")
    if re.search(r"Type[-\s]?B\b", name, re.IGNORECASE): conn.append("Type-B")
    if re.search(r"Type[-\s]?A\b", name, re.IGNORECASE): conn.append("Type-A")
    if conn: add("Konektor USB", " / ".join(conn))

    # standar HDMI / DisplayPort
    m = re.search(r"HDMI\s*(\d\.\d)", name, re.IGNORECASE)
    if m: add("Standar HDMI", f"HDMI {m.group(1)}")
    elif re.search(r"HDMI", name, re.IGNORECASE): add("Antarmuka video", "HDMI")
    if re.search(r"DisplayPort\s*(\d\.\d)?", name, re.IGNORECASE):
        mm_ = re.search(r"DisplayPort\s*(\d\.\d)", name, re.IGNORECASE)
        add("DisplayPort", f"DisplayPort {mm_.group(1)}" if mm_ else "DisplayPort")

    # jumlah port / konfigurasi
    m = re.search(r"(\d+)[-\s]?Port", name, re.IGNORECASE)
    if m: add("Jumlah port", f"{m.group(1)} port")
    m = re.search(r"(\d+)\s*in\s*1", name, re.IGNORECASE)
    if m: add("Konfigurasi", f"{m.group(1)}-in-1")
    m = re.search(r"\(([^()]*(?:USB|PD|TF|SD|HD)[^()]*)\)", name)
    if m and len(m.group(1)) < 70: add("Rincian port", m.group(1).strip())

    # jaringan
    if re.search(r"Gigabit", name, re.IGNORECASE): add("Kecepatan LAN", "Gigabit")
    if re.search(r"PoE\+?", name, re.IGNORECASE):
        add("Power over Ethernet", "PoE+" if "PoE+" in name else "PoE")
    if re.search(r"\bCATx|Cat\.?\s*[56]\b", name, re.IGNORECASE): add("Media transmisi", "Kabel CATx")
    if re.search(r"Wireless|Wi-?Fi", name, re.IGNORECASE): add("Konektivitas", "Nirkabel")

    # konektor daya
    pw = []
    for pat, lab in ((r"\bC13\b","C13"), (r"\bC14\b","C14"), (r"Schuko","Schuko"),
                     (r"\bCEE\b","CEE"), (r"\bPD\b","USB Power Delivery")):
        if re.search(pat, name, re.IGNORECASE): pw.append(lab)
    if pw: add("Konektor / daya", ", ".join(pw))

    # material & warna (hanya kalau tertulis)
    m = re.search(r"(Alumunium|Aluminium|Stainless|Steel)", name, re.IGNORECASE)
    if m: add("Material", m.group(1).replace("Alumunium", "Aluminium").title())
    m = re.search(r"\b(Black|White|Grey|Gray|Silver|Anthra(?:\s*Line)?)\b", name, re.IGNORECASE)
    if m: add("Warna", m.group(1).title())

    # mekanisme layar proyeksi
    if re.search(r"Motorized", name, re.IGNORECASE): add("Mekanisme", "Motorized (elektrik)")
    elif re.search(r"\bManual\b", name, re.IGNORECASE): add("Mekanisme", "Manual")

    # mounting
    if re.search(r"VESA", name, re.IGNORECASE): add("Standar mounting", "VESA")
    if re.search(r"Wall Mount", name, re.IGNORECASE): add("Tipe pemasangan", "Wall mount")
    if re.search(r"\bTilt\b", name, re.IGNORECASE): add("Penyetelan", "Tilt")

    # kompatibilitas perangkat
    m = re.search(r"for\s+([A-Z][\w .\-/]{3,48}?)(?:\s*[-(,]|$)", name)
    if m: add("Kompatibilitas", m.group(1).strip())
    m = re.search(r"iPad\s*([\d.]+-inch)", name, re.IGNORECASE)
    if m: add("Kompatibilitas", f"iPad {m.group(1)}")

    # garansi (hanya kalau tertulis)
    m = re.search(r"(\d+)\s*year\s*warranty", name, re.IGNORECASE)
    if m: add("Garansi (tertulis di item)", f"{m.group(1)} tahun")

    if reference: add("Part number principal", reference)
    return specs


# field standar yang diminta tapi TIDAK boleh ditebak kalau datanya tidak ada
EXPECTED_FIELDS = [
    "Tegangan kerja (voltage)",
    "Konsumsi daya",
    "Material",
    "Dimensi & berat",
    "Garansi (tertulis di item)",
]


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------
def _styles() -> dict:
    ss = getSampleStyleSheet()
    return {
        "h1": ParagraphStyle("h1", parent=ss["Normal"], fontName="Helvetica-Bold",
                             fontSize=16, leading=19, textColor=INK, spaceAfter=2),
        "sub": ParagraphStyle("sub", parent=ss["Normal"], fontName="Helvetica",
                              fontSize=9, leading=12, textColor=MUTED),
        "sec": ParagraphStyle("sec", parent=ss["Normal"], fontName="Helvetica-Bold",
                              fontSize=9, leading=12, textColor=NAVY, spaceBefore=4,
                              spaceAfter=4),
        "cell": ParagraphStyle("cell", parent=ss["Normal"], fontName="Helvetica",
                               fontSize=9, leading=12, textColor=INK),
        "cellb": ParagraphStyle("cellb", parent=ss["Normal"], fontName="Helvetica-Bold",
                                fontSize=9, leading=12, textColor=INK),
        "warn": ParagraphStyle("warn", parent=ss["Normal"], fontName="Helvetica",
                               fontSize=8.5, leading=11.5, textColor=HexInk(),
                               alignment=TA_LEFT),
        "muted8": ParagraphStyle("muted8", parent=ss["Normal"], fontName="Helvetica",
                                 fontSize=8, leading=10.5, textColor=MUTED),
    }


def HexInk():
    return colors.HexColor("#6B4A12")


def _header_footer(canvas, doc):
    canvas.saveState()
    w, h = A4

    # ---- header: identitas Effori, TANPA logo/identitas principal ----
    canvas.setFillColor(NAVY)
    canvas.rect(0, h - 26 * mm, w, 26 * mm, stroke=0, fill=1)
    canvas.setFillColor(LIME)
    canvas.rect(0, h - 27.5 * mm, w, 1.5 * mm, stroke=0, fill=1)

    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 13)
    canvas.drawString(18 * mm, h - 13 * mm, COMPANY.upper())
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#BFD3E2"))
    canvas.drawString(18 * mm, h - 18.5 * mm, COMPANY_TAG)

    canvas.setFillColor(LIME)
    canvas.setFont("Helvetica-Bold", 8.5)
    canvas.drawRightString(w - 18 * mm, h - 13 * mm, "LEMBAR INFORMASI PRODUK")
    canvas.setFillColor(colors.HexColor("#BFD3E2"))
    canvas.setFont("Helvetica", 7.5)
    canvas.drawRightString(w - 18 * mm, h - 18.5 * mm, "Bukan datasheet principal")

    # ---- footer ----
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.6)
    canvas.line(18 * mm, 16 * mm, w - 18 * mm, 16 * mm)
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 11.5 * mm,
                      f"Disusun oleh {COMPANY} dari catatan inventaris internal - "
                      f"bukan dokumen resmi pemilik merek.")
    canvas.drawString(18 * mm, 8 * mm,
                      f"Dicetak {date.today().isoformat()}. Spesifikasi mengikat mengacu "
                      f"pada datasheet resmi principal.")
    canvas.drawRightString(w - 18 * mm, 8 * mm, f"Halaman {doc.page}")
    canvas.restoreState()


def build_pdf(rec: dict, specs: list[tuple[str, str]], out_path: Path) -> None:
    st = _styles()
    doc = BaseDocTemplate(str(out_path), pagesize=A4,
                          leftMargin=18 * mm, rightMargin=18 * mm,
                          topMargin=34 * mm, bottomMargin=20 * mm,
                          title=f"Lembar Informasi Produk - {rec['product_name']}",
                          author=COMPANY,
                          subject="Lembar informasi produk (bukan datasheet principal)")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame], onPage=_header_footer)])

    story = []
    story.append(Paragraph(rec["product_name"], st["h1"]))
    story.append(Paragraph(
        f"{rec['brand']} &nbsp;·&nbsp; SKU internal EFR-{rec['id']:03d}"
        + (f" &nbsp;·&nbsp; Part number {rec['reference']}" if rec.get("reference") else ""),
        st["sub"]))
    story.append(Spacer(1, 7 * mm))

    # ---- disclaimer, paling atas supaya tidak bisa terlewat ----
    pemilik = ("pemilik merek" if rec["brand"] in ("Lain-lain", "")
               else rec["brand"])
    warn = Table([[Paragraph(
        "<b>Dokumen ini bukan datasheet resmi.</b> Lembar ini disusun oleh "
        f"{COMPANY} berdasarkan catatan inventaris internal, dan tidak diterbitkan, "
        f"ditinjau, atau disahkan oleh {pemilik}. Spesifikasi di bawah diambil "
        "apa adanya dari deskripsi item; kolom yang datanya tidak tersedia ditandai "
        "<i>Belum diverifikasi</i> dan sengaja tidak diisi dengan perkiraan. "
        "Untuk spesifikasi teknis yang mengikat, gunakan datasheet resmi principal.",
        st["warn"])]], colWidths=[doc.width])
    warn.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WARNBG),
        ("BOX", (0, 0), (-1, -1), 0.8, WARNBD),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(warn)
    story.append(Spacer(1, 7 * mm))

    def table(title, rows):
        if not rows:
            return
        story.append(Paragraph(title.upper(), st["sec"]))
        data = [[Paragraph(k, st["cellb"]), Paragraph(v, st["cell"])] for k, v in rows]
        t = Table(data, colWidths=[doc.width * 0.38, doc.width * 0.62])
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEBELOW", (0, 0), (-1, -2), 0.4, RULE),
            ("LINEABOVE", (0, 0), (-1, 0), 0.8, NAVY),
            ("LINEBELOW", (0, -1), (-1, -1), 0.8, NAVY),
            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F5F7F9")),
        ]))
        story.append(t)
        story.append(Spacer(1, 6 * mm))

    table("Identitas produk", [
        ("Nama produk", rec["product_name"]),
        ("Brand", "Tidak tercantum" if rec["brand"] == "Lain-lain" else rec["brand"]),
        ("Part number principal", rec.get("reference") or "Belum diverifikasi"),
        ("SKU internal Effori", f"EFR-{rec['id']:03d}"),
    ])

    extracted = [(k, v) for k, v in specs if k != "Part number principal"]
    table("Spesifikasi dari deskripsi item", extracted or
          [("Spesifikasi", "Tidak ada atribut teknis yang tercantum pada deskripsi item.")])

    got = {k for k, _ in specs}
    pending = [(f, "Belum diverifikasi - rujuk datasheet principal")
               for f in EXPECTED_FIELDS if f not in got]
    table("Belum diverifikasi", pending)

    table("Ketersediaan & komersial", [
        ("Status stok", rec["stock_status"]),
        ("Kuantitas tercatat", f"{rec['stock_qty']} unit"),
        ("Harga", "Call - hubungi tim sales Effori"),
    ])

    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(
        "Sumber data: rekap inventaris internal Effori per 30 November 2026. "
        "Dokumen dihasilkan otomatis oleh <font face='Helvetica-Bold'>"
        "generate_missing_datasheets.py</font>; tidak ada nilai spesifikasi "
        "yang diperkirakan atau ditambahkan di luar sumber tersebut.", st["muted8"]))

    doc.build(story)


# --------------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------------
def safe_dirname(text: str) -> str:
    return re.sub(r'[\/*?:"<>|]', "_", text).strip() or "Lain-lain"


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    ap = argparse.ArgumentParser(
        description="Buat lembar informasi produk untuk item tanpa datasheet principal.")
    ap.add_argument("--out", default=str(OUT_DIR))
    ap.add_argument("--dry-run", action="store_true",
                    help="tampilkan hasil ekstraksi tanpa menulis PDF")
    args = ap.parse_args()

    out_dir = Path(args.out)
    json_path = out_dir / "products_dataset.json"
    if not json_path.exists():
        print(f"[X] {json_path} tidak ada. Jalankan fetch_catalog_assets.py dulu.")
        return 1

    records = json.load(open(json_path, encoding="utf-8"))

    # item yang belum punya datasheet principal
    targets = [r for r in records
               if not r.get("local_datasheet_path") and not r.get("datasheet_url")]
    also_no_file = [r for r in records
                    if not r.get("local_datasheet_path") and r.get("datasheet_url")]
    targets = targets + also_no_file

    print(f"[*] {len(records)} produk; {len(targets)} tanpa datasheet principal.\n")

    # Bersihkan lembar informasi yang sudah tersusul datasheet asli. Kalau tidak,
    # satu produk membawa dokumen principal DAN lembar Effori sekaligus -
    # membingungkan, dan lembar Effori selalu kalah lengkap.
    removed = 0
    by_id = {r["id"]: r for r in records}
    for rec in records:
        if not rec.get("local_datasheet_path"):
            continue
        stale = rec.get("info_sheet_path")
        if stale and Path(stale).exists():
            Path(stale).unlink()
            print(f"  [-] {rec['id']:>2} lembar informasi dihapus (sudah ada "
                  f"datasheet principal): {rec['product_name'][:40]}")
            removed += 1
        rec["info_sheet_path"] = None

    # sapu file -info.pdf yatim: item sudah punya datasheet asli tapi PDF-nya
    # masih tertinggal di folder brand (mis. kolom terhapus oleh run sebelumnya)
    for f in sorted(out_dir.rglob("*-info.pdf")):
        m = re.match(r"(\d+)", f.name)
        if not m:
            continue
        owner = by_id.get(int(m.group(1)))
        if owner is not None and owner.get("local_datasheet_path"):
            f.unlink()
            print(f"  [-] {owner['id']:>2} lembar informasi yatim dihapus: {f.name[:50]}")
            removed += 1
    if removed:
        print(f"[i] {removed} lembar informasi dibersihkan.\n")

    made = 0
    for rec in targets:
        specs = extract_specs(rec["product_name"], rec.get("reference") or "")
        brand_dir = out_dir / safe_dirname(rec["brand"])
        brand_dir.mkdir(parents=True, exist_ok=True)
        # Pakai nama ASLI dari Excel, bukan nama tampil yang sudah dipendekkan:
        # nama file aset harus stabil, kalau berubah file lama jadi yatim.
        slug_src = rec.get("product_name_full") or rec["product_name"]
        slug = re.sub(r"[^a-z0-9]+", "-",
                      slug_src.lower()).strip("-")[:70].strip("-")
        out_path = brand_dir / f"{rec['id']:03d}-{slug}-info.pdf"

        n_spec = len([s for s in specs if s[0] != "Part number principal"])
        print(f"  [{rec['id']:>2}] {rec['brand']:<11} {rec['product_name'][:46]:<46} "
              f"{n_spec} atribut")
        for k, v in specs:
            print(f"        - {k}: {v}")

        if not args.dry_run:
            build_pdf(rec, specs, out_path)
            rec["info_sheet_path"] = str(out_path)
            made += 1

    if args.dry_run:
        print("\n[dry-run] tidak ada file ditulis.")
        return 0

    # kolom baru info_sheet_path; datasheet_url / local_datasheet_path TIDAK disentuh,
    # supaya datasheet asli dan lembar informasi tidak pernah tercampur.
    for rec in records:
        rec.setdefault("info_sheet_path", None)

    fields = ["id", "product_name", "link_rewrite", "product_name_full", "brand",
              "category", "reference", "stock_status", "stock_qty", "price",
              "image_url", "image_public_url", "local_image_path",
              "datasheet_url", "datasheet_public_url", "local_datasheet_path",
              "info_sheet_path"]
    # Kolom lain yang sudah ada di dataset ikut dipertahankan -- pernah kejadian
    # daftar kolom tetap di sini menghapus kolom hasil skrip fetch.
    for rec in records:
        for k in rec:
            if k not in fields:
                fields.append(k)
    payload = [{k: r.get(k) for k in fields} for r in records]

    with json_path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=4, ensure_ascii=False)
    pd.DataFrame(payload, columns=fields).to_csv(
        out_dir / "products_dataset.csv", index=False, encoding="utf-8-sig")

    n_real = sum(1 for r in records if r.get("local_datasheet_path"))
    n_info = sum(1 for r in records if r.get("info_sheet_path"))
    print("\n" + "=" * 64)
    print(f"[v] Lembar informasi dibuat : {made}")
    print(f"[v] Datasheet principal asli: {n_real}/{len(records)}")
    print(f"[v] Lembar informasi Effori : {n_info}/{len(records)}")
    print(f"[v] Total item punya dokumen: {n_real + n_info}/{len(records)}")
    print(f"[v] CSV & JSON diperbarui (kolom baru: info_sheet_path)")
    print("=" * 64)
    print("\nCatatan: kolom datasheet_url sengaja TIDAK diisi lembar informasi ini,")
    print("supaya dokumen principal dan dokumen terbitan Effori tetap bisa dibedakan")
    print("saat import ke PrestaShop.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
