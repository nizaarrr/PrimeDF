"""Konversi PDF ke gambar, Word, dan Excel. Semuanya berjalan di komputer ini tanpa internet."""
from __future__ import annotations

import datetime as dt
import logging
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from typing import Callable, Optional

import pymupdf

import core

Progress = Callable[[int, int, str], None]


@dataclass
class Hasil:
    files: list[str] = field(default_factory=list)
    tables: int = 0
    text_pages: list[int] = field(default_factory=list)   # halaman tanpa tabel, diambil per baris teks
    scan_pages: list[int] = field(default_factory=list)   # halaman tanpa teks sama sekali


def _flat_copy(doc: pymupdf.Document) -> pymupdf.Document:
    """Salinan tanpa password, dengan anotasi (stabilo, kotak teks, tanda tangan) dilebur ke halaman
    supaya ikut terbawa ke hasil konversi."""
    data = doc.tobytes(garbage=0, encryption=pymupdf.PDF_ENCRYPT_NONE)
    copy = pymupdf.open("pdf", data)
    try:
        copy.bake(annots=True, widgets=True)
    except Exception:  # noqa: BLE001
        pass
    return copy


def _unique(path: str) -> str:
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path = f"{base} ({n}){ext}"
        n += 1
    return path


# Gambar

def to_images(doc: pymupdf.Document, pages: list[int], folder: str, stem: str, fmt: str = "png",
              dpi: int = 150, progress: Optional[Progress] = None, cancel=None) -> Hasil:
    src = _flat_copy(doc)
    out = Hasil()
    ext = "jpg" if fmt.lower() in ("jpg", "jpeg") else "png"
    width = max(3, len(str(src.page_count)))
    try:
        for i, pno in enumerate(pages):
            if cancel is not None and cancel.is_set():
                raise core.Dibatalkan()
            if progress:
                progress(i, len(pages), f"Halaman {pno + 1}")
            pix = src[pno].get_pixmap(dpi=dpi, alpha=False)
            pix.set_dpi(dpi, dpi)
            path = _unique(os.path.join(folder, f"{stem}_hal{pno + 1:0{width}d}.{ext}"))
            if ext == "jpg":
                pix.save(path, jpg_quality=90)
            else:
                pix.save(path)
            out.files.append(path)
    finally:
        src.close()
    if progress:
        progress(len(pages), len(pages), "Selesai")
    return out


# Word

class _WordProgress(logging.Handler):
    """pdf2docx melaporkan kemajuannya lewat logging; pesan itu diteruskan ke bilah progres."""

    def __init__(self, progress: Progress, n: int):
        super().__init__(logging.INFO)
        self.progress, self.n, self.phase = progress, n, 0

    def emit(self, record):
        msg = record.getMessage()
        if msg.startswith("[3/4]"):
            self.phase = 1
        elif msg.startswith("[4/4]"):
            self.phase = 2
        m = re.match(r"\((\d+)/(\d+)\) Page", msg)
        if m and self.phase:
            done = int(m.group(1)) - 1
            # Analisis halaman memakan sebagian besar waktu, penyusunan .docx sisanya.
            step = done * 4 if self.phase == 1 else self.n * 4 + done
            self.progress(step, self.n * 5, f"Halaman {m.group(1)} dari {m.group(2)}")


def to_word(doc: pymupdf.Document, pages: list[int], out_path: str, progress: Optional[Progress] = None) -> Hasil:
    from pdf2docx import Converter

    src = _flat_copy(doc)
    out = Hasil(scan_pages=[p for p in pages if not src[p].get_text("text").strip()])
    data = src.tobytes()
    src.close()
    handler = _WordProgress(progress, len(pages)) if progress else None
    root = logging.getLogger()
    if handler:
        root.addHandler(handler)
    try:
        cv = Converter(stream=data)
        try:
            # Pita setinggi kop surat (judul dengan logo di sampingnya) tidak dijadikan dua kolom;
            # pdf2docx bawaan memecahnya sehingga isi halaman pertama terdorong ke halaman baru.
            cv.convert(out_path, pages=pages, multi_processing=False, min_section_height=120)
        finally:
            cv.close()
    finally:
        if handler:
            root.removeHandler(handler)
    _fix_hyperlinks(out_path)
    out.files.append(out_path)
    if progress:
        progress(1, 1, "Selesai")
    return out


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _fix_hyperlinks(docx_path: str) -> int:
    """pdf2docx menaruh w:hyperlink di dalam w:r, padahal standar Word mewajibkan keduanya
    sejajar. Akibatnya teks tautan (misalnya alamat surel) hilang atau berkas ditolak Word.
    Tautan dipindah keluar, dan gaya run luarnya (warna, garis bawah, huruf) dibawa masuk."""
    from copy import deepcopy

    from lxml import etree

    w = "{%s}" % W_NS
    with zipfile.ZipFile(docx_path) as z:
        xml = z.read("word/document.xml")
    root = etree.fromstring(xml)
    fixed = 0
    for link in root.iter(w + "hyperlink"):
        outer = link.getparent()
        if outer is None or outer.tag != w + "r":
            continue
        style = outer.find(w + "rPr")
        for inner in link.findall(w + "r"):
            old = inner.find(w + "rPr")
            if old is not None:
                inner.remove(old)
            if style is not None:
                inner.insert(0, deepcopy(style))
        outer.addprevious(link)
        outer.getparent().remove(outer)
        fixed += 1
    if not fixed:
        return 0
    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".docx", dir=os.path.dirname(docx_path) or None)
    tmp.close()
    with zipfile.ZipFile(docx_path) as zin, zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, data if item.filename == "word/document.xml" else zin.read(item.filename))
    shutil.move(tmp.name, docx_path)
    return fixed


# Excel

_NUM_ID = re.compile(r"^\d{1,3}(\.\d{3})+(,\d+)?$|^\d+(,\d+)?$")      # 1.234.567,89 atau 12,5
_NUM_EN = re.compile(r"^\d{1,3}(,\d{3})+(\.\d+)?$|^\d+\.\d+$")         # 1,234,567.89 atau 12.75
_DATE = re.compile(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$")


def cell_value(text: str):
    """Ubah teks sel menjadi angka, persen, atau tanggal bila jelas maknanya.
    Nomor identitas tetap teks: NIK 16 digit melampaui 15 digit presisi Excel, dan nomor
    berawalan nol (telepon, kode) atau bertanda hubung (NPWP) akan rusak bila dijadikan angka."""
    t = (text or "").strip()
    if not t:
        return None, None
    m = _DATE.match(t)
    if m:
        d, mo, y = (int(g) for g in m.groups())
        try:
            return dt.date(y, mo, d), "DD/MM/YYYY"
        except ValueError:
            return t, None
    s = t.replace(" ", " ")
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1].strip()
    if s.startswith("-"):
        neg, s = True, s[1:].strip()
    currency = False
    if re.match(r"^rp\.?\s*", s, re.I):
        currency, s = True, re.sub(r"^rp\.?\s*", "", s, flags=re.I)
    percent = s.endswith("%")
    if percent:
        s = s[:-1].strip()
    s = re.sub(r",-$", "", s)  # Rp 1.500.000,-
    digits = re.sub(r"\D", "", s)
    if not digits or len(digits) > 15:
        return t, None
    if len(s) > 1 and s[0] == "0" and s[1].isdigit():
        return t, None
    if _NUM_ID.match(s):
        num = float(s.replace(".", "").replace(",", "."))
    elif _NUM_EN.match(s):
        # "12.75" atau "1,234.50". Satu titik dengan tepat tiga angka di belakangnya sudah
        # tertangkap sebagai ribuan Indonesia di atas.
        num = float(s.replace(",", ""))
    else:
        return t, None
    if neg:
        num = -num
    if percent:
        return num / 100, "0%" if num.is_integer() else "0.00%"
    whole = num.is_integer()
    if currency:
        return (int(num) if whole else num), ('"Rp" #,##0' if whole else '"Rp" #,##0.00')
    grouped = bool(re.search(r"\d[.,]\d{3}(\D|$)", s)) and len(digits) > 3
    if whole:
        # Angka tanpa pemisah ribuan (tahun, nomor urut) dibiarkan apa adanya.
        return int(num), ("#,##0" if grouped else None)
    return num, ("#,##0.00" if grouped else None)


def _text_rows(page: pymupdf.Page) -> list[list[str]]:
    """Untuk halaman tanpa tabel bergaris: setiap baris teks menjadi satu baris Excel, dipecah
    menjadi sel di celah yang lebar (misalnya kolom yang dirapikan dengan tab)."""
    words = sorted(page.get_text("words"), key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    lines: list[list] = []
    for w in words:
        mid, h = (w[1] + w[3]) / 2, w[3] - w[1]
        if lines and abs(mid - lines[-1][0]) < h * 0.5:
            lines[-1][1].append(w)
        else:
            lines.append([mid, [w]])
    rows = []
    for _, ws in lines:
        ws.sort(key=lambda w: w[0])
        height = max(w[3] - w[1] for w in ws)
        cells, cur, last_x1 = [], [], None
        for w in ws:
            if last_x1 is not None and w[0] - last_x1 > height * 1.2:
                cells.append(" ".join(cur))
                cur = []
            cur.append(w[4])
            last_x1 = w[2]
        cells.append(" ".join(cur))
        rows.append(cells)
    return rows


def _clean(cell) -> str:
    if cell is None:
        return ""
    return re.sub(r"[ \t]+", " ", str(cell)).strip()


def to_excel(doc: pymupdf.Document, pages: list[int], out_path: str, combine: bool = True,
             progress: Optional[Progress] = None, cancel=None) -> Hasil:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, Side
    from openpyxl.utils import get_column_letter

    src = _flat_copy(doc)
    out = Hasil()
    wb = Workbook()
    wb.remove(wb.active)
    bold, thin = Font(bold=True), Side(style="thin", color="7E8A7E")
    sheets: dict = {}

    def sheet_for(pno: int):
        name = "Hasil" if combine else f"Hal {pno + 1}"
        if name not in sheets:
            ws = wb.create_sheet(name)
            sheets[name] = {"ws": ws, "row": 1, "widths": {}, "last_header": None, "last_page": None}
        return sheets[name]

    def write_rows(sh, rows: list[list[str]], header: bool):
        ws = sh["ws"]
        for r_i, row in enumerate(rows):
            for c_i, raw in enumerate(row):
                text = _clean(raw)
                value, fmt = cell_value(text)
                if value is None:
                    continue
                c = ws.cell(row=sh["row"], column=c_i + 1, value=value)
                if fmt:
                    c.number_format = fmt
                if "\n" in text:
                    c.alignment = Alignment(wrap_text=True, vertical="top")
                if header and r_i == 0:
                    c.font = bold
                    c.border = Border(bottom=thin)
                longest = max((len(x) for x in text.split("\n")), default=0)
                sh["widths"][c_i] = max(sh["widths"].get(c_i, 0), min(60, longest + 2))
            sh["row"] += 1

    try:
        for i, pno in enumerate(pages):
            if cancel is not None and cancel.is_set():
                raise core.Dibatalkan()
            if progress:
                progress(i, len(pages), f"Halaman {pno + 1}")
            page = src[pno]
            if not page.get_text("text").strip():
                out.scan_pages.append(pno)
                continue
            try:
                found = page.find_tables().tables
            except Exception:  # noqa: BLE001
                found = []
            sh = sheet_for(pno)
            if not found:
                out.text_pages.append(pno)
                rows = _text_rows(page)
                if combine and sh["row"] > 1:
                    sh["row"] += 1
                if combine:
                    sh["ws"].cell(row=sh["row"], column=1, value=f"Halaman {pno + 1} (teks)").font = bold
                    sh["row"] += 1
                write_rows(sh, rows, header=False)
                sh["last_header"] = None
                continue
            for t in found:
                rows = [[_clean(c) for c in r] for r in t.extract()]
                rows = [r for r in rows if any(r)]
                if not rows:
                    continue
                out.tables += 1
                head = rows[0]
                # Tabel yang bersambung ke halaman berikutnya: baris judul yang terulang dilewati
                # dan isinya langsung disambung di bawah tabel sebelumnya.
                continues = (combine and sh["last_header"] is not None and sh["last_page"] == pno - 1
                             and len(head) == len(sh["last_header"]))
                if continues and head == sh["last_header"]:
                    rows = rows[1:]
                if not continues and sh["row"] > 1:
                    sh["row"] += 1
                write_rows(sh, rows, header=not continues)
                if not continues:
                    sh["last_header"] = head
                sh["last_page"] = pno
    finally:
        src.close()

    if not sheets:
        ws = wb.create_sheet("Hasil")
        ws.cell(row=1, column=1, value="Halaman yang dipilih tidak berisi teks. Jalankan OCR terlebih dahulu.")
    for sh in sheets.values():
        ws = sh["ws"]
        for c_i, w in sh["widths"].items():
            ws.column_dimensions[get_column_letter(c_i + 1)].width = max(8, w)
        if combine and out.tables and ws.max_row > 1:
            ws.freeze_panes = "A2"
    wb.save(out_path)
    out.files.append(out_path)
    if progress:
        progress(len(pages), len(pages), "Selesai")
    return out
