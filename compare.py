"""Membandingkan isi teks dua PDF kata demi kata dan membuat laporan berdampingan."""
from __future__ import annotations

import datetime as dt
import difflib
from dataclasses import dataclass, field
from typing import Callable, Optional

import pymupdf

import core
import editing as E

GAP = 24          # jarak antara halaman lama dan baru di laporan
MARGIN = 18
HEADER = 34
RED = (0.94, 0.55, 0.52)     # dihapus, di halaman lama
GREEN = (0.56, 0.85, 0.50)   # ditambahkan, di halaman baru
LIMIT_ROWS = 28              # baris perubahan yang dirinci di halaman ringkasan


@dataclass
class Word:
    text: str
    key: str
    pno: int
    rect: pymupdf.Rect  # koordinat tampilan


@dataclass
class Change:
    kind: str  # hapus, tambah, ubah
    old: list = field(default_factory=list)
    new: list = field(default_factory=list)

    @property
    def page_label(self) -> str:
        o = f"{self.old[0].pno + 1}" if self.old else "-"
        n = f"{self.new[0].pno + 1}" if self.new else "-"
        return f"{o} / {n}"


def words_of(doc: pymupdf.Document, ignore_case: bool) -> tuple[list[Word], list[int]]:
    """Kata-kata dokumen dalam urutan baca, serta daftar halaman tanpa teks (kemungkinan hasil scan)."""
    out, empty = [], []
    for page in doc:
        ws = page.get_text("words", sort=True)
        if not ws:
            empty.append(page.number)
        for w in ws:
            text = w[4].replace("\xa0", " ")
            key = " ".join(text.split())
            key = key.casefold() if ignore_case else key
            out.append(Word(text, key, page.number, E.to_display_rect(page, w[:4])))
    return out, empty


def diff(a: list[Word], b: list[Word], cancel: Optional[Callable] = None) -> list[Change]:
    keys_a, keys_b = [w.key for w in a], [w.key for w in b]
    # Pada dokumen panjang, kata yang sangat sering muncul dijadikan "sampah" agar perbandingan tetap cepat.
    sm = difflib.SequenceMatcher(None, keys_a, keys_b, autojunk=len(keys_a) + len(keys_b) > 12000)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if cancel and cancel():
            raise core.Dibatalkan()
        if tag == "equal":
            continue
        kind = {"delete": "hapus", "insert": "tambah", "replace": "ubah"}[tag]
        out.append(Change(kind, a[i1:i2], b[j1:j2]))
    return out


def _lines(words: list[Word]) -> dict[int, list[pymupdf.Rect]]:
    """Gabungkan kotak kata yang sebaris agar stabilo tidak terpotong-potong per kata."""
    by_page: dict[int, list[pymupdf.Rect]] = {}
    for w in words:
        rects = by_page.setdefault(w.pno, [])
        r = pymupdf.Rect(w.rect)
        if rects and abs(rects[-1].y0 - r.y0) < 2 and abs(rects[-1].y1 - r.y1) < 2 and r.x0 - rects[-1].x1 < 12:
            rects[-1] |= r
        else:
            rects.append(r)
    return by_page


def _snippet(words: list[Word], n: int = 12) -> str:
    text = " ".join(w.text for w in words[:n])
    return text + (" …" if len(words) > n else "")


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_report(old: pymupdf.Document, new: pymupdf.Document, old_name: str, new_name: str,
                 ignore_case: bool = False, progress: Optional[Callable] = None,
                 cancel=None) -> tuple[pymupdf.Document, dict]:
    """progress(selesai, total, pesan) mengikuti Worker; cancel boleh berupa threading.Event atau fungsi."""
    if cancel is not None and hasattr(cancel, "is_set"):
        cancel = cancel.is_set
    a, empty_a = words_of(old, ignore_case)
    b, empty_b = words_of(new, ignore_case)
    if progress:
        progress(10, 100, "Membandingkan kata…")
    changes = diff(a, b, cancel)
    removed = sum(len(c.old) for c in changes)
    added = sum(len(c.new) for c in changes)
    old_marks: dict[int, list] = {}
    new_marks: dict[int, list] = {}
    for c in changes:
        for pno, rects in _lines(c.old).items():
            old_marks.setdefault(pno, []).append((rects, c))
        for pno, rects in _lines(c.new).items():
            new_marks.setdefault(pno, []).append((rects, c))

    report = pymupdf.open()
    summary = {"changes": len(changes), "removed": removed, "added": added,
               "pages_old": old.page_count, "pages_new": new.page_count,
               "changed_pages": sorted(set(old_marks) | set(new_marks)),
               "empty_old": empty_a, "empty_new": empty_b}
    _summary_page(report, old_name, new_name, changes, summary)

    total = max(old.page_count, new.page_count)
    for i in range(total):
        if cancel and cancel():
            raise core.Dibatalkan()
        if progress:
            progress(15 + int(85 * i / max(total, 1)), 100, f"Menyusun halaman {i + 1} dari {total}…")
        ra = old[i].rect if i < old.page_count else None
        rb = new[i].rect if i < new.page_count else None
        wa = ra.width if ra else (rb.width if rb else 595)
        wb = rb.width if rb else wa
        h = max(ra.height if ra else 0, rb.height if rb else 0)
        page = report.new_page(width=2 * MARGIN + wa + GAP + wb, height=HEADER + h + MARGIN)
        left = pymupdf.Rect(MARGIN, HEADER, MARGIN + wa, HEADER + (ra.height if ra else h))
        right = pymupdf.Rect(MARGIN + wa + GAP, HEADER, MARGIN + wa + GAP + wb, HEADER + (rb.height if rb else h))
        _label(page, left, f"Lama: {old_name}, halaman {i + 1}" if ra else "Lama: tidak ada halaman ini")
        _label(page, right, f"Baru: {new_name}, halaman {i + 1}" if rb else "Baru: tidak ada halaman ini")
        for rect, src, ok in ((left, old, ra), (right, new, rb)):
            page.draw_rect(rect, color=(0.49, 0.54, 0.49), width=0.6)
            if ok:
                page.show_pdf_page(rect, src, i)
            else:
                page.draw_rect(rect, color=None, fill=(0.91, 0.94, 0.89))
        _marks(page, old_marks.get(i, []), left.tl, RED, "Dihapus")
        _marks(page, new_marks.get(i, []), right.tl, GREEN, "Ditambahkan")
    report.set_metadata({"title": f"Perbandingan {old_name} dan {new_name}", "creator": core.APP_NAME,
                         "producer": core.APP_NAME})
    return report, summary


def _label(page: pymupdf.Page, rect: pymupdf.Rect, text: str):
    page.insert_textbox(pymupdf.Rect(rect.x0, 8, rect.x1, HEADER - 4), text, fontsize=10, fontname="helv",
                        color=(0.12, 0.16, 0.10))


def _marks(page: pymupdf.Page, items: list, origin: pymupdf.Point, color: tuple, verb: str):
    for rects, change in items:
        shifted = [r + (origin.x, origin.y, origin.x, origin.y) for r in rects]
        annot = page.add_highlight_annot(quads=[r.quad for r in shifted])
        annot.set_colors(stroke=color)
        old_text, new_text = _snippet(change.old, 40), _snippet(change.new, 40)
        if change.kind == "ubah":
            info = f"Diubah dari: {old_text}\nMenjadi: {new_text}"
        else:
            info = f"{verb}: {old_text or new_text}"
        annot.set_info(title=core.APP_NAME, content=info)
        annot.update()


def _summary_page(report: pymupdf.Document, old_name: str, new_name: str, changes: list, s: dict):
    page = report.new_page(width=595, height=842)
    box = pymupdf.Rect(48, 48, 547, 800)
    rows = []
    for c in changes[:LIMIT_ROWS]:
        what = {"hapus": "Dihapus", "tambah": "Ditambahkan", "ubah": "Diubah"}[c.kind]
        detail = _esc(_snippet(c.old or c.new))
        if c.kind == "ubah":
            detail = f"<s>{_esc(_snippet(c.old))}</s> menjadi {_esc(_snippet(c.new))}"
        rows.append(f"<tr><td>{c.page_label}</td><td>{what}</td><td>{detail}</td></tr>")
    more = len(changes) - LIMIT_ROWS
    notes = []
    if s["pages_old"] != s["pages_new"]:
        notes.append(f"Jumlah halaman berbeda ({s['pages_old']} dan {s['pages_new']}). Halaman dipasangkan menurut "
                     "nomornya, sehingga setelah halaman yang disisipkan atau dihapus, pasangan halamannya bergeser.")
    empties = len(s["empty_old"]) + len(s["empty_new"])
    if empties:
        notes.append(f"{empties} halaman tidak berisi teks, kemungkinan hasil scan. Isinya tidak ikut dibandingkan; "
                     "jalankan OCR lebih dulu.")
    changed = ", ".join(str(p + 1) for p in s["changed_pages"][:30]) or "tidak ada"
    html = f"""
<h1>Hasil perbandingan dokumen</h1>
<p class="muted">Dibuat {core.APP_NAME} pada {dt.datetime.now():%d-%m-%Y %H:%M}</p>
<table class="meta">
<tr><td>Versi lama</td><td>{_esc(old_name)} ({s['pages_old']} halaman)</td></tr>
<tr><td>Versi baru</td><td>{_esc(new_name)} ({s['pages_new']} halaman)</td></tr>
<tr><td>Perubahan</td><td>{s['changes']} bagian: {s['removed']} kata dihapus, {s['added']} kata ditambahkan</td></tr>
<tr><td>Halaman berubah</td><td>{changed}</td></tr>
</table>
<p><span class="del">Merah</span> di halaman kiri menandai teks yang dihapus. <span class="add">Hijau</span> di halaman
kanan menandai teks yang ditambahkan. Setiap stabilo menyimpan rinciannya sebagai komentar.</p>
{''.join(f'<p class="note">{_esc(n)}</p>' for n in notes)}
"""
    if not changes:
        html += "<h2>Tidak ada perbedaan teks.</h2><p>Kedua dokumen berisi teks yang sama. Perbedaan gambar, warna, " \
                "atau tata letak tidak diperiksa.</p>"
    else:
        html += "<h2>Rincian</h2><table class='rows'><tr><th>Hal. lama / baru</th><th>Jenis</th><th>Isi</th></tr>" \
                + "".join(rows) + "</table>"
        if more > 0:
            html += f"<p class='muted'>Dan {more} perubahan lain. Lihat stabilo di halaman berikutnya.</p>"
    css = """
* {font-family: sans-serif; color: #1E2A1A}
h1 {font-size: 18pt; margin: 0 0 2pt 0} h2 {font-size: 12pt; margin: 12pt 0 4pt 0}
p {font-size: 9.5pt; margin: 4pt 0}
.muted {color: #4F5B4A; font-size: 8.5pt}
.note {background-color: #F6F9F1; padding: 4pt}
table {border-collapse: collapse; width: 100%}
.meta td {font-size: 9.5pt; padding: 2pt 6pt 2pt 0; vertical-align: top}
.rows th {font-size: 8.5pt; text-align: left; border-bottom: 1px solid #7E8A7E; padding: 3pt}
.rows td {font-size: 8.5pt; padding: 3pt; border-bottom: 1px solid #D7DED1; vertical-align: top}
.del {background-color: #F08C85} .add {background-color: #8FD980}
"""
    page.insert_htmlbox(box, html, css=css, scale_low=0)
