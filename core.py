"""
Mesin pemrosesan PrimeDF.

Seluruh fungsi di modul ini bekerja secara lokal. Tidak ada satu pun
baris yang membuka koneksi jaringan. Pustaka yang dipakai:
PyMuPDF (pemrosesan PDF, OCR bawaan berbasis Tesseract) dan Pillow.
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional

import pymupdf

APP_NAME = "PrimeDF"
APP_VERSION = "0.3.0"

ProgressFn = Optional[Callable[[int, int, str], None]]


class Dibatalkan(Exception):
    """Dilempar saat pengguna menekan tombol Batal."""


class PasswordDiperlukan(Exception):
    """Dilempar saat PDF terenkripsi dan password belum/salah diberikan."""



def app_dir() -> str:
    """Folder aplikasi, baik saat dijalankan sebagai skrip maupun .exe."""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", None)
        if base and os.path.isdir(os.path.join(base, "tessdata")):
            return base
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def tessdata_dir() -> str:
    return os.path.join(app_dir(), "tessdata")


def available_ocr_languages() -> list[str]:
    folder = tessdata_dir()
    if not os.path.isdir(folder):
        return []
    return sorted(
        f[: -len(".traineddata")]
        for f in os.listdir(folder)
        if f.endswith(".traineddata") and f != "osd.traineddata"
    )



def open_pdf(path: str, password: Optional[str] = None) -> pymupdf.Document:
    doc = pymupdf.open(path)
    if not doc.is_pdf:
        doc.close()
        raise ValueError(f"Berkas ini bukan PDF: {os.path.basename(path)}")
    if doc.needs_pass:
        if not password or not doc.authenticate(password):
            doc.close()
            raise PasswordDiperlukan(os.path.basename(path))
    return doc


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}".replace(".", ",")
        size /= 1024
    return f"{n} B"


def suffixed_path(path: str, suffix: str, folder: Optional[str] = None) -> str:
    """contoh.pdf -> contoh_kompres.pdf, dengan nomor bila sudah ada."""
    base = os.path.splitext(os.path.basename(path))[0]
    folder = folder or os.path.dirname(os.path.abspath(path))
    candidate = os.path.join(folder, f"{base}{suffix}.pdf")
    i = 2
    while os.path.exists(candidate):
        candidate = os.path.join(folder, f"{base}{suffix} ({i}).pdf")
        i += 1
    return candidate


def save_pdf(doc: pymupdf.Document, out_path: str) -> None:
    """Simpan sebagai berkas baru yang bersih, lewat berkas sementara.

    garbage=4 membuang objek yang tidak lagi dipakai, termasuk isi lama
    yang sudah diredaksi, sehingga tidak tersisa di dalam berkas.
    """
    out_path = os.path.abspath(out_path)
    folder = os.path.dirname(out_path)
    fd, tmp = tempfile.mkstemp(suffix=".pdf", dir=folder)
    os.close(fd)
    try:
        doc.save(tmp, garbage=4, deflate=True, clean=True, use_objstms=1)
        os.replace(tmp, out_path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _check_cancel(cancel: Optional[threading.Event]) -> None:
    if cancel is not None and cancel.is_set():
        raise Dibatalkan()


def _report(progress: ProgressFn, done: int, total: int, msg: str) -> None:
    if progress:
        progress(done, total, msg)



@dataclass
class PageRef:
    """Satu halaman di ruang kerja: berkas sumber, indeks halaman, rotasi tambahan."""
    src: str
    index: int
    rotate: int = 0  # kelipatan 90, searah jarum jam, ditambahkan ke rotasi asli
    password: Optional[str] = None


def build_pdf(
    pages: list[PageRef],
    out_path: str,
    progress: ProgressFn = None,
    cancel: Optional[threading.Event] = None,
) -> int:
    """Susun daftar halaman (dari satu atau banyak berkas) menjadi satu PDF baru."""
    if not pages:
        raise ValueError("Tidak ada halaman untuk disimpan.")
    sources: dict[str, pymupdf.Document] = {}
    out = pymupdf.open()
    try:
        total = len(pages)
        i = 0
        while i < total:
            _check_cancel(cancel)
            ref = pages[i]
            if ref.src not in sources:
                sources[ref.src] = open_pdf(ref.src, ref.password)
            src = sources[ref.src]
            # gabungkan halaman berurutan dari sumber yang sama agar cepat
            j = i
            while (
                j + 1 < total
                and pages[j + 1].src == ref.src
                and pages[j + 1].index == pages[j].index + 1
            ):
                j += 1
            start_out = out.page_count
            out.insert_pdf(src, from_page=pages[i].index, to_page=pages[j].index)
            for k in range(i, j + 1):
                delta = pages[k].rotate % 360
                if delta:
                    pg = out[start_out + (k - i)]
                    pg.set_rotation((pg.rotation + delta) % 360)
            i = j + 1
            _report(progress, i, total, f"Menyusun halaman {i} dari {total}")
        save_pdf(out, out_path)
        return out.page_count
    finally:
        out.close()
        for d in sources.values():
            d.close()


def parse_ranges(text: str, n_pages: int) -> list[list[int]]:
    """Ubah teks seperti '1-3, 5, 8-' menjadi daftar kelompok indeks (mulai 0).

    Setiap bagian yang dipisah koma menjadi satu kelompok.
    """
    groups: list[list[int]] = []
    cleaned = text.replace(";", ",").strip()
    if not cleaned:
        raise ValueError("Rentang halaman masih kosong.")
    for part in cleaned.split(","):
        part = part.strip().replace(" ", "")
        if not part:
            continue
        m = re.fullmatch(r"(\d*)-(\d*)|(\d+)", part)
        if not m:
            raise ValueError(f"Format rentang tidak dikenali: '{part}'")
        if m.group(3):
            a = b = int(m.group(3))
        else:
            a = int(m.group(1)) if m.group(1) else 1
            b = int(m.group(2)) if m.group(2) else n_pages
        if a < 1 or b > n_pages or a > b:
            raise ValueError(
                f"Rentang '{part}' di luar jumlah halaman (1 sampai {n_pages})."
            )
        groups.append(list(range(a - 1, b)))
    if not groups:
        raise ValueError("Rentang halaman masih kosong.")
    return groups


def split_every(n_pages: int, k: int) -> list[list[int]]:
    if k < 1:
        raise ValueError("Jumlah halaman per berkas minimal 1.")
    return [list(range(s, min(s + k, n_pages))) for s in range(0, n_pages, k)]


def split_pages(
    pages: list[PageRef],
    groups: list[list[int]],
    out_folder: str,
    base_name: str,
    progress: ProgressFn = None,
    cancel: Optional[threading.Event] = None,
) -> list[str]:
    os.makedirs(out_folder, exist_ok=True)
    results = []
    width = max(2, len(str(len(groups))))
    for gi, group in enumerate(groups, start=1):
        _check_cancel(cancel)
        first, last = group[0] + 1, group[-1] + 1
        label = f"hal {first}" if first == last else f"hal {first}-{last}"
        name = f"{base_name}_{str(gi).zfill(width)} ({label}).pdf"
        path = os.path.join(out_folder, name)
        build_pdf([pages[i] for i in group], path)
        results.append(path)
        _report(progress, gi, len(groups), f"Membuat berkas {gi} dari {len(groups)}")
    return results



COMPRESS_PRESETS = {
    "ringan": dict(
        label="Ringan: kualitas tinggi, cocok untuk dokumen yang akan dicetak",
        dpi_threshold=225, dpi_target=150, quality=80,
    ),
    "sedang": dict(
        label="Sedang: seimbang, disarankan untuk unggah dan surel",
        dpi_threshold=165, dpi_target=120, quality=65,
    ),
    "kuat": dict(
        label="Kuat: ukuran terkecil, cukup untuk dibaca di layar",
        dpi_threshold=120, dpi_target=96, quality=50,
    ),
}


@dataclass
class CompressResult:
    src: str
    out: Optional[str]
    before: int
    after: int

    @property
    def saved_pct(self) -> float:
        if self.before == 0:
            return 0.0
        pct = 100.0 * (1 - self.after / self.before)
        return min(pct, 99.0) if self.after > 0 else pct


def compress_pdf(
    src: str,
    out_path: str,
    preset: str = "sedang",
    grayscale: bool = False,
    password: Optional[str] = None,
) -> CompressResult:
    p = COMPRESS_PRESETS[preset]
    before = os.path.getsize(src)
    doc = open_pdf(src, password)
    try:
        doc.rewrite_images(
            dpi_threshold=p["dpi_threshold"],
            dpi_target=p["dpi_target"],
            quality=p["quality"],
            lossy=True,
            lossless=True,
            bitonal=False,
            color=True,
            gray=True,
            set_to_gray=grayscale,
        )
        save_pdf(doc, out_path)
    finally:
        doc.close()
    after = os.path.getsize(out_path)
    if after >= before:
        # hasil tidak lebih kecil: jangan tinggalkan berkas yang lebih besar
        os.remove(out_path)
        return CompressResult(src, None, before, before)
    return CompressResult(src, out_path, before, after)



def page_has_text(page: pymupdf.Page, min_chars: int = 15) -> bool:
    return len(page.get_text("text").strip()) >= min_chars


_OCR_FONT = None


def _ocr_font() -> pymupdf.Font:
    global _OCR_FONT
    if _OCR_FONT is None:
        _OCR_FONT = pymupdf.Font("helv")
    return _OCR_FONT


def ocr_page_in_place(page: pymupdf.Page, language: str = "ind+eng", dpi: int = 300) -> int:
    """OCR satu halaman lalu tanam teks tak terlihat tepat di atas gambarnya.

    Gambar asli tidak diubah sama sekali, sehingga ukuran berkas hampir
    tidak bertambah. Mendukung halaman yang diputar.
    Mengembalikan jumlah kata yang dikenali.
    """
    tess = tessdata_dir()
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
    pix.set_dpi(dpi, dpi)
    ocr_doc = pymupdf.open("pdf", pix.pdfocr_tobytes(language=language, tessdata=tess))
    try:
        op = ocr_doc[0]
        sx = page.rect.width / op.rect.width
        sy = page.rect.height / op.rect.height
        words = op.get_text("words")
    finally:
        ocr_doc.close()
    font = _ocr_font()
    derot = page.derotation_matrix
    count = 0
    for x0, y0, x1, y1, text, *_ in words:
        text = text.strip()
        if not text:
            continue
        x0, x1, y0, y1 = x0 * sx, x1 * sx, y0 * sy, y1 * sy
        w, h = x1 - x0, y1 - y0
        if w <= 0 or h <= 0:
            continue
        length = font.text_length(text, fontsize=1)
        fs = w / length if length > 0 else h
        fs = max(1.0, min(fs, h * 1.6))
        point = pymupdf.Point(x0, y1 - h * 0.18) * derot
        page.insert_text(
            point, text, fontname="helv", fontsize=fs,
            rotate=page.rotation, render_mode=3,
        )
        count += 1
    return count


@dataclass
class OcrResult:
    src: str
    out: str
    pages_ocr: int
    pages_skipped: int
    words: int


def ocr_document(
    doc: pymupdf.Document,
    language: str = "ind+eng",
    dpi: int = 300,
    progress: ProgressFn = None,
    cancel: Optional[threading.Event] = None,
) -> tuple[int, int, int]:
    """OCR semua halaman tanpa teks di dokumen yang sudah terbuka."""
    pages_ocr = skipped = words = 0
    total = doc.page_count
    for i in range(total):
        _check_cancel(cancel)
        page = doc[i]
        _report(progress, i, total, f"Membaca halaman {i + 1} dari {total}")
        if page_has_text(page):
            skipped += 1
            continue
        words += ocr_page_in_place(page, language, dpi)
        pages_ocr += 1
    _report(progress, total, total, "OCR selesai")
    return pages_ocr, skipped, words


def ocr_pdf(
    src: str,
    out_path: str,
    language: str = "ind+eng",
    dpi: int = 300,
    password: Optional[str] = None,
    progress: ProgressFn = None,
    cancel: Optional[threading.Event] = None,
) -> OcrResult:
    _check_languages(language)
    doc = open_pdf(src, password)
    try:
        pages_ocr, skipped, words = ocr_document(doc, language, dpi, progress, cancel)
        if pages_ocr == 0:
            return OcrResult(src, "", 0, skipped, 0)
        save_pdf(doc, out_path)
        return OcrResult(src, out_path, pages_ocr, skipped, words)
    finally:
        doc.close()


def _check_languages(language: str) -> None:
    have = set(available_ocr_languages())
    missing = [l for l in language.split("+") if l not in have]
    if missing:
        raise FileNotFoundError(
            "Data bahasa OCR tidak ditemukan: "
            + ", ".join(missing)
            + f".\nPastikan berkas .traineddata ada di folder:\n{tessdata_dir()}"
        )



REDACTION_PATTERNS: dict[str, tuple[str, str]] = {
    "nik": (
        "NIK / NPWP 16 digit",
        r"(?<!\d)\d{4}[ .\-]?\d{4}[ .\-]?\d{4}[ .\-]?\d{4}(?!\d)",
    ),
    "npwp15": (
        "NPWP 15 digit (format lama)",
        r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}\.?\d[\-.]?\d{3}\.?\d{3}(?!\d)",
    ),
    "email": (
        "Alamat surel",
        r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+",
    ),
    "telepon": (
        "Nomor telepon / HP",
        r"(?<![\d+])(?:\+62|62|0)[ \-]?8\d{1,3}[ \-]?\d{3,4}[ \-]?\d{3,5}(?!\d)",
    ),
}


@dataclass
class Temuan:
    page: int            # indeks halaman, mulai 0
    kind: str            # kunci pola atau 'frasa'
    text: str
    rects: list[pymupdf.Rect] = field(default_factory=list)  # koordinat halaman tanpa rotasi


def _line_texts(page: pymupdf.Page):
    """Kelompokkan kata per baris, lengkap dengan peta posisi karakter -> kata."""
    words = page.get_text("words")
    lines: dict[tuple[int, int], list] = {}
    for w in words:
        lines.setdefault((w[5], w[6]), []).append(w)
    for key in sorted(lines):
        ws = sorted(lines[key], key=lambda w: w[7])
        parts, spans, pos = [], [], 0
        for w in ws:
            if parts:
                pos += 1
            spans.append((pos, pos + len(w[4]), pymupdf.Rect(w[:4])))
            parts.append(w[4])
            pos += len(w[4])
        yield " ".join(parts), spans


def _rects_for_match(page: pymupdf.Page, matched: str, start: int, end: int, spans) -> list[pymupdf.Rect]:
    found = page.search_for(matched)
    if found:
        return [pymupdf.Rect(r) for r in found]
    rect = pymupdf.Rect()
    for a, b, r in spans:
        if a < end and b > start:
            rect |= r
    return [rect] if not rect.is_empty else []


def find_sensitive(
    doc: pymupdf.Document,
    pattern_keys: Iterable[str],
    phrases: Iterable[str] = (),
    progress: ProgressFn = None,
    cancel: Optional[threading.Event] = None,
) -> list[Temuan]:
    pattern_keys = list(pattern_keys)
    phrases = [p.strip() for p in phrases if p and p.strip()]
    compiled = [(k, re.compile(REDACTION_PATTERNS[k][1])) for k in pattern_keys]
    results: list[Temuan] = []
    total = doc.page_count
    for pno in range(total):
        _check_cancel(cancel)
        _report(progress, pno, total, f"Mencari di halaman {pno + 1} dari {total}")
        page = doc[pno]
        seen: set[tuple] = set()
        for line, spans in _line_texts(page):
            for key, rx in compiled:
                for m in rx.finditer(line):
                    sig = (m.group(), key)
                    if sig in seen:
                        continue
                    seen.add(sig)
                    rects = _rects_for_match(page, m.group(), m.start(), m.end(), spans)
                    if rects:
                        results.append(Temuan(pno, key, m.group(), rects))
        for phrase in phrases:
            rects = page.search_for(phrase)
            if rects:
                results.append(Temuan(pno, "frasa", phrase, [pymupdf.Rect(r) for r in rects]))
    _report(progress, total, total, "Pencarian selesai")
    return _dedupe(results)


def _dedupe(items: list[Temuan]) -> list[Temuan]:
    """Buang temuan yang seluruh kotaknya sudah tertutup temuan lain di halaman yang sama."""
    keep: list[Temuan] = []
    for it in sorted(items, key=lambda t: (t.page, -sum(r.get_area() for r in t.rects))):
        covered = False
        for k in keep:
            if k.page != it.page:
                continue
            if all(any(_contains(kr, r) for kr in k.rects) for r in it.rects):
                covered = True
                break
        if not covered:
            keep.append(it)
    keep.sort(key=lambda t: (t.page, min((r.y0 for r in t.rects), default=0)))
    return keep


def _contains(big: pymupdf.Rect, small: pymupdf.Rect, tol: float = 1.0) -> bool:
    return (
        small.x0 >= big.x0 - tol and small.y0 >= big.y0 - tol
        and small.x1 <= big.x1 + tol and small.y1 <= big.y1 + tol
    )


def redact_rects(page: pymupdf.Page, rects: list, fill=(0, 0, 0)) -> None:
    """Hapus isi beberapa kotak secara permanen dalam dua tahap.

    Kotak baris teks di PDF biasanya saling bertumpuk sedikit, dan MuPDF menghapus
    setiap huruf yang kotaknya tersentuh. Karena itu teks dihapus memakai bagian
    tengah kotak saja (huruf baris tetangga aman), lalu piksel gambar, garis yang
    tertutup penuh, dan kotak isian memakai kotak utuh. fill=False: tanpa kotak isian.
    """
    if not rects:
        return
    for r in rects:
        r = pymupdf.Rect(r)
        inset = r.height * 0.3
        page.add_redact_annot(pymupdf.Rect(r.x0, r.y0 + inset, r.x1, r.y1 - inset), fill=False)
    page.apply_redactions(
        images=getattr(pymupdf, "PDF_REDACT_IMAGE_NONE", 0),
        graphics=getattr(pymupdf, "PDF_REDACT_LINE_ART_NONE", 0),
        text=getattr(pymupdf, "PDF_REDACT_TEXT_REMOVE", 0),
    )
    for r in rects:
        page.add_redact_annot(pymupdf.Rect(r), fill=fill)
    page.apply_redactions(
        images=getattr(pymupdf, "PDF_REDACT_IMAGE_PIXELS", 2),
        graphics=getattr(pymupdf, "PDF_REDACT_LINE_ART_REMOVE_IF_COVERED", 1),
        text=getattr(pymupdf, "PDF_REDACT_TEXT_NONE", 1),
    )


def display_rect_to_page(page: pymupdf.Page, rect: pymupdf.Rect) -> pymupdf.Rect:
    """Kotak pada tampilan (sesudah rotasi) -> koordinat halaman tanpa rotasi."""
    r = pymupdf.Rect(rect) * page.derotation_matrix
    r.normalize()
    return r


def page_rect_to_display(page: pymupdf.Page, rect: pymupdf.Rect) -> pymupdf.Rect:
    r = pymupdf.Rect(rect) * page.rotation_matrix
    r.normalize()
    return r


class RedactionSession:
    """Dokumen kerja di memori untuk satu proses redaksi.

    Urutannya: buka (opsional OCR) -> cari -> tandai area -> terapkan & simpan.
    Berkas asli tidak pernah diubah.
    """

    def __init__(self, src: str, password: Optional[str] = None):
        self.src = src
        self.doc = open_pdf(src, password)
        self.ocr_pages = 0

    def close(self) -> None:
        if self.doc is not None:
            self.doc.close()
            self.doc = None

    def run_ocr(self, language="ind+eng", dpi=300, progress=None, cancel=None) -> int:
        _check_languages(language)
        pages, _, _ = ocr_document(self.doc, language, dpi, progress, cancel)
        self.ocr_pages = pages
        return pages

    def pages_without_text(self) -> int:
        return sum(1 for p in self.doc if not page_has_text(p))

    def find(self, pattern_keys, phrases=(), progress=None, cancel=None) -> list[Temuan]:
        return find_sensitive(self.doc, pattern_keys, phrases, progress, cancel)

    def apply_and_save(
        self,
        temuan: list[Temuan],
        areas: dict[int, list[pymupdf.Rect]],
        out_path: str,
        scrub: bool = True,
        progress: ProgressFn = None,
    ) -> int:
        """Terapkan redaksi lalu simpan ke berkas baru. Mengembalikan jumlah kotak."""
        per_page: dict[int, list[pymupdf.Rect]] = {}
        for t in temuan:
            per_page.setdefault(t.page, []).extend(t.rects)
        for pno, rects in areas.items():
            per_page.setdefault(pno, []).extend(rects)
        total_boxes = 0
        pages = sorted(per_page)
        for n, pno in enumerate(pages, start=1):
            page = self.doc[pno]
            rects = []
            for r in per_page[pno]:
                r = pymupdf.Rect(r)
                rects.append(pymupdf.Rect(r.x0 - 1.0, r.y0 - 0.5, r.x1 + 1.0, r.y1 + 0.5))
            redact_rects(page, rects, fill=(0, 0, 0))
            total_boxes += len(rects)
            _report(progress, n, len(pages), f"Meredaksi halaman {pno + 1}")
        if scrub:
            self.doc.scrub(
                attached_files=True,
                clean_pages=True,
                embedded_files=True,
                hidden_text=False,   # lapisan teks OCR harus tetap ada
                javascript=True,
                metadata=True,
                redactions=True,
                redact_images=0,
                remove_links=False,
                reset_fields=False,
                reset_responses=True,
                thumbnails=True,
                xml_metadata=True,
            )
        save_pdf(self.doc, out_path)
        return total_boxes


def verify_redaction(out_path: str, temuan: list[Temuan]) -> list[str]:
    """Buka hasil dan pastikan teks yang diredaksi tidak bisa ditemukan lagi
    di halaman tempat teks itu diredaksi."""
    doc = open_pdf(out_path)
    try:
        leftovers = []
        cache: dict[int, str] = {}
        for t in temuan:
            if t.page not in cache:
                cache[t.page] = re.sub(r"\s+", "", doc[t.page].get_text("text")).lower()
            needle = re.sub(r"\s+", "", t.text).lower()
            if needle and needle in cache[t.page]:
                leftovers.append(f"Halaman {t.page + 1}: {t.text}")
        return leftovers
    finally:
        doc.close()
