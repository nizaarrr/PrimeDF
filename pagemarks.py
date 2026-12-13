"""Header, footer, nomor halaman, nomor Bates, dan watermark.

Setiap tambahan dibungkus sebagai artefak Pagination bertanda /PrimeDFMark, sehingga bisa
dihapus lagi kapan saja, termasuk setelah isi halaman ditulis ulang oleh redaksi atau edit teks."""
from __future__ import annotations

import base64
import datetime as dt
import io
import re
from dataclasses import dataclass, field
from typing import Optional

import pymupdf
from PIL import Image

MM = 72 / 25.4
SLOTS = ("tl", "tc", "tr", "bl", "bc", "br")
FONTS = {"Helvetica": "helv", "Helvetica tebal": "hebo", "Times": "tiro", "Times tebal": "tibo",
         "Courier": "cour", "Courier tebal": "cobo"}
TOKENS = (("Nomor halaman", "{halaman}"), ("Jumlah halaman", "{jumlah}"), ("Tanggal", "{tanggal}"),
          ("Nama berkas", "{berkas}"), ("Nomor Bates", "{bates}"))
_MARK = re.compile(rb"/Artifact\s*<<(?P<d>(?:(?!>>).)*?/PrimeDFMark\s+true(?:(?!>>).)*?)>>\s*BDC", re.S)


def _rgb(hexcolor: str) -> tuple:
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


@dataclass
class HFSpec:
    texts: dict = field(default_factory=dict)  # slot -> templat, misalnya {"bc": "Halaman {halaman} dari {jumlah}"}
    font: str = "helv"
    size: float = 9
    color: str = "#000000"
    margin_top_mm: float = 12
    margin_bottom_mm: float = 10
    margin_side_mm: float = 15
    start: int = 1
    bates_prefix: str = ""
    bates_start: int = 1
    bates_digits: int = 6
    pages: Optional[list] = None


@dataclass
class WMSpec:
    text: str = "RAHASIA"
    font: str = "hebo"
    size: float = 0  # 0 = otomatis mengikuti ukuran halaman
    color: str = "#C00000"
    opacity: float = 0.25
    angle: float = 45
    behind: bool = False
    image_path: Optional[str] = None
    image_scale: float = 0.5
    pages: Optional[list] = None


def fill_tokens(template: str, number: int, total: int, filename: str, bates: str, date: str) -> str:
    return (template.replace("{halaman}", str(number)).replace("{jumlah}", str(total))
            .replace("{tanggal}", date).replace("{berkas}", filename).replace("{bates}", bates))


def _wrap(page: pymupdf.Page, before: list, subtype: str) -> None:
    """Bungkus aliran isi yang baru ditambahkan sebagai artefak bertanda PrimeDF."""
    doc = page.parent
    for xref in page.get_contents():
        if xref in before:
            continue
        data = doc.xref_stream(xref)
        if b"BT" in data or b" Do" in data:
            head = b"/Artifact <</Type /Pagination /Subtype /%s /PrimeDFMark true>> BDC\n" % subtype.encode()
            doc.update_stream(xref, head + data + b"\nEMC\n")


def _end_of_marked(data: bytes, i: int) -> int:
    """Posisi sesudah EMC pasangan, dengan melewati isi string agar kata 'EMC' di dalam teks
    tidak dianggap operator."""
    depth, n = 1, len(data)
    while i < n:
        c = data[i:i + 1]
        if c == b"(":
            level, i = 1, i + 1
            while i < n and level:
                ch = data[i:i + 1]
                if ch == b"\\":
                    i += 2
                    continue
                level += 1 if ch == b"(" else -1 if ch == b")" else 0
                i += 1
            continue
        if c == b"<" and data[i + 1:i + 2] != b"<":
            j = data.find(b">", i)
            i = n if j < 0 else j + 1
            continue
        if c == b"%":
            j = data.find(b"\n", i)
            i = n if j < 0 else j + 1
            continue
        if c.isalpha():
            j = i
            while j < n and (data[j:j + 1].isalpha() or data[j:j + 1] in b"*'\""):
                j += 1
            tok = data[i:j]
            if tok in (b"BDC", b"BMC"):
                depth += 1
            elif tok == b"EMC":
                depth -= 1
                if depth == 0:
                    return j
            i = j
            continue
        i += 1
    return n


def strip_marks(data: bytes, subtypes: tuple) -> tuple[bytes, int]:
    removed, out, pos = 0, [], 0
    while True:
        m = _MARK.search(data, pos)
        if not m:
            break
        sub = re.search(rb"/Subtype\s*/(\w+)", m.group("d"))
        if sub and sub.group(1).decode() in subtypes:
            end = _end_of_marked(data, m.end())
            out.append(data[pos:m.start()])
            pos = end
            removed += 1
        else:
            out.append(data[pos:m.end()])
            pos = m.end()
    out.append(data[pos:])
    return b"".join(out), removed


def remove_marks(doc: pymupdf.Document, kinds: tuple = ("Header", "Footer", "Watermark"),
                 pages: Optional[list] = None) -> int:
    """Hapus header, footer, atau watermark buatan PrimeDF. Mengembalikan jumlah yang dihapus."""
    total = 0
    for pno in pages if pages is not None else range(doc.page_count):
        page = doc[pno]
        for xref in page.get_contents():
            data = doc.xref_stream(xref)
            if b"PrimeDFMark" not in data:
                continue
            new, n = strip_marks(data, kinds)
            if n:
                doc.update_stream(xref, new)
                total += n
    return total


def has_marks(doc: pymupdf.Document, kinds: tuple) -> bool:
    for page in doc:
        for xref in page.get_contents():
            data = doc.xref_stream(xref)
            if b"PrimeDFMark" in data and any(b"/Subtype /" + k.encode() in data or b"/Subtype/" + k.encode() in data
                                              for k in kinds):
                return True
    return False


def apply_header_footer(doc: pymupdf.Document, spec: HFSpec, filename: str, date: Optional[str] = None,
                        first_index: int = 0, total: Optional[int] = None) -> int:
    pages = spec.pages if spec.pages is not None else list(range(doc.page_count))
    date = date or dt.date.today().strftime("%d/%m/%Y")
    total = total if total is not None else spec.start - 1 + len(pages)
    color = _rgb(spec.color)
    for idx, pno in enumerate(pages):
        page = doc[pno]
        disp = page.rect
        number = spec.start + first_index + idx
        bates = spec.bates_prefix + str(spec.bates_start + first_index + idx).zfill(max(1, spec.bates_digits))
        side = spec.margin_side_mm * MM
        for slot in SLOTS:
            tpl = (spec.texts.get(slot) or "").strip()
            if not tpl:
                continue
            text = fill_tokens(tpl, number, total, filename, bates, date)
            width = pymupdf.get_text_length(text, fontname=spec.font, fontsize=spec.size)
            x = side if slot[1] == "l" else (disp.width - width) / 2 if slot[1] == "c" else disp.width - side - width
            if slot[0] == "t":
                y = spec.margin_top_mm * MM + spec.size * 0.8
            else:
                y = disp.height - spec.margin_bottom_mm * MM
            before = page.get_contents()
            page.insert_text(pymupdf.Point(x, y) * page.derotation_matrix, text, fontname=spec.font,
                             fontsize=spec.size, color=color, rotate=page.rotation)
            _wrap(page, before, "Header" if slot[0] == "t" else "Footer")
    return len(pages)


def _watermark_image(path: str, opacity: float) -> tuple[bytes, int, int]:
    with Image.open(path) as im:
        img = im.convert("RGBA")
    alpha = img.getchannel("A").point(lambda a: round(a * opacity))
    img.putalpha(alpha)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue(), img.width, img.height


def apply_watermark(doc: pymupdf.Document, spec: WMSpec) -> int:
    pages = spec.pages if spec.pages is not None else list(range(doc.page_count))
    color = _rgb(spec.color)
    img = _watermark_image(spec.image_path, spec.opacity) if spec.image_path else None
    for pno in pages:
        page = doc[pno]
        disp = page.rect
        center = pymupdf.Point(disp.width / 2, disp.height / 2)
        before = page.get_contents()
        if img:
            data, w, h = img
            box_w = disp.width * spec.image_scale
            box_h = box_w * h / w
            box = pymupdf.Rect(center.x - box_w / 2, center.y - box_h / 2, center.x + box_w / 2, center.y + box_h / 2)
            page.insert_image(box * page.derotation_matrix, stream=data, overlay=not spec.behind,
                              rotate=page.rotation)
        else:
            text = spec.text.strip()
            if not text:
                continue
            size = spec.size
            if not size:
                # Otomatis: panjang teks sekitar 60% dari diagonal (atau lebar, bila tidak miring).
                reach = (disp.width ** 2 + disp.height ** 2) ** 0.5 if spec.angle % 180 else disp.width
                size = max(12.0, min(200.0, reach * 0.6 / max(1.0, pymupdf.get_text_length(text, spec.font, 1))))
            width = pymupdf.get_text_length(text, fontname=spec.font, fontsize=size)
            start = pymupdf.Point(center.x - width / 2, center.y + size * 0.35)
            page.insert_text(start * page.derotation_matrix, text, fontname=spec.font, fontsize=size, color=color,
                             rotate=page.rotation, fill_opacity=spec.opacity, overlay=not spec.behind,
                             morph=(center * page.derotation_matrix, pymupdf.Matrix(spec.angle)))
        _wrap(page, before, "Watermark")
    return len(pages)


def preview_png(doc: pymupdf.Document, pno: int, hf: Optional[HFSpec], wm: Optional[WMSpec],
                filename: str, max_px: int = 360) -> str:
    """Pratinjau satu halaman sebagai PNG base64 untuk Tk, tanpa mengubah dokumen asli."""
    tmp = pymupdf.open()
    tmp.insert_pdf(doc, from_page=pno, to_page=pno)
    try:
        if hf is not None:
            pages = hf.pages if hf.pages is not None else list(range(doc.page_count))
            if pno in pages:
                apply_header_footer(tmp, HFSpec(**{**hf.__dict__, "pages": [0]}), filename,
                                    first_index=pages.index(pno), total=hf.start - 1 + len(pages))
        if wm is not None and (wm.pages is None or pno in wm.pages):
            apply_watermark(tmp, WMSpec(**{**wm.__dict__, "pages": [0]}))
        page = tmp[0]
        zoom = max_px / max(page.rect.width, page.rect.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        return base64.b64encode(pix.tobytes("png")).decode()
    finally:
        tmp.close()
