"""Bentuk gambar (anotasi PDF): gaya garis dan isian, pembuatan, serta pindah dan ubah ukuran.

Semua koordinat yang diterima dari luar berupa koordinat tampilan (halaman berputar sudah diputar)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pymupdf

from editing import _rgb, is_whiteout, set_whiteout_fill, to_display_rect, to_page_point, to_page_rect

# Jenis anotasi yang dianggap bentuk dan bisa diatur lewat tab Format bentuk.
VECTOR = {"Line", "PolyLine", "Polygon", "Ink"}
BOXED = {"Square", "Circle"}
SHAPES = VECTOR | BOXED
RESIZABLE = SHAPES | {"Stamp", "FreeText"}
FILLABLE = {"Square", "Circle", "Polygon"}
LINE_ENDS = {"Line", "PolyLine"}

DASHES = {"penuh": (), "putus": (4, 3), "titik": (1, 2)}
DASH_LABELS = (("penuh", "Garis penuh"), ("putus", "Putus-putus"), ("titik", "Titik-titik"))
ENDS = (("tanpa", "Tanpa ujung", pymupdf.PDF_ANNOT_LE_NONE),
        ("panah", "Panah terbuka", pymupdf.PDF_ANNOT_LE_OPEN_ARROW),
        ("panah_penuh", "Panah penuh", pymupdf.PDF_ANNOT_LE_CLOSED_ARROW),
        ("bulat", "Bulatan", pymupdf.PDF_ANNOT_LE_CIRCLE),
        ("kotak", "Kotak", pymupdf.PDF_ANNOT_LE_SQUARE))
END_CODE = {k: c for k, _l, c in ENDS}
END_KEY = {c: k for k, _l, c in ENDS}

LABELS = {"Square": "kotak", "Circle": "elips", "Line": "garis", "PolyLine": "garis berantai",
          "Polygon": "poligon", "Ink": "coretan pena", "Stamp": "stempel", "FreeText": "kotak teks",
          "Whiteout": "tutup putih"}


def kind_of(annot: pymupdf.Annot) -> str:
    """Jenis untuk tab Format bentuk. Tutup putih dibedakan dari kotak biasa."""
    return "Whiteout" if is_whiteout(annot) else annot.type[1]


def label(annot: pymupdf.Annot) -> str:
    return LABELS.get(kind_of(annot), "anotasi")


def _hex(rgb) -> Optional[str]:
    if not rgb:
        return None
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(c * 255))) for c in rgb[:3])


@dataclass
class ShapeStyle:
    stroke: str = "#c0392b"
    fill: Optional[str] = None
    width: float = 1.5
    dash: str = "penuh"
    opacity: float = 1.0
    start: str = "tanpa"
    end: str = "tanpa"
    cloudy: bool = False


def style_of(annot: pymupdf.Annot) -> ShapeStyle:
    kind = annot.type[1]
    colors = annot.colors or {}
    border = annot.border or {}
    dashes = tuple(border.get("dashes") or ())
    dash = next((k for k, v in DASHES.items() if v and v == dashes), "putus" if dashes else "penuh")
    st = ShapeStyle(stroke=_hex(colors.get("stroke")) or "#000000",
                    fill=_hex(colors.get("fill")) if kind in FILLABLE else None,
                    width=float(border.get("width") or 1.0), dash=dash,
                    opacity=annot.opacity if annot.opacity is not None and annot.opacity >= 0 else 1.0,
                    cloudy=(border.get("clouds") or -1) > 0)
    if kind in LINE_ENDS and annot.line_ends:
        st.start = END_KEY.get(annot.line_ends[0], "tanpa")
        st.end = END_KEY.get(annot.line_ends[1], "tanpa")
    return st


def apply_style(annot: pymupdf.Annot, st: ShapeStyle) -> None:
    kind = annot.type[1]
    if is_whiteout(annot):
        # Tutup putih tidak bergaris dan tidak tembus pandang; hanya warna isinya yang boleh berubah.
        set_whiteout_fill(annot, st.fill)
        return
    if kind == "Stamp":
        annot.set_opacity(st.opacity)
        annot.update()
        return
    if kind == "FreeText":
        annot.set_opacity(st.opacity)
        annot.update()
        return
    stroke = _rgb(st.stroke)
    fill = _rgb(st.fill) if st.fill and kind in FILLABLE else []
    if kind in LINE_ENDS:
        # Isian ujung panah penuh mengikuti warna garis.
        fill = stroke
    annot.set_colors(stroke=stroke, fill=fill)
    kw = {"width": st.width, "dashes": list(DASHES.get(st.dash, ()))}
    if kind in {"Square", "Polygon"}:
        kw["clouds"] = 1 if st.cloudy else 0
    annot.set_border(**kw)
    if kind in LINE_ENDS:
        annot.set_line_ends(END_CODE.get(st.start, 0), END_CODE.get(st.end, 0))
    annot.set_opacity(st.opacity)
    annot.update()


def _finish(annot: pymupdf.Annot, st: ShapeStyle, info: Optional[dict] = None) -> pymupdf.Annot:
    apply_style(annot, st)
    if info:
        annot.set_info(**{k: v for k, v in info.items() if k in ("content", "title", "subject") and v})
        annot.update()
    return annot


def add_box(page: pymupdf.Page, kind: str, display_rect, st: ShapeStyle) -> pymupdf.Annot:
    rect = to_page_rect(page, display_rect)
    annot = page.add_circle_annot(rect) if kind == "elips" else page.add_rect_annot(rect)
    return _finish(annot, st)


def add_line(page: pymupdf.Page, p1, p2, st: ShapeStyle) -> pymupdf.Annot:
    annot = page.add_line_annot(to_page_point(page, p1), to_page_point(page, p2))
    return _finish(annot, st)


def add_poly(page: pymupdf.Page, display_points: list, closed: bool, st: ShapeStyle) -> Optional[pymupdf.Annot]:
    pts = [to_page_point(page, p) for p in display_points]
    if len(pts) < (3 if closed else 2):
        return None
    annot = page.add_polygon_annot(pts) if closed else page.add_polyline_annot(pts)
    return _finish(annot, st)


# Letak dan ukuran

def display_box(page: pymupdf.Page, annot: pymupdf.Annot) -> pymupdf.Rect:
    """Kotak pembatas bentuk di tampilan. Untuk garis dan poligon dihitung dari titik sudutnya,
    bukan dari kotak anotasi yang ikut memuat ujung panah dan tebal garis."""
    kind = annot.type[1]
    if kind in VECTOR and annot.vertices:
        pts = _flat(annot.vertices)
        r = pymupdf.Rect(pts[0], pts[0])
        for p in pts[1:]:
            r |= p
        return to_display_rect(page, r)
    if kind in BOXED:
        # MuPDF memperlebar kotak anotasi untuk tebal garis dan tepi awan (/RD); kembalikan ke ukuran bentuknya.
        try:
            delta = annot.rect_delta or (0, 0, 0, 0)
        except Exception:  # noqa: BLE001
            delta = (0, 0, 0, 0)
        r = pymupdf.Rect(annot.rect) + tuple(delta)
        return to_display_rect(page, r)
    return to_display_rect(page, annot.rect)


def _flat(vertices) -> list:
    if vertices and isinstance(vertices[0], (list, tuple)) and vertices[0] and isinstance(vertices[0][0], (list, tuple)):
        return [pymupdf.Point(p) for stroke in vertices for p in stroke]
    return [pymupdf.Point(p) for p in vertices]


def _map(page: pymupdf.Page, old: pymupdf.Rect, new: pymupdf.Rect):
    """Fungsi pemetaan titik halaman dari kotak tampilan lama ke kotak tampilan baru."""
    sx = new.width / old.width if old.width > 0.5 else 1.0
    sy = new.height / old.height if old.height > 0.5 else 1.0

    def f(pt) -> pymupdf.Point:
        d = pymupdf.Point(pt) * page.rotation_matrix
        d = pymupdf.Point(new.x0 + (d.x - old.x0) * sx, new.y0 + (d.y - old.y0) * sy)
        return d * page.derotation_matrix
    return f


def reshape(page: pymupdf.Page, annot: pymupdf.Annot, new_display: pymupdf.Rect) -> pymupdf.Annot:
    """Pindahkan atau ubah ukuran bentuk agar menempati kotak tampilan new_display.
    Garis, poligon, dan coretan pena dibuat ulang dengan titik yang dipetakan, karena PDF tidak
    mengizinkan kotaknya diubah langsung. Mengembalikan anotasi hasilnya."""
    kind = annot.type[1]
    new_display = pymupdf.Rect(new_display).normalize()
    if kind not in VECTOR:
        # Untuk kotak dan elips, MuPDF sendiri menambah setengah tebal garis saat update().
        annot.set_rect(to_page_rect(page, new_display))
        annot.update()
        return annot
    old = display_box(page, annot)
    f = _map(page, old, new_display)
    st = style_of(annot)
    info = annot.info
    verts = annot.vertices
    page.delete_annot(annot)
    if kind == "Ink":
        new = page.add_ink_annot([[tuple(f(p)) for p in stroke] for stroke in verts])
    elif kind == "Line":
        new = page.add_line_annot(f(verts[0]), f(verts[1]))
    elif kind == "Polygon":
        new = page.add_polygon_annot([f(p) for p in verts])
    else:
        new = page.add_polyline_annot([f(p) for p in verts])
    return _finish(new, st, info)


def can_reshape(annot: pymupdf.Annot) -> bool:
    return annot.type[1] in RESIZABLE
