"""
Operasi penyuntingan untuk penampil PrimeDF.

Koordinat "tampilan" adalah koordinat halaman sebagaimana terlihat di layar
(sesudah rotasi halaman diterapkan). Koordinat "halaman" adalah koordinat PDF
tanpa rotasi, yang dipakai oleh PyMuPDF untuk anotasi, teks, dan gambar.
Semua operasi berjalan lokal; tidak ada akses jaringan.
"""

from __future__ import annotations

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
        self.doc = doc
        old.close()

    @contextmanager
    def op(self, name: str):
        """Bungkus satu langkah edit agar bisa diurungkan sebagai satu kesatuan.
        Bila langkahnya gagal di tengah jalan, dokumen dikembalikan seperti semula."""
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
             remove_password: bool = False) -> str:
        """Simpan lewat berkas sementara, lalu tukar. Password asli dipertahankan
        kecuali diminta dihapus atau diganti; dua varian itu menghasilkan salinan,
        sehingga dokumen yang terbuka tetap merujuk ke berkas semula."""
        if not (path or self.path):
            raise ValueError("Dokumen belum punya nama berkas.")
        copy_only = bool(user_pw or remove_password)
        target = os.path.abspath(path or self.path)
        kwargs = dict(garbage=3, deflate=True, clean=True, use_objstms=1)
        if user_pw:
            kwargs.update(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=user_pw, owner_pw=user_pw,
                          permissions=-1)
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
    m = re.search(r"([\d.]+)\s+Tf", annot.info.get("da", "") or "")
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


def whiteout(page: pymupdf.Page, display_rect) -> None:
    """Menutup area dengan kotak putih. Ini bukan redaksi: isi di bawahnya tetap ada di berkas."""
    page.draw_rect(to_page_rect(page, display_rect), color=None, fill=(1, 1, 1), overlay=True)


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


def add_markup(page: pymupdf.Page, kind: str, word_rects: list, color=None) -> Optional[pymupdf.Annot]:
    rects = [pymupdf.Rect(r) for r in word_rects]
    if not rects:
        return None
    fn = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
          "strikeout": page.add_strikeout_annot}[kind]
    annot = fn(rects)
    if color is not None or kind == "highlight":
        annot.set_colors(stroke=_rgb(color) if color is not None else HIGHLIGHT_YELLOW)
    annot.update()
    return annot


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
    return {
        "FreeText": "kotak teks", "Text": "catatan", "Square": "kotak", "Circle": "elips",
        "Line": "garis", "Ink": "coretan pena", "Highlight": "stabilo", "Underline": "garis bawah",
        "StrikeOut": "coretan teks", "Stamp": "stempel",
    }.get(annot.type[1], annot.type[1])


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
    underlines: list = field(default_factory=list)  # (rect, warna, tebal, jarak dari garis dasar, baris, teks)
    line_styles: list = field(default_factory=list)  # (huruf, tebal, miring, warna) per baris keras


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
                cur = {"chars": [], "boxes": [], "spans": [], "origin_y": sp["origin"][1],
                       "y0": sp["bbox"][1], "y1": sp["bbox"][3], "x0": x0, "x1": x1}
            if not cur["spans"] or cur["spans"][-1][0] is not sp:
                cur["spans"].append([sp, ""])
            cur["spans"][-1][1] += ch["c"]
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
            boxes = g["boxes"]
            end = next((i for i, b in enumerate(boxes) if b[0]), len(boxes))
            g["first_word"] = boxes[end - 1][2] - boxes[0][1] if end else 0
            out.append(g)
    return out


def _seg_style(g: dict) -> tuple:
    sp = max(((sp, t) for sp, t in g["spans"] if t.strip()), key=lambda p: len(p[1]))[0]
    font, flags = sp["font"], sp.get("flags", 0)
    return (font, bool(flags & 16) or "bold" in font.lower(),
            bool(flags & 2) or "italic" in font.lower() or "oblique" in font.lower(), _int_rgb(sp.get("color", 0)))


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
            if not (0.5 * size < dy <= limit * size):
                continue
            if abs(g["size"] - last["size"]) > 0.25 * size:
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


def _underlines(page: pymupdf.Page) -> list[tuple]:
    """Garis tipis horizontal di halaman, kandidat garis bawah tautan atau teks."""
    found = []
    try:
        drawings = page.get_drawings()
    except Exception:
        return found
    for d in drawings:
        r = pymupdf.Rect(d["rect"])
        if r.width > 3 and r.height <= 2.0:
            color = d.get("color") or d.get("fill") or (0, 0, 0)
            found.append((r, tuple(color), max(r.height, d.get("width") or 0.5)))
    return found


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
    rules = _underlines(page) if segs else []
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
        parts, styles = [], [_seg_style(lines[0])]
        for i, g in enumerate(lines):
            parts.append(g["text"])
            if i < len(lines) - 1:
                nxt = lines[i + 1]
                # Sambungan lunak hanya bila baris berikutnya mulai di tepi yang sama dan kata
                # pertamanya memang tidak muat di baris ini. Selain itu, ganti baris disengaja.
                starts_at_edge = (abs(nxt["x0"] - bbox.x0) < 2 if align == 0 else
                                  abs(nxt["x1"] - bbox.x1) < 2 if align == 2 else False)
                no_room = g["x1"] + 0.3 * g["size"] + nxt["first_word"] > bbox.x1 - 1
                prose = len(g["text"].split()) >= 4 and not re.search(r"@|https?:|www\.", g["text"])
                parts.append(" " if starts_at_edge and no_room and prose else "\n")
                if parts[-1] == "\n":
                    styles.append(_seg_style(nxt))
        lineheight = None
        if len(lines) > 1:
            gaps = sorted(lines[i + 1]["origin_y"] - lines[i]["origin_y"] for i in range(len(lines) - 1))
            lineheight = max(1.0, gaps[len(gaps) // 2] / main["size"])
        under = []
        for idx, g in enumerate(lines):
            for r, color, width in rules:
                near = g["origin_y"] - 1 <= r.y0 and r.y1 <= g["origin_y"] + 0.4 * g["size"] + 1.5
                cover = min(r.x1, g["x1"]) - max(r.x0, g["x0"])
                if near and cover >= 0.8 * r.width and cover >= 0.6 * (g["x1"] - g["x0"]):
                    under.append((r, color, width, r.y0 - g["origin_y"], idx, g["text"]))
        flags = main.get("flags", 0)
        font = main["font"]
        blocks.append(TextBlock(
            bbox=bbox, text="".join(parts), size=main["size"], color=_int_rgb(main.get("color", 0)), font=font,
            bold=bool(flags & 16) or "bold" in font.lower(), italic=bool(flags & 2) or "italic" in font.lower()
            or "oblique" in font.lower(), lineheight=lineheight, align=align,
            line_rects=[pymupdf.Rect(g["rect"]) for g in lines],
            baseline=lines[0]["origin_y"] - bbox.y0, underlines=under, line_styles=styles))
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


def tk_font_for(block: TextBlock) -> str:
    """Nama keluarga huruf untuk kotak edit di layar (tampilan saja)."""
    fam = family_key(block.font)
    for key in ((fam, block.bold, block.italic), (fam, False, False)):
        path = font_index().get(key)
        if path:
            try:
                return _tk_family(pymupdf.Font(fontfile=path).name)
            except Exception:  # noqa: BLE001
                pass
    b = _builtin_font(block.font)
    return {"he": "Arial", "ti": "Times New Roman", "co": "Courier New"}[b[:2]]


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
    if block.underlines:
        # Hanya garis yang seluruhnya tertutup kotak ini yang terhapus, jadi garis tabel aman.
        for r, *_ in block.underlines:
            page.add_redact_annot(pymupdf.Rect(r.x0 - 0.5, r.y0 - 0.5, r.x1 + 0.5, r.y1 + 0.5))
        page.apply_redactions(
            images=getattr(pymupdf, "PDF_REDACT_IMAGE_NONE", 0),
            graphics=getattr(pymupdf, "PDF_REDACT_LINE_ART_REMOVE_IF_COVERED", 1),
            text=getattr(pymupdf, "PDF_REDACT_TEXT_NONE", 1),
        )


def write_text_block(page: pymupdf.Page, rect, text: str, block: TextBlock) -> FontChoice:
    choice = resolve_font(page, block, text)
    kw = dict(fontsize=block.size, color=block.color, align=block.align)
    if choice.builtin:
        kw["fontname"] = choice.builtin
    else:
        alias = "PrimeF" + str(abs(hash(choice.file or choice.label)) % 100000)
        page.insert_font(fontname=alias, fontfile=choice.file, fontbuffer=choice.buffer)
        kw["fontname"] = alias
    r = pymupdf.Rect(rect)
    # insert_textbox mengatur baris memakai metrik huruf, jadi posisi baris pertama
    # dan jarak antarbaris diukur dulu lalu disesuaikan dengan blok aslinya.
    first, gap1 = _measure(choice, kw)
    if block.lineheight and gap1 > 0:
        kw["lineheight"] = block.lineheight * block.size / gap1
    if block.baseline > 0:
        r.y0 += block.baseline - first
    # Sedikit kelonggaran lebar agar teks yang sama tidak terbungkus ulang; titik tengah
    # dan tepi kanan tetap di tempat untuk teks rata tengah dan rata kanan.
    pad = max(2.0, r.width * 0.03)
    if block.align == 1:
        r.x0 -= pad / 2
        r.x1 += pad / 2
    elif block.align == 2:
        r.x0 -= pad
    else:
        r.x1 += pad
    r.y1 = max(r.y1, r.y0 + block.size * 1.6)
    for _ in range(60):
        probe = _fits(page, choice, r, text, kw)
        if probe is not None:
            hard = text.split("\n")
            mixed = len(set(block.line_styles)) > 1 and len(block.line_styles) == len(hard)
            if mixed:
                _write_lines(page, block, probe, hard, kw, choice)
            else:
                page.insert_textbox(r, text, **kw)
            for (x0, x1, base, _), mark in zip(probe, _underlined(block, [t for *_, t in probe])):
                if mark:
                    _, color, width, offset, *_ = mark
                    y = base + offset + width / 2
                    page.draw_line((x0, y), (x1, y), color=color, width=width)
            if not choice.builtin:
                choice.embedded_new = True
            return choice
        r.y1 += block.size
    raise ValueError("Teks terlalu panjang untuk ditempatkan di halaman.")


def _write_lines(page: pymupdf.Page, block: TextBlock, probe: list, hard: list[str], kw: dict,
                 main: FontChoice) -> None:
    """Tulis baris demi baris agar tiap baris keras mempertahankan warna dan hurufnya sendiri,
    misalnya surel biru di atas nama hitam tebal."""
    fonts: dict = {}
    idx, acc = 0, ""
    for x0, x1, base, line in probe:
        while idx < len(hard) - 1 and not hard[idx].strip():
            idx += 1
        style = block.line_styles[idx]
        if style not in fonts:
            alt = replace(block, font=style[0], bold=style[1], italic=style[2], color=style[3])
            ch = resolve_font(page, alt, hard[idx])
            name = ch.builtin
            if not name:
                name = "PrimeF" + str(abs(hash(ch.file or ch.label)) % 100000)
                page.insert_font(fontname=name, fontfile=ch.file, fontbuffer=ch.buffer)
                main.embedded_new = True
                f = pymupdf.Font(fontfile=ch.file, fontbuffer=ch.buffer)
            else:
                f = pymupdf.Font(name)
            fonts[style] = (name, f)
        name, f = fonts[style]
        w = f.text_length(line, fontsize=kw["fontsize"])
        x = x0 if block.align == 0 else (x0 + x1 - w) / 2 if block.align == 1 else x1 - w
        page.insert_text((x, base), line, fontname=name, fontsize=kw["fontsize"], color=style[3])
        acc = (acc + " " + line).strip()
        if len(acc.split()) >= len(hard[idx].split()) and idx < len(hard) - 1:
            idx, acc = idx + 1, ""


def _underlined(block: TextBlock, new_lines: list[str]) -> list:
    """Garis bawah asli untuk tiap baris hasil tulis ulang, atau None bila baris itu polos."""
    if not block.underlines:
        return [None] * len(new_lines)
    by_index = {u[4]: u for u in block.underlines}
    if len(by_index) == len(block.line_rects):
        return [block.underlines[0]] * len(new_lines)
    if len(new_lines) == len(block.line_rects):
        return [by_index.get(i) for i in range(len(new_lines))]
    by_text = {u[5]: u for u in block.underlines}
    return [by_text.get(t) for t in new_lines]


def _fits(page: pymupdf.Page, choice: FontChoice, rect, text: str, kw: dict):
    """Tata letak percobaan di halaman kosong seukuran halaman asli. Mengembalikan posisi
    setiap baris (x0, x1, garis dasar) bila teks muat, atau None bila tidak."""
    scratch = pymupdf.open()
    try:
        box = page.cropbox
        p = scratch.new_page(width=max(box.width, rect.x1 + 10), height=max(box.height, rect.y1 + 10))
        if not choice.builtin:
            p.insert_font(fontname=kw["fontname"], fontfile=choice.file, fontbuffer=choice.buffer)
        if p.insert_textbox(rect, text, **kw) < 0:
            return None
        lines = []
        for b in p.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                spans = [sp for sp in l["spans"] if sp["text"].strip()]
                if spans:
                    lines.append((min(sp["bbox"][0] for sp in spans), max(sp["bbox"][2] for sp in spans),
                                  spans[0]["origin"][1], "".join(sp["text"] for sp in l["spans"]).strip()))
        return lines
    finally:
        scratch.close()


def _measure(choice: FontChoice, kw: dict) -> tuple[float, float]:
    """Ukur pada halaman percobaan: posisi garis dasar baris pertama dari tepi atas kotak,
    dan jarak antarbaris bila lineheight=1. Keduanya bergantung pada metrik huruf."""
    scratch = pymupdf.open()
    try:
        p = scratch.new_page(width=3000, height=3000)
        if not choice.builtin:
            p.insert_font(fontname=kw["fontname"], fontfile=choice.file, fontbuffer=choice.buffer)
        probe = {k: v for k, v in kw.items() if k in ("fontname", "fontsize")}
        p.insert_textbox(pymupdf.Rect(0, 0, 2900, 2900), "Xg\nXg", lineheight=1.0, **probe)
        ys = [l["spans"][0]["origin"][1] for b in p.get_text("dict")["blocks"] for l in b.get("lines", [])]
        if len(ys) >= 2:
            return ys[0], ys[1] - ys[0]
    finally:
        scratch.close()
    size = kw.get("fontsize", 11)
    return size, size * 1.15


def replace_text_block(page: pymupdf.Page, block: TextBlock, new_text: str,
                       new_display_rect=None) -> Optional[FontChoice]:
    """Ganti isi blok (atau pindahkan blok bila new_display_rect diberikan).
    Teks dibungkus ulang mengikuti lebar blok, ukuran, warna, dan perataan aslinya."""
    target = block.bbox if new_display_rect is None else to_page_rect(page, new_display_rect)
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
    if not new_text.strip():
        return None
    choice = write_text_block(page, target, new_text, block)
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
        out.append(w[4])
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
    doc.move_page(pno, to if to < pno else to + 1)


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
