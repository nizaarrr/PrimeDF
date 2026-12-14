"""
Operasi penyuntingan untuk penampil PrimeDF.

Koordinat "tampilan" adalah koordinat halaman sebagaimana terlihat di layar
(sesudah rotasi halaman diterapkan). Koordinat "halaman" adalah koordinat PDF
tanpa rotasi, yang dipakai oleh PyMuPDF untuk anotasi, teks, dan gambar.
Semua operasi berjalan lokal; tidak ada akses jaringan.
"""

from __future__ import annotations

import html
import json
import os
import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Optional

import pymupdf

import core

HIGHLIGHT_YELLOW = (1.0, 0.86, 0.2)


def to_page_rect(page: pymupdf.Page, display_rect) -> pymupdf.Rect:
    return core.display_rect_to_page(page, pymupdf.Rect(display_rect))


def to_page_point(page: pymupdf.Page, display_point) -> pymupdf.Point:
    return pymupdf.Point(display_point) * page.derotation_matrix


def to_display_rect(page: pymupdf.Page, page_rect) -> pymupdf.Rect:
    return core.page_rect_to_display(page, pymupdf.Rect(page_rect))


PERMISSIONS = (
    (pymupdf.PDF_PERM_PRINT, "mencetak"), (pymupdf.PDF_PERM_COPY, "menyalin teks dan gambar"),
    (pymupdf.PDF_PERM_MODIFY, "mengubah isi"), (pymupdf.PDF_PERM_ANNOTATE, "menambah komentar dan stempel"),
    (pymupdf.PDF_PERM_FORM, "mengisi formulir"), (pymupdf.PDF_PERM_ASSEMBLE, "menyusun halaman"),
)


class Dibatasi(Exception):
    """Pembuat dokumen tidak mengizinkan tindakan ini."""


class Document:
    """PDF yang terbuka untuk dibaca dan disunting, lengkap dengan riwayat urungkan.

    Berkas dibaca ke memori lebih dulu supaya Windows tidak mengunci berkas aslinya,
    sehingga "Simpan" bisa menimpa berkas yang sama.
    """

    MAX_UNDO = 30
    MAX_UNDO_BYTES = 400 * 1024 * 1024

    def __init__(self, path: Optional[str], doc: pymupdf.Document, password: Optional[str] = None):
        self.path = path
        self.doc = doc
        self.password = password
        self.owner_password: Optional[str] = None
        self.changes = 0
        self.fonts_added = False
        # Riwayat berupa salinan utuh dokumen. Fitur jurnal bawaan PyMuPDF tidak dipakai
        # karena membuat pembacaan teks di halaman berputar gagal di luar sebuah operasi.
        self._undo: list[tuple[str, bytes]] = []
        self._redo: list[tuple[str, bytes]] = []

    @classmethod
    def open(cls, path: str, password: Optional[str] = None) -> "Document":
        with open(path, "rb") as f:
            data = f.read()
        doc = pymupdf.open("pdf", data)
        if not doc.is_pdf:
            doc.close()
            raise ValueError("Berkas ini bukan PDF.")
        if doc.needs_pass and (not password or not doc.authenticate(password)):
            doc.close()
            raise core.PasswordDiperlukan(os.path.basename(path))
        return cls(os.path.abspath(path), doc, password)

    @property
    def title(self) -> str:
        return os.path.basename(self.path) if self.path else "Tanpa judul.pdf"

    @property
    def dirty(self) -> bool:
        return self.changes != 0

    @property
    def encrypted(self) -> bool:
        return bool(self.doc.is_encrypted or self.password)

    def _snapshot(self) -> bytes:
        return self.doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_KEEP)

    def _restore(self, data: bytes) -> None:
        old = self.doc
        doc = pymupdf.open("pdf", data)
        if doc.needs_pass and self.password:
            doc.authenticate(self.password)
        if self.owner_password:
            doc.authenticate(self.owner_password)
        self.doc = doc
        old.close()

    def allowed(self, perm: int) -> bool:
        if perm == pymupdf.PDF_PERM_FORM:
            # Izin berkomentar juga mencakup pengisian formulir menurut standar PDF.
            perm |= pymupdf.PDF_PERM_ANNOTATE
        return bool(self.doc.permissions & perm)

    def denied(self) -> list[str]:
        """Tindakan yang dilarang pembuat dokumen (kosong bila tidak ada batasan)."""
        return [label for bit, label in PERMISSIONS if not self.doc.permissions & bit]

    def unlock(self, owner_password: str) -> bool:
        """Buka semua izin dengan password pemilik. Hanya berlaku di sesi ini."""
        if self.doc.authenticate(owner_password) & 4:
            self.owner_password = owner_password
            return True
        return False

    @contextmanager
    def op(self, name: str, need: int = pymupdf.PDF_PERM_MODIFY):
        """Bungkus satu langkah edit agar bisa diurungkan sebagai satu kesatuan.
        Bila langkahnya gagal di tengah jalan, dokumen dikembalikan seperti semula."""
        if not self.allowed(need):
            label = dict(PERMISSIONS).get(need, "mengubah isi")
            raise Dibatasi(f"Pembuat dokumen tidak mengizinkan {label}. Bila Anda memegang password pemiliknya, "
                           "buka izin lewat tab Lindungi.")
        before = self._snapshot()
        try:
            yield
        except BaseException:
            self._restore(before)
            raise
        self._undo.append((name, before))
        self._redo.clear()
        self.changes += 1
        while len(self._undo) > self.MAX_UNDO or (
                len(self._undo) > 1 and sum(len(b) for _, b in self._undo) > self.MAX_UNDO_BYTES):
            self._undo.pop(0)

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo_name(self) -> str:
        return self._undo[-1][0] if self._undo else ""

    def redo_name(self) -> str:
        return self._redo[-1][0] if self._redo else ""

    def undo(self) -> bool:
        if not self._undo:
            return False
        name, data = self._undo.pop()
        self._redo.append((name, self._snapshot()))
        self._restore(data)
        self.changes -= 1
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        name, data = self._redo.pop()
        self._undo.append((name, self._snapshot()))
        self._restore(data)
        self.changes += 1
        return True

    def replace_document(self, data: bytes, name: str) -> None:
        """Ganti seluruh isi dokumen (misalnya hasil OCR) sebagai satu langkah yang bisa diurungkan."""
        self._undo.append((name, self._snapshot()))
        self._redo.clear()
        self._restore(data)
        self.changes += 1

    def save(self, path: Optional[str] = None, *, user_pw: Optional[str] = None,
             remove_password: bool = False, owner_pw: Optional[str] = None,
             permissions: Optional[int] = None) -> str:
        """Simpan lewat berkas sementara, lalu tukar. Password asli dipertahankan
        kecuali diminta dihapus atau diganti; dua varian itu menghasilkan salinan,
        sehingga dokumen yang terbuka tetap merujuk ke berkas semula."""
        if not (path or self.path):
            raise ValueError("Dokumen belum punya nama berkas.")
        copy_only = bool(user_pw or owner_pw or remove_password)
        target = os.path.abspath(path or self.path)
        kwargs = dict(garbage=3, deflate=True, clean=True, use_objstms=1)
        if user_pw or owner_pw:
            kwargs.update(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=user_pw or "",
                          owner_pw=owner_pw or user_pw, permissions=-1 if permissions is None else permissions)
        elif remove_password:
            kwargs.update(encryption=pymupdf.PDF_ENCRYPT_NONE)
        else:
            kwargs.update(encryption=pymupdf.PDF_ENCRYPT_KEEP)
        if self.fonts_added:
            # Huruf utuh yang disematkan saat edit teks dipangkas ke karakter yang dipakai saja.
            try:
                self.doc.subset_fonts()
                self.fonts_added = False
            except Exception:  # noqa: BLE001
                pass
        fd, tmp = tempfile.mkstemp(suffix=".pdf", dir=os.path.dirname(target))
        os.close(fd)
        try:
            self.doc.save(tmp, **kwargs)
            os.replace(tmp, target)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        if not copy_only:
            self.path = target
            self.changes = 0
        return target

    def close(self) -> None:
        self.doc.close()


def _rgb(color) -> tuple[float, float, float]:
    if isinstance(color, str):
        color = color.lstrip("#")
        return tuple(int(color[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]
    return tuple(color)  # type: ignore[return-value]


def text_box_rect(text: str, fontsize: float, origin: pymupdf.Point) -> pymupdf.Rect:
    lines = text.splitlines() or [""]
    width = max(pymupdf.get_text_length(l or " ", "helv", fontsize) for l in lines) + fontsize
    height = len(lines) * fontsize * 1.25 + fontsize * 0.6
    return pymupdf.Rect(origin.x, origin.y, origin.x + width, origin.y + height)


def add_text_box(page: pymupdf.Page, display_point, text: str, fontsize: float = 12,
                 color="#000000") -> pymupdf.Annot:
    """Kotak teks yang bisa dipindah, disunting ulang, dan dihapus (anotasi FreeText)."""
    disp = text_box_rect(text, fontsize, pymupdf.Point(display_point))
    rect = to_page_rect(page, disp)
    annot = page.add_freetext_annot(rect, text, fontsize=fontsize, fontname="helv",
                                    text_color=_rgb(color), rotate=page.rotation)
    annot.set_border(width=0)
    annot.update(fontsize=fontsize, text_color=_rgb(color))
    return annot


def edit_text_box(page: pymupdf.Page, annot: pymupdf.Annot, text: str, fontsize: Optional[float] = None,
                  color=None) -> None:
    fs = fontsize or _freetext_size(annot)
    disp = to_display_rect(page, annot.rect)
    new_disp = text_box_rect(text, fs, disp.tl)
    annot.set_info(content=text)
    annot.set_rect(to_page_rect(page, new_disp))
    kw = {"fontsize": fs}
    if color is not None:
        kw["text_color"] = _rgb(color)
    annot.update(**kw)


def _freetext_size(annot: pymupdf.Annot) -> float:
    # annot.info tidak memuat DA; baca langsung dari objek anotasinya.
    try:
        da = annot.parent.parent.xref_get_key(annot.xref, "DA")[1]
    except Exception:  # noqa: BLE001
        da = ""
    m = re.search(r"([\d.]+)\s+Tf", da or "")
    try:
        return float(m.group(1)) if m else 12.0
    except ValueError:
        return 12.0


def add_image(page: pymupdf.Page, display_rect, image_path: str) -> None:
    rect = to_page_rect(page, display_rect)
    page.insert_image(rect, filename=image_path, keep_proportion=True, rotate=(-page.rotation) % 360)


def default_image_rect(page: pymupdf.Page, display_point, image_path: str, max_w: float = 200) -> pymupdf.Rect:
    pix = pymupdf.Pixmap(image_path)
    w = min(max_w, page.rect.width * 0.6)
    h = w * pix.height / max(pix.width, 1)
    p = pymupdf.Point(display_point)
    return pymupdf.Rect(p.x, p.y, p.x + w, p.y + h)


WHITEOUT_SUBJECT = "Tutup putih"


def is_whiteout(annot) -> bool:
    try:
        return annot.type[1] == "Square" and (annot.info or {}).get("subject") == WHITEOUT_SUBJECT
    except Exception:  # noqa: BLE001
        return False


def _whiteout_annot(page: pymupdf.Page, page_rect, fill="#ffffff") -> pymupdf.Annot:
    annot = page.add_rect_annot(pymupdf.Rect(page_rect).normalize())
    annot.set_colors(stroke=[], fill=_rgb(fill))
    annot.set_border(width=0)
    annot.set_info(subject=WHITEOUT_SUBJECT, title=WHITEOUT_SUBJECT)
    annot.update()
    return annot


def whiteout(page: pymupdf.Page, display_rect, fill="#ffffff") -> pymupdf.Annot:
    """Menutup area dengan kotak putih yang tetap bisa dipilih, dipindah, dan dihapus.
    Ini bukan redaksi: isi di bawahnya tetap ada di berkas."""
    return _whiteout_annot(page, to_page_rect(page, display_rect), fill)


def set_whiteout_fill(annot: pymupdf.Annot, fill) -> None:
    annot.set_colors(stroke=[], fill=_rgb(fill or "#ffffff"))
    annot.set_border(width=0)
    annot.set_opacity(1.0)
    annot.update()


# Sampai versi 0.5.0, Tutup putih digambar langsung ke isi halaman sebagai "q 1 1 1 rg x y w h re f Q"
# (urutannya bisa berbeda setelah disimpan). Pola ini dikenali agar tutupan lama bisa diangkat lagi.
_N = rb"(-?\d+(?:\.\d+)?|-?\.\d+)"
_OLD_WHITEOUT = re.compile(rb"(?<![A-Za-z])q\s+(1 1 1 rg\s+)?" + _N + rb"\s+" + _N + rb"\s+" + _N + rb"\s+" + _N
                           + rb"\s+re\s+(?:h\s+)?(1 1 1 rg\s+)?f\s+Q")


def old_whiteouts(page: pymupdf.Page) -> list:
    """Tutup putih lama di halaman: daftar (xref isi, awal, akhir, kotak halaman)."""
    doc = page.parent
    found = []
    limit = abs(page.rect) * 0.5   # kotak putih seukuran halaman biasanya latar dokumen, bukan tutupan
    for xref in page.get_contents():
        stream = doc.xref_stream(xref) or b""
        for m in _OLD_WHITEOUT.finditer(stream):
            if bool(m.group(1)) == bool(m.group(6)):   # warna putih harus disebut tepat sekali
                continue
            x, y, w, h = (float(m.group(i)) for i in range(2, 6))
            r = (pymupdf.Rect(x, y, x + w, y + h) * page.transformation_matrix).normalize()
            if 0 < abs(r) <= limit:
                found.append((xref, m.start(), m.end(), r))
    return found


def lift_old_whiteout(page: pymupdf.Page, display_point) -> Optional[pymupdf.Annot]:
    """Jadikan tutup putih lama di titik itu sebuah objek Tutup putih. None bila tidak ada."""
    p = to_page_point(page, display_point)
    hits = [h for h in old_whiteouts(page) if p in h[3]]
    if not hits:
        return None
    xref, start, end, rect = hits[-1]   # yang terakhir digambar berada paling atas
    doc = page.parent
    stream = doc.xref_stream(xref)
    doc.update_stream(xref, stream[:start] + stream[end:])
    return _whiteout_annot(page, rect)


def add_shape(page: pymupdf.Page, kind: str, display_rect, color="#C0392B", width: float = 1.5) -> pymupdf.Annot:
    rect = to_page_rect(page, display_rect)
    annot = page.add_circle_annot(rect) if kind == "elips" else page.add_rect_annot(rect)
    annot.set_colors(stroke=_rgb(color))
    annot.set_border(width=width)
    annot.update()
    return annot


def add_line(page: pymupdf.Page, display_p1, display_p2, color="#C0392B", width: float = 1.5,
             arrow: bool = False) -> pymupdf.Annot:
    annot = page.add_line_annot(to_page_point(page, display_p1), to_page_point(page, display_p2))
    annot.set_colors(stroke=_rgb(color))
    annot.set_border(width=width)
    if arrow:
        annot.set_line_ends(pymupdf.PDF_ANNOT_LE_NONE, pymupdf.PDF_ANNOT_LE_OPEN_ARROW)
    annot.update()
    return annot


def add_ink(page: pymupdf.Page, display_points, color="#1E2A1A", width: float = 1.5) -> Optional[pymupdf.Annot]:
    pts = [tuple(to_page_point(page, p)) for p in display_points]
    if len(pts) < 2:
        return None
    annot = page.add_ink_annot([pts])
    annot.set_colors(stroke=_rgb(color))
    annot.set_border(width=width)
    annot.update()
    return annot


def add_note(page: pymupdf.Page, display_point, text: str, color="#F5C518") -> pymupdf.Annot:
    annot = page.add_text_annot(to_page_point(page, display_point), text, icon="Comment")
    annot.set_colors(stroke=_rgb(color))
    annot.update()
    return annot


MARKUP_KINDS = ("highlight", "underline", "strikeout")


def merge_line_rects(word_rects: list) -> list:
    """Gabungkan kotak kata yang sebaris menjadi satu kotak, termasuk spasi di antaranya, agar
    stabilo, garis bawah, dan coretan tampak menyambung seperti di Acrobat atau Word."""
    out: list = []
    for r in (pymupdf.Rect(x) for x in word_rects):
        if out:
            last = out[-1]
            overlap = min(last.y1, r.y1) - max(last.y0, r.y0)
            if overlap > 0.5 * min(last.height, r.height) and 0 <= r.x0 - last.x1 < 1.5 * max(last.height, r.height):
                out[-1] = last | r
                continue
        out.append(r)
    return out


def add_markup(page: pymupdf.Page, kind: str, word_rects: list, color=None) -> Optional[pymupdf.Annot]:
    rects = merge_line_rects(word_rects)
    if not rects:
        return None
    fn = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
          "strikeout": page.add_strikeout_annot}[kind]
    annot = fn(rects)
    if color is not None or kind == "highlight":
        annot.set_colors(stroke=_rgb(color) if color is not None else HIGHLIGHT_YELLOW)
    annot.update()
    return annot


def set_annot_color(page: pymupdf.Page, annot: pymupdf.Annot, color) -> bool:
    """Ganti warna anotasi. Stempel dan jenis lain tanpa warna garis tidak diubah (False)."""
    kind = annot.type[1]
    rgb = _rgb(color)
    if is_whiteout(annot):
        set_whiteout_fill(annot, color)
        return True
    if kind == "FreeText":
        annot.update(fontsize=_freetext_size(annot), text_color=rgb)
        return True
    if kind in ("Stamp", "Widget", "Link", "Popup", "FileAttachment", "Redact"):
        return False
    annot.set_colors(stroke=rgb)
    annot.update()
    return True


def annot_at(page: pymupdf.Page, page_point, tolerance: float = 3) -> Optional[pymupdf.Annot]:
    p = pymupdf.Point(page_point)
    found = None
    for a in page.annots():
        r = pymupdf.Rect(a.rect)
        r.x0 -= tolerance
        r.y0 -= tolerance
        r.x1 += tolerance
        r.y1 += tolerance
        if p in r:
            found = a  # anotasi yang terakhir digambar berada paling atas
    return found


MOVABLE_TYPES = {"Square", "Circle", "FreeText", "Text", "Stamp", "FileAttachment"}


def can_move(annot: pymupdf.Annot) -> bool:
    return annot.type[1] in MOVABLE_TYPES


def move_annot(page: pymupdf.Page, annot: pymupdf.Annot, display_dx: float, display_dy: float) -> bool:
    if not can_move(annot):
        return False
    disp = to_display_rect(page, annot.rect)
    disp = pymupdf.Rect(disp.x0 + display_dx, disp.y0 + display_dy, disp.x1 + display_dx, disp.y1 + display_dy)
    annot.set_rect(to_page_rect(page, disp))
    annot.update()
    return True


def annot_label(annot: pymupdf.Annot) -> str:
    if is_whiteout(annot):
        return "tutup putih"
    return {
        "FreeText": "kotak teks", "Text": "catatan", "Square": "kotak", "Circle": "elips",
        "Line": "garis", "Ink": "coretan pena", "Highlight": "stabilo", "Underline": "garis bawah",
        "StrikeOut": "coretan teks", "Stamp": "stempel",
    }.get(annot.type[1], annot.type[1])


@dataclass(frozen=True)
class Style:
    """Gaya satu potongan teks. Ukuran adalah ukuran dasar; superskrip dan subskrip
    digambar lebih kecil saat ditulis."""
    font: str
    size: float
    bold: bool = False
    italic: bool = False
    color: str = "#000000"
    underline: bool = False
    strike: bool = False
    script: int = 0  # 1 superskrip, -1 subskrip
    highlight: Optional[str] = None


@dataclass
class Para:
    align: int  # 0 kiri, 1 tengah, 2 kanan, 3 rata kanan-kiri
    runs: list  # [(teks, Style)]

    @property
    def text(self) -> str:
        return "".join(t for t, _ in self.runs)


def merge_runs(runs: list) -> list:
    out = []
    for t, st in runs:
        if not t:
            continue
        if out and out[-1][1] == st:
            out[-1] = (out[-1][0] + t, st)
        else:
            out.append((t, st))
    return out


@dataclass
class TextBlock:
    """Satu paragraf atau blok teks horizontal di halaman, siap disunting di tempat."""
    bbox: pymupdf.Rect
    text: str
    size: float
    color: tuple
    font: str
    bold: bool
    italic: bool
    lineheight: Optional[float]
    align: int
    line_rects: list
    baseline: float = 0.0  # jarak garis dasar baris pertama dari tepi atas blok
    decor: list = field(default_factory=list)  # kotak objek garis bawah, coretan, dan stabilo milik blok ini
    paras: list = field(default_factory=list)  # [Para], isi blok lengkap dengan gaya per potongan


def _int_rgb(c: int) -> tuple:
    return ((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255


def _line_segments(line: dict) -> list[dict]:
    """Pecah satu baris rawdict di celah lebar (tab atau kolom) menjadi beberapa segmen."""
    segs, cur, last_x1 = [], None, None
    for sp in line["spans"]:
        if sp.get("alpha", 255) == 0:
            continue
        gap_limit = sp["size"] * 1.8
        for ch in sp["chars"]:
            blank = not ch["c"].strip()
            x0, x1 = ch["bbox"][0], ch["bbox"][2]
            if not blank and cur is not None and last_x1 is not None and x0 - last_x1 > gap_limit:
                segs.append(cur)
                cur = None
            if cur is None:
                if blank:
                    continue
                cur = {"chars": [], "boxes": [], "spans": [], "span_boxes": [], "origin_y": sp["origin"][1],
                       "y0": sp["bbox"][1], "y1": sp["bbox"][3], "x0": x0, "x1": x1}
            if not cur["spans"] or cur["spans"][-1][0] is not sp:
                cur["spans"].append([sp, ""])
                cur["span_boxes"].append([])
            cur["spans"][-1][1] += ch["c"]
            cur["span_boxes"][-1].append(ch["bbox"])
            cur["chars"].append(ch["c"])
            cur["boxes"].append((blank, x0, x1))
            cur["y0"], cur["y1"] = min(cur["y0"], sp["bbox"][1]), max(cur["y1"], sp["bbox"][3])
            if not blank:
                cur["x1"] = x1
                last_x1 = x1
    if cur is not None:
        segs.append(cur)
    out = []
    for g in segs:
        g["text"] = "".join(g["chars"]).strip()
        if g["text"]:
            g["rect"] = pymupdf.Rect(g["x0"], g["y0"], g["x1"], g["y1"])
            g["size"] = max(sp["size"] for sp, t in g["spans"] if t.strip())
            # Ukuran yang paling banyak dipakai: satu kata besar tidak membuat baris dianggap berbeda.
            g["main_size"] = max(((sp["size"], len(t.strip())) for sp, t in g["spans"] if t.strip()),
                                 key=lambda x: x[1])[0]
            boxes = g["boxes"]
            end = next((i for i, b in enumerate(boxes) if b[0]), len(boxes))
            g["first_word"] = boxes[end - 1][2] - boxes[0][1] if end else 0
            out.append(g)
    return out


def _hex(c) -> str:
    if isinstance(c, int):
        return f"#{c & 0xFFFFFF:06x}"
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v * 255))) for v in c[:3])


def _span_style(sp: dict, underline: bool) -> Style:
    font, flags = sp["font"], sp.get("flags", 0)
    sup = bool(flags & 1)
    return Style(font=font, size=round(sp["size"] / 0.7 if sup else sp["size"], 2),
                 bold=bool(flags & 16) or "bold" in font.lower(),
                 italic=bool(flags & 2) or "italic" in font.lower() or "oblique" in font.lower(),
                 color=_hex(sp.get("color", 0)), underline=underline, script=1 if sup else 0)


def _stretched(lines: list) -> bool:
    """Spasi antarkata di baris-baris yang tidak terakhir jelas lebih lebar dari spasi biasa:
    ciri teks rata kanan-kiri."""
    def spaces(g):
        gaps, last_x1, seen_blank = [], None, False
        for blank, x0, x1 in g["boxes"]:
            if blank:
                seen_blank = True
            else:
                if seen_blank and last_x1 is not None:
                    gaps.append(x0 - last_x1)
                last_x1, seen_blank = x1, False
        return gaps
    body = [w for g in lines[:-1] for w in spaces(g)]
    if not body:
        return False
    tail = spaces(lines[-1])
    normal = sum(tail) / len(tail) if tail else 0.28 * lines[-1]["main_size"]
    return sum(body) / len(body) > 1.15 * normal


def _para_align(lines: list, bbox: pymupdf.Rect) -> int:
    """Perataan satu paragraf. Paragraf satu baris dinilai dari letaknya di dalam blok."""
    if len(lines) > 1:
        lefts = [g["x0"] for g in lines]
        centers = [(g["x0"] + g["x1"]) / 2 for g in lines]
        rights = [g["x1"] for g in lines]
        spreads = [max(v) - min(v) for v in (lefts, centers, rights)]
        if spreads[0] <= 3:
            same_right = max(rights[:-1]) - min(rights[:-1]) < 1.0
            return 3 if same_right and (len(lines) >= 4 or _stretched(lines)) else 0
        return min(range(3), key=lambda i: spreads[i])
    g = lines[0]
    left, right = g["x0"] - bbox.x0, bbox.x1 - g["x1"]
    # Tidak menempel di tepi mana pun dan jarak kiri-kanannya sebanding: rata tengah. Baris pendek
    # yang hanya menjorok (jarak kiri jauh lebih kecil dari kanan) tetap rata kiri.
    if left > 2 and right > 2 and (abs(left - right) < 2.5 or min(left, right) / max(left, right) > 0.5):
        return 1
    if left > 2 and right < 1.5:
        return 2
    return 0


def _join_words(segs: list[dict]) -> list[dict]:
    """Teks rata kanan-kiri sering terbaca sebagai kata-kata terpisah pada garis dasar yang sama.
    Potongan yang berdampingan dengan celah wajar disatukan lagi menjadi satu baris."""
    out: list[dict] = []
    for g in sorted(segs, key=lambda g: (round(g["origin_y"], 1), g["x0"])):
        prev = out[-1] if out else None
        size = max(g["main_size"], prev["main_size"]) if prev else 0
        if prev and abs(g["origin_y"] - prev["origin_y"]) < 0.3 * size and 0 <= g["x0"] - prev["x1"] <= 1.8 * size:
            if not prev["chars"] or prev["chars"][-1].strip():
                prev["chars"].append(" ")
                prev["boxes"].append((True, prev["x1"], g["x0"]))
                prev["spans"][-1][1] += " "
                prev["span_boxes"][-1].append((prev["x1"], prev["y0"], g["x0"], prev["y1"]))
            prev["chars"] += g["chars"]
            prev["boxes"] += g["boxes"]
            prev["spans"] += g["spans"]
            prev["span_boxes"] += g["span_boxes"]
            prev["x1"] = g["x1"]
            prev["y0"], prev["y1"] = min(prev["y0"], g["y0"]), max(prev["y1"], g["y1"])
            prev["text"] = "".join(prev["chars"]).strip()
            prev["rect"] = pymupdf.Rect(prev["x0"], prev["y0"], prev["x1"], prev["y1"])
            prev["size"] = max(prev["size"], g["size"])
            continue
        out.append(g)
    return out


def _cluster(segs: list[dict]) -> list[list[dict]]:
    """Satukan segmen menjadi paragraf: baris berikutnya harus tepat di bawah, bertumpang
    tindih secara horizontal, dan berjarak sama dengan baris sebelumnya. Dua kolom
    berdampingan tidak pernah tergabung walaupun MuPDF menaruhnya dalam satu blok."""
    clusters: list[list[dict]] = []
    for g in sorted(segs, key=lambda g: (round(g["origin_y"], 1), g["x0"])):
        best, best_overlap = None, 0.0
        for c in clusters:
            last = c[-1]
            size = max(g["size"], last["size"])
            dy = g["origin_y"] - last["origin_y"]
            limit = 2.0 if g["blk"] == last["blk"] else 1.35
            # Spasi lebar: MuPDF memecah tiap baris menjadi blok sendiri. Baris dengan ukuran huruf sama
            # yang sejajar di tepi kiri, tengah, atau kanan tetap dianggap satu paragraf.
            lined_up = (abs(g["x0"] - last["x0"]) < 2 or abs(g["x1"] - last["x1"]) < 2
                        or abs((g["x0"] + g["x1"]) - (last["x0"] + last["x1"])) < 4)
            if lined_up and abs(g["main_size"] - last["main_size"]) < 0.1:
                limit = max(limit, 2.6)
            if not (0.5 * size < dy <= limit * size):
                continue
            if abs(g["main_size"] - last["main_size"]) > 0.25 * max(g["main_size"], last["main_size"]):
                continue
            if len(c) > 1 and abs(dy - (last["origin_y"] - c[-2]["origin_y"])) > 0.25 * size:
                continue
            overlap = min(g["x1"], last["x1"]) - max(g["x0"], last["x0"])
            if overlap > best_overlap:
                best, best_overlap = c, overlap
        if best is None:
            clusters.append([g])
        else:
            best.append(g)
    # Jarak yang jelas lebih lebar dari spasi baris paragraf itu menandai paragraf lain.
    out = []
    for c in clusters:
        gaps = [c[i + 1]["origin_y"] - c[i]["origin_y"] for i in range(len(c) - 1)]
        if len(gaps) < 2:
            out.append(c)
            continue
        normal = sorted(gaps)[len(gaps) // 2]
        start = 0
        for i, gap in enumerate(gaps):
            if gap > normal + 0.3 * c[i]["size"]:
                out.append(c[start:i + 1])
                start = i + 1
        out.append(c[start:])
    return out


def _decor(page: pymupdf.Page):
    """Ruas garis horizontal (calon garis bawah atau coretan) dan kotak isi (calon stabilo) di
    halaman, masing-masing bersama kotak objek gambar asalnya untuk dihapus saat ditulis ulang."""
    lines, fills = [], []
    try:
        drawings = page.get_drawings()
    except Exception:  # noqa: BLE001
        return lines, fills
    for d in drawings:
        stroke, fill, whole = d.get("color"), d.get("fill"), pymupdf.Rect(d["rect"])
        for it in d["items"]:
            if it[0] == "l":
                p1, p2 = it[1], it[2]
                if abs(p1.y - p2.y) < 0.6 and abs(p2.x - p1.x) > 2:
                    lines.append((min(p1.x, p2.x), max(p1.x, p2.x), (p1.y + p2.y) / 2, whole))
            elif it[0] == "re":
                r = pymupdf.Rect(it[1])
                if r.height <= 2.0 and r.width > 2 and (fill or stroke):
                    lines.append((r.x0, r.x1, (r.y0 + r.y1) / 2, whole))
                elif fill and not stroke and r.width > 2:
                    fills.append((r, fill, whole))
    return lines, fills


def text_blocks(page: pymupdf.Page) -> list[TextBlock]:
    blocks = []
    data = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_TEXT)
    segs = []
    for n, b in enumerate(data.get("blocks", [])):
        if b.get("type") != 0:
            continue
        for l in b.get("lines", []):
            if abs(l["dir"][0] - 1) > 0.01:
                continue
            for g in _line_segments(l):
                g["blk"] = n
                segs.append(g)
    segs = _join_words(segs)
    rules, fills = _decor(page) if segs else ([], [])
    for lines in _cluster(segs):
        bbox = pymupdf.Rect(lines[0]["rect"])
        for g in lines[1:]:
            bbox |= g["rect"]
        pieces = [(sp, t) for g in lines for sp, t in g["spans"] if t.strip()]
        main = max(pieces, key=lambda p: len(p[1]))[0]
        align = 0
        if len(lines) > 1:
            def spread(vals):
                return max(vals) - min(vals)
            # Perataan yang paling konsisten di antara baris-barisnya.
            spreads = [spread([g["x0"] for g in lines]),
                       spread([(g["x0"] + g["x1"]) / 2 for g in lines]),
                       spread([g["x1"] for g in lines])]
            if spreads[0] > 3:
                align = min(range(3), key=lambda i: spreads[i])
        lineheight = None
        if len(lines) > 1:
            # Spasi baris diukur dari pasangan baris yang ukuran hurufnya seragam; satu kata besar
            # membuat jarak barisnya sendiri lebih lebar dan tidak mewakili paragraf.
            pairs = list(zip(lines, lines[1:]))
            even = sorted((b["origin_y"] - a["origin_y"]) / a["size"] for a, b in pairs
                          if abs(a["size"] - a["main_size"]) < 0.1 and abs(b["size"] - a["size"]) < 0.1
                          and abs(b["main_size"] - a["size"]) < 0.1)
            if even:
                lineheight = max(1.0, even[len(even) // 2])
            else:
                lineheight = max(1.0, min((b["origin_y"] - a["origin_y"]) / max(a["size"], b["size"])
                                          for a, b in pairs))
        decor: list = []

        def marks(g, box, size):
            """Garis bawah, coretan, dan stabilo yang menempel pada satu karakter."""
            sx0, cy0, sx1, cy1 = box
            width = max(0.5, sx1 - sx0)
            base = g["origin_y"]
            ul = st = False
            for x0, x1, y, whole in rules:
                if min(x1, sx1) - max(x0, sx0) < 0.5 * width:
                    continue
                if base - 1 <= y <= base + 0.4 * size + 1.5:
                    ul = True
                elif base - 0.6 * size <= y < base - 0.1 * size:
                    st = True
                else:
                    continue
                if whole not in decor:
                    decor.append(whole)
            hl = None
            for r, color, whole in fills:
                tight = 0.6 * size <= r.height <= 1.9 * size and r.width <= (g["x1"] - g["x0"]) + 2 * size
                if tight and r.y0 <= (cy0 + cy1) / 2 <= r.y1 and min(r.x1, sx1) - max(r.x0, sx0) >= 0.5 * width:
                    hl = _hex(color)
                    if whole not in decor:
                        decor.append(whole)
                    break
            return ul, st, hl

        paras = [Para(align, [])]
        para_lines: list[list] = [[]]
        for i, g in enumerate(lines):
            para_lines[-1].append(g)
            pieces = [[sp, t, list(bx)] for (sp, t), bx in zip(g["spans"], g["span_boxes"])]
            lead = len(pieces[0][1]) - len(pieces[0][1].lstrip())
            pieces[0][1], pieces[0][2] = pieces[0][1][lead:], pieces[0][2][lead:]
            trail = len(pieces[-1][1]) - len(pieces[-1][1].rstrip())
            if trail:
                pieces[-1][1], pieces[-1][2] = pieces[-1][1][:-trail], pieces[-1][2][:-trail]
            for sp, t, boxes in pieces:
                base_style = _span_style(sp, False)
                for c, box in zip(t, boxes):
                    if c == "\xa0":
                        # Huruf Windows (misalnya Times New Roman hasil Word) sering memetakan spasi ke
                        # spasi tak terputus. Bila dibiarkan, paragraf hasil edit tidak bisa dibungkus.
                        c = " "
                    ul, strike, hl = marks(g, box, sp["size"] / (0.7 if base_style.script else 1))
                    paras[-1].runs.append((c, replace(base_style, underline=ul, strike=strike, highlight=hl)))
            if i < len(lines) - 1:
                nxt = lines[i + 1]
                # Sambungan lunak hanya bila baris berikutnya mulai di tepi yang sama dan kata
                # pertamanya memang tidak muat di baris ini. Selain itu, ganti baris disengaja.
                starts_at_edge = nxt["x0"] <= g["x0"] + 2 and nxt["x0"] - bbox.x0 < 2
                no_room = g["x1"] + 0.3 * g["size"] + nxt["first_word"] > bbox.x1 - 1
                prose = len(g["text"].split()) >= 4 and not re.search(r"@|https?:|www\.", g["text"])
                if starts_at_edge and no_room and prose:
                    last_t, last_st = paras[-1].runs[-1]
                    paras[-1].runs[-1] = (last_t + " ", last_st)
                else:
                    paras.append(Para(align, []))
                    para_lines.append([])
        for para, pl in zip(paras, para_lines):
            para.runs = merge_runs(para.runs)
            para.align = _para_align(pl, bbox)
        weights = [(p.align, len(p.text)) for p in paras]
        align = max({a for a, _ in weights}, key=lambda a: sum(n for b, n in weights if b == a))
        flags = main.get("flags", 0)
        font = main["font"]
        blocks.append(TextBlock(
            bbox=bbox, text="\n".join(p.text for p in paras), size=main["size"],
            color=_int_rgb(main.get("color", 0)), font=font,
            bold=bool(flags & 16) or "bold" in font.lower(), italic=bool(flags & 2) or "italic" in font.lower()
            or "oblique" in font.lower(), lineheight=lineheight, align=align,
            line_rects=[pymupdf.Rect(g["rect"]) for g in lines],
            baseline=lines[0]["origin_y"] - bbox.y0, decor=decor, paras=paras))
    blocks.sort(key=lambda b: (b.bbox.y0, b.bbox.x0))
    return blocks


def block_at(blocks: list[TextBlock], page_point, tolerance: float = 2) -> Optional[TextBlock]:
    p = pymupdf.Point(page_point)
    for b in blocks:
        r = pymupdf.Rect(b.bbox.x0 - tolerance, b.bbox.y0 - tolerance, b.bbox.x1 + tolerance, b.bbox.y1 + tolerance)
        if p in r:
            return b
    return None


def _builtin_font(name: str) -> str:
    n = name.lower()
    bold = "bold" in n or "black" in n or "heavy" in n
    italic = "italic" in n or "oblique" in n
    if any(k in n for k in ("courier", "mono", "consol")):
        return {(False, False): "cour", (True, False): "cobo", (False, True): "coit", (True, True): "cobi"}[(bold, italic)]
    if any(k in n for k in ("times", "serif", "roman", "georgia", "cambria", "garamond", "book")) and "sans" not in n:
        return {(False, False): "tiro", (True, False): "tibo", (False, True): "tiit", (True, True): "tibi"}[(bold, italic)]
    return {(False, False): "helv", (True, False): "hebo", (False, True): "heit", (True, True): "hebi"}[(bold, italic)]


def font_dirs() -> list[str]:
    if os.name == "nt":
        win = os.environ.get("WINDIR", r"C:\Windows")
        local = os.environ.get("LOCALAPPDATA", "")
        return [os.path.join(win, "Fonts"), os.path.join(local, "Microsoft", "Windows", "Fonts")]
    return ["/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
            os.path.expanduser("~/.local/share/fonts"), "/Library/Fonts", "/System/Library/Fonts"]


STYLE_WORDS = {"bold", "italic", "oblique", "regular", "book", "normal"}
_FONT_INDEX: Optional[dict] = None


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def family_key(pdf_font_name: str) -> str:
    """'ABCDEF+TimesNewRomanPS-BoldMT' -> 'timesnewroman'."""
    name = pdf_font_name.split("+", 1)[-1]
    fam = re.split(r"[-,]", name)[0]
    words = fam.split()
    while len(words) > 1 and words[-1].lower() in STYLE_WORDS:
        words.pop()
    fam = re.sub(r"(PSMT|PS|MT)$", "", "".join(words))
    return _norm(fam)


def _font_cache_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "PrimeDF", "huruf.json")


def font_index() -> dict:
    """Peta (keluarga, tebal, miring) -> berkas huruf terpasang di komputer ini.
    Dibuat sekali lalu disimpan, dan dibuat ulang bila isi folder huruf berubah."""
    global _FONT_INDEX
    if _FONT_INDEX is not None:
        return _FONT_INDEX
    stamp = [[d, os.path.getmtime(d)] for d in font_dirs() if os.path.isdir(d)]
    try:
        with open(_font_cache_path(), encoding="utf-8") as f:
            cached = json.load(f)
        if cached.get("stamp") == stamp:
            _FONT_INDEX = {(k[0], bool(k[1]), bool(k[2])): k[3] for k in cached["fonts"]}
            return _FONT_INDEX
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        pass
    index: dict = {}
    for folder in font_dirs():
        if not os.path.isdir(folder):
            continue
        for root, _dirs, files in os.walk(folder):
            for fn in files:
                if not fn.lower().endswith((".ttf", ".otf", ".ttc")):
                    continue
                path = os.path.join(root, fn)
                try:
                    f = pymupdf.Font(fontfile=path)
                except Exception:  # noqa: BLE001
                    continue
                words = f.name.split()
                while len(words) > 1 and words[-1].lower() in STYLE_WORDS:
                    words.pop()
                key = (_norm("".join(words)), bool(f.is_bold), bool(f.is_italic))
                index.setdefault(key, path)
    _FONT_INDEX = index
    try:
        os.makedirs(os.path.dirname(_font_cache_path()), exist_ok=True)
        with open(_font_cache_path(), "w", encoding="utf-8") as f:
            json.dump({"stamp": stamp, "fonts": [[k[0], k[1], k[2], v] for k, v in index.items()]}, f)
    except OSError:
        pass
    return index


@dataclass
class FontChoice:
    label: str
    builtin: Optional[str] = None
    file: Optional[str] = None
    buffer: Optional[bytes] = None
    tk_family: str = "Arial"
    embedded_new: bool = False


def _covers(font: pymupdf.Font, text: str) -> bool:
    return all(font.has_glyph(ord(c)) for c in set(text) if not c.isspace())


def resolve_font(page: pymupdf.Page, block: TextBlock, text: str) -> FontChoice:
    """Pilih huruf untuk teks hasil edit, dari yang paling mirip dengan aslinya:
    huruf tertanam yang lengkap, lalu huruf yang sama di komputer ini, lalu huruf standar PDF."""
    for f in page.get_fonts(full=True):
        xref, ext, basefont = f[0], f[1], f[3]
        if "+" in basefont or basefont != block.font or ext not in ("ttf", "otf", "cff"):
            continue
        try:
            buf = page.parent.extract_font(xref)[3]
            if buf and _covers(pymupdf.Font(fontbuffer=buf), text):
                return FontChoice(f"{basefont} (tertanam)", buffer=buf, tk_family=_tk_family(basefont))
        except Exception:  # noqa: BLE001
            pass
    fam = family_key(block.font)
    idx = font_index()
    for key in ((fam, block.bold, block.italic), (fam, block.bold, False), (fam, False, False)):
        path = idx.get(key)
        if path:
            try:
                f = pymupdf.Font(fontfile=path)
                if _covers(f, text):
                    return FontChoice(f.name, file=path, tk_family=_tk_family(f.name))
            except Exception:  # noqa: BLE001
                pass
    style = block.font + (" bold" if block.bold else "") + (" italic" if block.italic else "")
    builtin = _builtin_font(style)
    label = {"he": "Helvetica", "ti": "Times", "co": "Courier"}[builtin[:2]]
    return FontChoice(f"{label} (pengganti)", builtin=builtin,
                      tk_family={"Helvetica": "Arial", "Times": "Times New Roman", "Courier": "Courier New"}[label])


def _tk_family(name: str) -> str:
    words = name.split("+", 1)[-1].replace("-", " ").split()
    while len(words) > 1 and words[-1].lower() in STYLE_WORDS | {"mt", "psmt"}:
        words.pop()
    fam = " ".join(words)
    fam = re.sub(r"(PSMT|PS|MT)$", "", fam)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", fam) if " " not in fam else fam


_TK_FAMILY: dict = {}


def tk_family_for(font: str, bold: bool = False, italic: bool = False) -> str:
    """Nama keluarga huruf untuk kotak edit di layar (tampilan saja)."""
    key = (font, bold, italic)
    if key in _TK_FAMILY:
        return _TK_FAMILY[key]
    fam = family_key(font)
    result = None
    for k in ((fam, bold, italic), (fam, False, False)):
        path = font_index().get(k)
        if path:
            try:
                result = _tk_family(pymupdf.Font(fontfile=path).name)
                break
            except Exception:  # noqa: BLE001
                pass
    if result is None:
        b = _builtin_font(font)
        result = {"he": "Arial", "ti": "Times New Roman", "co": "Courier New"}[b[:2]]
    _TK_FAMILY[key] = result
    return result


def tk_font_for(block: TextBlock) -> str:
    return tk_family_for(block.font, block.bold, block.italic)


def _remove_text(page: pymupdf.Page, rects) -> None:
    for r in rects:
        r = pymupdf.Rect(r)
        inset = r.height * 0.15
        page.add_redact_annot(pymupdf.Rect(r.x0, r.y0 + inset, r.x1, r.y1 - inset))
    page.apply_redactions(
        images=getattr(pymupdf, "PDF_REDACT_IMAGE_NONE", 0),
        graphics=getattr(pymupdf, "PDF_REDACT_LINE_ART_NONE", 0),
        text=getattr(pymupdf, "PDF_REDACT_TEXT_REMOVE", 0),
    )


def delete_text_block(page: pymupdf.Page, block: TextBlock) -> None:
    _remove_text(page, block.line_rects)
    if block.decor:
        # Hanya objek yang seluruhnya tertutup kotak ini yang terhapus, jadi garis tabel aman.
        for r in block.decor:
            page.add_redact_annot(pymupdf.Rect(r.x0 - 0.6, r.y0 - 0.6, r.x1 + 0.6, r.y1 + 0.6))
        page.apply_redactions(
            images=getattr(pymupdf, "PDF_REDACT_IMAGE_NONE", 0),
            graphics=getattr(pymupdf, "PDF_REDACT_LINE_ART_REMOVE_IF_COVERED", 1),
            text=getattr(pymupdf, "PDF_REDACT_TEXT_NONE", 1),
        )


GENERIC = {"he": "sans-serif", "ti": "serif", "co": "monospace"}


def plain_paras(text: str, block: TextBlock) -> list:
    """Teks polos menjadi paragraf bergaya utama blok (untuk teks dari luar penyunting)."""
    st = Style(font=block.font, size=round(block.size, 2), bold=block.bold, italic=block.italic,
               color=_hex(block.color))
    align = block.paras[0].align if block.paras else block.align
    return [Para(align, [(line, st)] if line else []) for line in text.split("\n")]


def _font_faces(page: pymupdf.Page, block: TextBlock, paras: list):
    """Pilih berkas huruf untuk setiap kombinasi (huruf, tebal, miring) dan siapkan @font-face."""
    samples: dict = {}
    for p in paras:
        for t, st in p.runs:
            key = (st.font, st.bold, st.italic)
            samples[key] = samples.get(key, "") + t
    arch = pymupdf.Archive()
    faces, mapping, choices = [], {}, {}
    for i, (key, sample) in enumerate(samples.items()):
        alt = replace(block, font=key[0], bold=key[1], italic=key[2])
        ch = resolve_font(page, alt, sample)
        choices[key] = ch
        if ch.builtin:
            mapping[key] = (GENERIC[ch.builtin[:2]], "bold" if key[1] else "normal",
                            "italic" if key[2] else "normal")
        else:
            data = ch.buffer
            if data is None:
                with open(ch.file, "rb") as f:
                    data = f.read()
            arch.add(data, f"f{i}.ttf")
            faces.append(f"@font-face {{font-family: pf{i}; src: url(f{i}.ttf);}}")
            mapping[key] = (f"pf{i}", "normal", "normal")
    return arch, " ".join(faces), mapping, choices


def _html(paras: list, mapping: dict, block: TextBlock) -> str:
    lh = block.lineheight or 1.2
    out = [f'<div style="line-height:{lh:.4f}">']
    for p in paras:
        align = ("left", "center", "right", "justify")[p.align]
        if not p.text:
            size = p.runs[0][1].size if p.runs else block.size
            out.append(f'<p style="text-align:{align};font-size:{size:g}pt">&#160;</p>')
            continue
        out.append(f'<p style="text-align:{align}">')
        for t, st in p.runs:
            fam, weight, slant = mapping[(st.font, st.bold, st.italic)]
            css = [f"font-family:{fam}", f"font-weight:{weight}", f"font-style:{slant}", f"color:{st.color}"]
            deco = [name for name, on in (("underline", st.underline), ("line-through", st.strike)) if on]
            if deco:
                css.append("text-decoration:" + " ".join(deco))
            if st.highlight:
                css.append(f"background-color:{st.highlight}")
            if st.script:
                tag = "sup" if st.script > 0 else "sub"
                span = f'<span style="{";".join(css)}">{html.escape(t)}</span>'
                out.append(f'<{tag} style="font-size:{st.size * 0.7:g}pt">{span}</{tag}>')
            else:
                css.append(f"font-size:{st.size:g}pt")
                out.append(f'<span style="{";".join(css)}">{html.escape(t)}</span>')
        out.append("</p>")
    out.append("</div>")
    return "".join(out)


def _measure_html(width: float, text: str, css: str, arch) -> tuple[float, float]:
    """Tata letak percobaan: posisi garis dasar baris pertama dari tepi atas, dan tinggi terpakai."""
    scratch = pymupdf.open()
    try:
        p = scratch.new_page(width=width + 20, height=14400)
        spare, _ = p.insert_htmlbox(pymupdf.Rect(0, 0, width, 14000), text, css=css, archive=arch, scale_low=1)
        first = None
        for b in p.get_text("dict")["blocks"]:
            for line in b.get("lines", []):
                ys = [sp["origin"][1] for sp in line["spans"] if sp["text"].strip()]
                if ys:
                    first = max(ys)
                    break
            if first is not None:
                break
        return (first or 0.0), (14000 - spare if spare >= 0 else 14000)
    finally:
        scratch.close()


def write_rich_block(page: pymupdf.Page, rect, paras: list, block: TextBlock) -> FontChoice:
    """Tulis paragraf bergaya di posisi blok. Garis dasar baris pertama, jarak baris, dan lebar
    blok mengikuti aslinya; huruf, ukuran, tebal, miring, warna, garis bawah, coret, stabilo,
    superskrip, dan subskrip mengikuti setiap potongan teks."""
    arch, faces, mapping, choices = _font_faces(page, block, paras)
    css = faces + " body{margin:0} p{margin:0;white-space:pre-wrap}"
    text = _html(paras, mapping, block)
    r = pymupdf.Rect(rect)
    aligns = [p.align for p in paras if p.text] or [block.align]
    align = max(set(aligns), key=aligns.count)
    # Sedikit kelonggaran lebar agar teks yang sama tidak terbungkus ulang; titik tengah
    # dan tepi kanan tetap di tempat untuk teks rata tengah dan rata kanan.
    pad = max(2.0, r.width * 0.03)
    if align == 1:
        r.x0, r.x1 = r.x0 - pad / 2, r.x1 + pad / 2
    elif align == 2:
        r.x0 -= pad
    elif align == 0:
        r.x1 += pad
    first, used = _measure_html(r.width, text, css, arch)
    top = r.y0 + (block.baseline - first if block.baseline > 0 else 0)
    box = pymupdf.Rect(r.x0, top, r.x1, top + used + 2)
    for _ in range(20):
        spare, _scale = page.insert_htmlbox(box, text, css=css, archive=arch, scale_low=1)
        if spare >= 0:
            break
        box.y1 += block.size * 2
    else:
        raise ValueError("Teks terlalu panjang untuk ditempatkan di halaman.")
    main = choices.get((block.font, block.bold, block.italic)) or next(iter(choices.values()))
    # Mesin HTML menanam huruf secara utuh; berkas dirampingkan lagi saat disimpan.
    main.embedded_new = True
    return main


def default_font() -> str:
    """Huruf untuk teks baru: Arial bila terpasang (selalu ada di Windows), selain itu Helvetica."""
    for name in ("Arial", "Liberation Sans", "Helvetica"):
        if (family_key(name), False, False) in font_index():
            return name
    return "Helvetica"


def new_text_block(page: pymupdf.Page, display_point, size: float = 12, color: str = "#000000",
                   font: Optional[str] = None) -> TextBlock:
    """Blok kosong untuk "Tambah teks". Lebarnya dari titik klik sampai dekat tepi kanan halaman
    (paling lebar 360 poin), sehingga teks panjang terbungkus seperti paragraf biasa."""
    pt = pymupdf.Point(display_point)
    right = min(page.rect.x1 - 24, pt.x + 360)
    if right - pt.x < 80:
        right = min(page.rect.x1, pt.x + 80)
    disp = pymupdf.Rect(pt.x, pt.y, right, pt.y + size * 1.3)
    return TextBlock(bbox=to_page_rect(page, disp), text="", size=float(size), color=_rgb(color), font=font or default_font(),
                     bold=False, italic=False, lineheight=1.2, align=0, line_rects=[])


def insert_text_block(page: pymupdf.Page, block: TextBlock, paras: list) -> Optional[FontChoice]:
    """Tulis blok baru dari "Tambah teks". Teks ditulis tegak menurut tampilan, juga di halaman yang
    diputar, dan tidak ada isi halaman yang dihapus."""
    if not any(p.text.strip() for p in paras):
        return None
    while paras and not paras[-1].text.strip():
        paras = paras[:-1]
    arch, faces, mapping, choices = _font_faces(page, block, paras)
    css = faces + " body{margin:0} p{margin:0;white-space:pre-wrap}"
    text = _html(paras, mapping, block)
    disp = to_display_rect(page, block.bbox)
    _first, used = _measure_html(disp.width, text, css, arch)
    box = pymupdf.Rect(disp.x0, disp.y0, disp.x1 + 2, disp.y0 + used + 2)
    for _ in range(20):
        spare, _scale = page.insert_htmlbox(to_page_rect(page, box), text, css=css, archive=arch, scale_low=1,
                                            rotate=page.rotation)
        if spare >= 0:
            break
        box.y1 += block.size * 2
    else:
        raise ValueError("Teks terlalu panjang untuk ditempatkan di halaman.")
    main = choices.get((block.font, block.bold, block.italic)) or next(iter(choices.values()))
    main.embedded_new = True
    return main


def replace_text_block(page: pymupdf.Page, block: TextBlock, new_text: Optional[str] = None,
                       new_display_rect=None, paras: Optional[list] = None) -> Optional[FontChoice]:
    """Ganti isi blok (atau pindahkan blok bila new_display_rect diberikan). Tanpa paras, paragraf
    yang tidak berubah tetap memakai gaya per potongannya, sedangkan paragraf yang berubah memakai
    gaya utama blok."""
    target = block.bbox if new_display_rect is None else to_page_rect(page, new_display_rect)
    if paras is None:
        if new_text is None or new_text == block.text:
            paras = block.paras
        else:
            lines = new_text.split("\n")
            same_count = len(lines) == len(block.paras)
            paras = []
            for i, line in enumerate(lines):
                orig = block.paras[i] if same_count else None
                if orig is not None and orig.text == line:
                    paras.append(orig)
                elif orig is not None and orig.runs:
                    # Baris yang berubah mengikuti gaya dominan baris aslinya di posisi yang sama.
                    st = max(orig.runs, key=lambda r: len(r[0]))[1]
                    paras.append(Para(orig.align, [(line, st)] if line else []))
                else:
                    paras.append(plain_paras(line, block)[0])
    dx, dy = target.x0 - block.bbox.x0, target.y0 - block.bbox.y0
    # Redaksi ikut membuang tautan di area itu, jadi tautan dicatat lalu dipasang lagi.
    links = []
    for link in page.get_links():
        r = pymupdf.Rect(link["from"])
        if (r.tl + r.br) / 2 in block.bbox:
            link = {k: v for k, v in link.items() if k not in ("xref", "id", "zoom")}
            link["from"] = pymupdf.Rect(r.x0 + dx, r.y0 + dy, r.x1 + dx, r.y1 + dy)
            links.append(link)
    delete_text_block(page, block)
    if not any(p.text.strip() for p in paras):
        return None
    choice = write_rich_block(page, target, paras, block)
    for link in links:
        page.insert_link(link)
    return choice


@dataclass
class ImageItem:
    xref: int
    bbox: pymupdf.Rect
    count: int


def image_items(page: pymupdf.Page) -> list[ImageItem]:
    """Gambar yang ditempatkan langsung di halaman ini (bukan di dalam objek bertingkat)."""
    direct = {img[0] for img in page.get_images(full=True) if img[9] == 0}
    infos = [i for i in page.get_image_info(xrefs=True) if i.get("xref", 0) > 0]
    counts: dict[int, int] = {}
    for i in infos:
        counts[i["xref"]] = counts.get(i["xref"], 0) + 1
    items = []
    for i in infos:
        if i["xref"] in direct:
            r = pymupdf.Rect(i["bbox"]) & page.mediabox
            if not r.is_empty:
                items.append(ImageItem(i["xref"], r, counts[i["xref"]]))
    return items


def image_at(items: list[ImageItem], page_point) -> Optional[ImageItem]:
    p = pymupdf.Point(page_point)
    hits = [it for it in items if p in it.bbox]
    return min(hits, key=lambda it: it.bbox.get_area()) if hits else None


def remove_image(page: pymupdf.Page, xref: int) -> pymupdf.Page:
    """Hapus gambar dari halaman ini saja; halaman lain yang memakai gambar yang sama tidak terpengaruh.
    Mengembalikan objek halaman yang sudah dimuat ulang; objek lama tidak lagi akurat."""
    names = [img[7] for img in page.get_images(full=True) if img[0] == xref and img[9] == 0]
    if not names:
        raise ValueError("Gambar ini berada di dalam objek bertingkat. Gunakan \"Hapus isi area\".")
    page.clean_contents()
    doc = page.parent
    for cx in page.get_contents():
        data = doc.xref_stream(cx)
        new = data
        for nm in names:
            new = re.sub(rb"/" + re.escape(nm.encode()) + rb"\s+Do\b", b"", new)
        if new != data:
            doc.update_stream(cx, new)
    return doc.reload_page(page)


def image_bytes(doc: pymupdf.Document, xref: int) -> tuple[bytes, str]:
    info = doc.extract_image(xref)
    if info.get("smask"):
        base = pymupdf.Pixmap(doc, xref)
        mask = pymupdf.Pixmap(doc, info["smask"])
        if base.alpha:
            base = pymupdf.Pixmap(base, 0)
        pix = pymupdf.Pixmap(base, mask)
        return pix.tobytes("png"), "png"
    return info["image"], info.get("ext", "png")


def move_image(page: pymupdf.Page, item: ImageItem, new_display_rect) -> pymupdf.Page:
    """Pindahkan atau ubah ukuran gambar. Mengembalikan halaman yang sudah dimuat ulang."""
    data, _ext = image_bytes(page.parent, item.xref)
    target = to_page_rect(page, new_display_rect)
    page = remove_image(page, item.xref)
    page.insert_image(target, stream=data, keep_proportion=False, rotate=(-page.rotation) % 360)
    return page


def replace_image(page: pymupdf.Page, item: ImageItem, image_path: str) -> pymupdf.Page:
    page = remove_image(page, item.xref)
    page.insert_image(item.bbox, filename=image_path, keep_proportion=True, rotate=(-page.rotation) % 360)
    return page


def save_image(doc: pymupdf.Document, xref: int, out_base: str) -> str:
    data, ext = image_bytes(doc, xref)
    ext = {"jpx": "jp2"}.get(ext, ext)
    path = out_base if out_base.lower().endswith("." + ext) else os.path.splitext(out_base)[0] + "." + ext
    with open(path, "wb") as f:
        f.write(data)
    return path


def clear_area(page: pymupdf.Page, display_rect) -> None:
    """Hapus isi sebuah area: teks, bagian gambar, dan garis yang seluruhnya berada di dalamnya.
    Tanpa kotak hitam; areanya menjadi kosong."""
    core.redact_rects(page, [to_page_rect(page, display_rect)], fill=False)


def page_words(page: pymupdf.Page) -> list:
    return page.get_text("words")


def words_between(page: pymupdf.Page, p1, p2, words: Optional[list] = None) -> list:
    """Kata-kata dari titik awal sampai titik akhir mengikuti urutan baca (seleksi teks)."""
    words = words if words is not None else page_words(page)
    if not words:
        return []

    def nearest(pt):
        pt = pymupdf.Point(pt)
        best, best_d = 0, float("inf")
        for i, w in enumerate(words):
            r = pymupdf.Rect(w[:4])
            dx = max(r.x0 - pt.x, 0, pt.x - r.x1)
            dy = max(r.y0 - pt.y, 0, pt.y - r.y1)
            d = dx * dx + dy * dy * 4
            if d < best_d:
                best, best_d = i, d
        return best
    a, b = sorted((nearest(p1), nearest(p2)))
    return words[a:b + 1]


def words_text(words: list) -> str:
    out, last = [], None
    for w in words:
        key = (w[5], w[6])
        if last is not None:
            out.append("\n" if key != last else " ")
        out.append(w[4].replace("\xa0", " "))
        last = key
    return "".join(out)


def search(doc: pymupdf.Document, needle: str) -> list[tuple[int, pymupdf.Rect]]:
    hits = []
    if not needle.strip():
        return hits
    for pno in range(doc.page_count):
        for r in doc[pno].search_for(needle):
            hits.append((pno, pymupdf.Rect(r)))
    return hits


def rotate_pages(doc: pymupdf.Document, pnos, deg: int) -> None:
    for pno in pnos:
        page = doc[pno]
        page.set_rotation((page.rotation + deg) % 360)


def delete_pages(doc: pymupdf.Document, pnos) -> None:
    pnos = sorted(set(pnos))
    if len(pnos) >= doc.page_count:
        raise ValueError("Dokumen harus menyisakan minimal satu halaman.")
    doc.delete_pages(pnos)


def insert_pdf(doc: pymupdf.Document, path: str, at: int, password: Optional[str] = None) -> int:
    src = core.open_pdf(path, password)
    try:
        doc.insert_pdf(src, start_at=at)
        return src.page_count
    finally:
        src.close()


def insert_blank(doc: pymupdf.Document, at: int, like: Optional[int] = None) -> None:
    ref = doc[like if like is not None else max(0, min(at, doc.page_count - 1))].rect
    doc.new_page(pno=at, width=ref.width, height=ref.height)


def move_page(doc: pymupdf.Document, pno: int, to: int) -> None:
    """Pindahkan halaman pno sehingga menempati posisi `to` (indeks mulai 0)."""
    if pno == to:
        return
    target = to if to < pno else to + 1  # PyMuPDF menyisipkan sebelum nomor tujuan
    # Ke posisi terakhir harus -1; nomor sama dengan jumlah halaman ditolak PyMuPDF.
    doc.move_page(pno, -1 if target >= doc.page_count else target)


def extract_pages(doc: pymupdf.Document, pnos, out_path: str) -> int:
    new = pymupdf.open()
    try:
        for pno in pnos:
            new.insert_pdf(doc, from_page=pno, to_page=pno)
        core.save_pdf(new, out_path)
        return new.page_count
    finally:
        new.close()


def clean_metadata(doc: pymupdf.Document) -> None:
    doc.set_metadata({})
    doc.del_xml_metadata()


MIN_CROP = 36  # sisi terkecil hasil potong, dalam poin (sekitar 1,3 cm)


def crop_pages(doc: pymupdf.Document, pages: list[int], display_rect) -> int:
    """Potong halaman ke kotak yang ditarik di tampilan. Kotak yang sama dipakai untuk setiap halaman
    dan dipangkas ke batas halaman itu. Halaman yang hasilnya terlalu kecil dilewati."""
    done = 0
    for pno in pages:
        page = doc[pno]
        r = pymupdf.Rect(display_rect) & page.rect
        if r.is_empty or r.width < MIN_CROP or r.height < MIN_CROP:
            continue
        pr = to_page_rect(page, r)
        # set_cropbox memakai koordinat mediabox, sedangkan koordinat halaman dihitung dari pojok cropbox.
        tl = page.cropbox.tl
        page.set_cropbox(pymupdf.Rect(pr.x0 + tl.x, pr.y0 + tl.y, pr.x1 + tl.x, pr.y1 + tl.y) & page.mediabox)
        done += 1
    return done


def is_cropped(page: pymupdf.Page) -> bool:
    c, m = page.cropbox, page.mediabox
    return max(abs(c.x0 - m.x0), abs(c.y0 - m.y0), abs(c.x1 - m.x1), abs(c.y1 - m.y1)) > 0.5


def uncrop_pages(doc: pymupdf.Document, pages: list[int]) -> int:
    done = 0
    for pno in pages:
        page = doc[pno]
        if is_cropped(page):
            page.set_cropbox(page.mediabox)
            done += 1
    return done
