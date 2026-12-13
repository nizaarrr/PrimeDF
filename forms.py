"""Mengisi formulir PDF interaktif (AcroForm) dan mengelola tautan."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import pymupdf

import editing as E

T_TEXT, T_CHECK, T_RADIO = pymupdf.PDF_WIDGET_TYPE_TEXT, pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON
T_COMBO, T_LIST = pymupdf.PDF_WIDGET_TYPE_COMBOBOX, pymupdf.PDF_WIDGET_TYPE_LISTBOX
FILLABLE = {T_TEXT, T_CHECK, T_RADIO, T_COMBO, T_LIST}
READ_ONLY, MULTILINE, PASSWORD = 1, 4096, 8192


@dataclass
class Field:
    xref: int
    kind: int
    name: str
    rect: pymupdf.Rect  # koordinat tampilan
    value: object
    choices: list
    multiline: bool
    password: bool
    read_only: bool
    fontsize: float
    max_len: int


def fields(page: pymupdf.Page) -> list[Field]:
    out = []
    for w in page.widgets():
        if w.field_type not in FILLABLE:
            continue
        flags = w.field_flags or 0
        out.append(Field(w.xref, w.field_type, w.field_name or "", E.to_display_rect(page, w.rect), w.field_value,
                         list(w.choice_values or []), bool(flags & MULTILINE), bool(flags & PASSWORD),
                         bool(flags & READ_ONLY), float(w.text_fontsize or 0), int(w.text_maxlen or 0)))
    out.sort(key=lambda f: (round(f.rect.y0 / 4), f.rect.x0))
    return out


def field_at(page: pymupdf.Page, display_point: pymupdf.Point) -> Optional[Field]:
    for f in fields(page):
        if f.rect.contains(display_point):
            return f
    return None


def _widget(page: pymupdf.Page, xref: int) -> pymupdf.Widget:
    for w in page.widgets():
        if w.xref == xref:
            return w
    raise ValueError("Kolom formulir tidak ditemukan.")


def is_checked(value) -> bool:
    return value not in (None, False, "", "Off", "off")


def set_text(page: pymupdf.Page, xref: int, text: str) -> None:
    w = _widget(page, xref)
    if w.text_maxlen and len(text) > w.text_maxlen:
        text = text[:w.text_maxlen]
    if not text:
        page.parent.xref_set_key(xref, "V", "null")  # nilai kosong diabaikan PyMuPDF
        w = _widget(page, xref)
    else:
        w.field_value = text
    w.update()


def toggle_check(page: pymupdf.Page, xref: int) -> bool:
    w = _widget(page, xref)
    on = not is_checked(w.field_value)
    w.field_value = w.on_state() if on else "Off"
    w.update()
    return on


def choose_radio(page: pymupdf.Page, xref: int) -> None:
    """Pilih satu tombol radio; tombol lain dalam grup yang sama dimatikan."""
    target = _widget(page, xref)
    group = target.field_name
    doc = page.parent
    for p in doc:
        for w in p.widgets(types=[T_RADIO]):
            if w.field_name == group and w.xref != xref and is_checked(w.field_value):
                w.field_value = False
                w.update()
    target = _widget(page, xref)
    target.field_value = target.on_state()
    target.update()


def set_choice(page: pymupdf.Page, xref: int, value: str) -> None:
    if not value:
        page.parent.xref_set_key(xref, "V", "null")
    w = _widget(page, xref)
    if value:
        w.field_value = value
    w.update()


def signature_fields(page: pymupdf.Page) -> list[tuple[str, pymupdf.Rect, bool]]:
    """Kolom tanda tangan digital: (nama, kotak tampilan, sudah ditandatangani)."""
    doc = page.parent
    out = []
    for w in page.widgets(types=[pymupdf.PDF_WIDGET_TYPE_SIGNATURE]):
        r = E.to_display_rect(page, w.rect)
        if r.is_empty:
            continue  # tanda tangan tak tampak
        out.append((w.field_name or "", r, doc.xref_get_key(w.xref, "V")[0] != "null"))
    return out


def count_fields(doc: pymupdf.Document) -> int:
    return sum(1 for p in doc for w in p.widgets() if w.field_type in FILLABLE)


def reset(doc: pymupdf.Document) -> int:
    n = 0
    for p in doc:
        targets = [(w.xref, w.field_type) for w in p.widgets()
                   if w.field_type in FILLABLE and not (w.field_flags or 0) & READ_ONLY]
        for xref, kind in targets:
            if kind not in (T_CHECK, T_RADIO):
                # PyMuPDF mengabaikan nilai kosong; hapus nilainya langsung lalu gambar ulang kolomnya.
                doc.xref_set_key(xref, "V", "null")
            w = _widget(p, xref)
            if kind in (T_CHECK, T_RADIO):
                w.field_value = False
            w.update()
            n += 1
    return n


def flatten(doc: pymupdf.Document) -> None:
    """Isi formulir dijadikan bagian halaman sehingga tidak bisa diubah lagi."""
    doc.bake(annots=False, widgets=True)


# Tautan

def links(page: pymupdf.Page) -> list[dict]:
    """Tautan di halaman. Berbeda dari anotasi, PyMuPDF sudah memberi kotak tautan dalam koordinat
    tampilan (halaman berputar ikut diputar), sedangkan insert_link menerima koordinat halaman asli.
    Tautan yang baru disisipkan baru terbaca setelah objek halamannya dimuat ulang."""
    out = []
    for link in page.get_links():
        link = dict(link)
        link["display"] = pymupdf.Rect(link["from"])
        out.append(link)
    return out


def link_at(page: pymupdf.Page, display_point: pymupdf.Point) -> Optional[dict]:
    for link in links(page):
        if link["display"].contains(display_point):
            return link
    return None


def describe(link: dict) -> str:
    kind = link.get("kind")
    if kind == pymupdf.LINK_GOTO:
        return f"Ke halaman {link.get('page', 0) + 1}"
    if kind == pymupdf.LINK_URI:
        return link.get("uri", "")
    if kind == pymupdf.LINK_NAMED:
        return "Tujuan bernama dalam dokumen"
    if kind == pymupdf.LINK_LAUNCH:
        return "Membuka berkas atau program lain"
    if kind == pymupdf.LINK_GOTOR:
        return "Ke dokumen lain"
    return "Tautan"


def add_link(page: pymupdf.Page, display_rect: pymupdf.Rect, target: dict) -> None:
    link = {"from": E.to_page_rect(page, display_rect)}
    if target["kind"] == "page":
        link.update(kind=pymupdf.LINK_GOTO, page=int(target["page"]), to=pymupdf.Point(0, 0))
    else:
        link.update(kind=pymupdf.LINK_URI, uri=target["uri"])
    page.insert_link(link)


def update_link(page: pymupdf.Page, old: dict, target: dict) -> None:
    rect = old["display"]
    delete_link(page, old)
    add_link(page, rect, target)


def delete_link(page: pymupdf.Page, old: dict) -> None:
    for link in page.get_links():
        if link.get("xref") == old.get("xref"):
            page.delete_link(link)
            return


URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"')]+[^\s<>\"').,;:]|[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def auto_links(doc: pymupdf.Document, pages: Optional[list] = None) -> int:
    """Jadikan alamat web dan surel yang tertulis di halaman sebagai tautan yang bisa diklik."""
    made = 0
    for pno in pages if pages is not None else range(doc.page_count):
        page = doc[pno]
        existing = [pymupdf.Rect(link["from"]) for link in page.get_links()]  # koordinat tampilan
        text = page.get_text()
        for m in sorted(set(URL_RE.findall(text)), key=len, reverse=True):
            uri = m
            if "@" in uri and "://" not in uri:
                uri = "mailto:" + uri
            elif uri.startswith("www."):
                uri = "https://" + uri
            for r in page.search_for(m):
                shown = E.to_display_rect(page, r)
                if any(shown.intersects(e) for e in existing):
                    continue
                page.insert_link({"kind": pymupdf.LINK_URI, "from": r, "uri": uri})
                existing.append(shown)
                made += 1
    return made


SAFE_SCHEMES = ("http://", "https://", "mailto:")
