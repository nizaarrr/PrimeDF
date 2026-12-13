"""Uji perbaikan 0.4.1: tambah teks langsung di halaman, warna anotasi, dan seleksi."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

import pymupdf  # noqa: E402

import editing as E  # noqa: E402


def test_new_text():
    doc = pymupdf.open()
    for rot in (0, 90, 180, 270):
        p = doc.new_page(width=595, height=842)
        p.set_rotation(rot)
        p.insert_text(pymupdf.Point(72, 120) * p.derotation_matrix, "Isi lama tetap ada", fontsize=12,
                      rotate=p.rotation)
    for pno in range(4):
        page = doc[pno]
        click = pymupdf.Point(72, 100)  # tepat di atas baris lama: tidak boleh menghapusnya
        block = E.new_text_block(page, click, size=14, color="#c00000")
        st = E.Style(font=block.font, size=14, color="#c00000")
        paras = [E.Para(0, [("Catatan tambahan untuk wajib pajak", st)]), E.Para(0, [("baris kedua", st)]),
                 E.Para(0, [])]
        choice = E.insert_text_block(page, block, paras)
        assert choice is not None
        text = page.get_text().replace("\xa0", " ")
        assert "Isi lama tetap ada" in text and "Catatan tambahan" in text and "baris kedua" in text, (pno, text)
        hit = E.to_display_rect(page, page.search_for("Catatan")[0])
        assert abs(hit.x0 - click.x) < 3 and abs(hit.y0 - click.y) < 6, (pno, hit)
        # Tegak menurut tampilan: arah baris sama dengan teks lama yang tegak.
        lines = [ln for b in page.get_text("dict")["blocks"] for ln in b.get("lines", [])]
        upright = [ln["dir"] for ln in lines if any("lama" in sp["text"] for sp in ln["spans"])][0]
        new_dir = [ln["dir"] for ln in lines if any("Catatan" in sp["text"] for sp in ln["spans"])][0]
        assert abs(upright[0] - new_dir[0]) < 0.01 and abs(upright[1] - new_dir[1]) < 0.01, (pno, upright, new_dir)
        spans = [sp for ln in lines for sp in ln["spans"] if "Catatan" in sp["text"]]
        assert abs(spans[0]["size"] - 14) < 0.2 and spans[0]["color"] == 0xC00000, spans[0]
        # Blok baru bisa disunting lagi di mode Edit.
        blocks = E.text_blocks(page) if pno == 0 else []
        if pno == 0:
            b = E.block_at(blocks, page.search_for("Catatan")[0].tl + (1, 1))
            assert b is not None and b.text.startswith("Catatan tambahan")
    empty = E.new_text_block(doc[0], (300, 300))
    assert E.insert_text_block(doc[0], empty, [E.Para(0, [])]) is None
    print("tambah teks di halaman: OK")


def test_colors():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Teks yang diberi stabilo", fontsize=12)
    rects = [pymupdf.Rect(w[:4]) for w in page.get_text("words")]
    assert len(E.merge_line_rects(rects)) == 1  # empat kata sebaris menjadi satu pita
    hl = E.add_markup(page, "highlight", rects, "#8ee38a")
    assert len(hl.vertices) == 4, "stabilo sebaris harus satu kotak menyambung, bukan per kata"
    assert [round(c, 2) for c in hl.colors["stroke"]] == [0.56, 0.89, 0.54]
    ul = E.add_markup(page, "underline", rects, "#1f5fa8")
    assert E.set_annot_color(page, hl, "#80d8ff") and E.set_annot_color(page, ul, "#c0392b")
    page = doc.reload_page(page)
    cols = {a.type[1]: [round(c, 2) for c in a.colors["stroke"]] for a in page.annots()}
    assert cols["Highlight"] == [0.5, 0.85, 1.0] and cols["Underline"] == [0.75, 0.22, 0.17], cols
    box = E.add_text_box(page, (72, 200), "Kotak teks", 18, "#000000")
    assert E.set_annot_color(page, box, "#c00000")
    page = doc.reload_page(page)
    ft = [a for a in page.annots() if a.type[1] == "FreeText"][0]
    da = doc.xref_get_key(ft.xref, "DA")[1]
    assert da.startswith("0.75") and " 18" in da, da  # warna merah, ukuran huruf tidak berubah
    E.edit_text_box(page, ft, "Kotak teks yang diubah")
    page = doc.reload_page(page)
    ft = [a for a in page.annots() if a.type[1] == "FreeText"][0]
    assert abs(E._freetext_size(ft) - 18) < 0.1 and ft.info["content"] == "Kotak teks yang diubah"
    stamp = page.add_stamp_annot(pymupdf.Rect(300, 300, 400, 340), stamp=0)
    assert not E.set_annot_color(page, stamp, "#ff0000")
    print("warna anotasi: OK")


if __name__ == "__main__":
    test_new_text()
    test_colors()
    print("Semua uji 0.4.1 lulus.")
