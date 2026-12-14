"""Uji perbaikan 0.5.1: Tutup putih menjadi objek yang bisa dipilih, diubah, dan dihapus lagi."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

import pymupdf  # noqa: E402

import editing as E  # noqa: E402
import shapes as S  # noqa: E402

TMP = tempfile.mkdtemp()


def _white_ratio(page, rect) -> float:
    """Bagian piksel putih di kotak tampilan rect (clip get_pixmap memakai koordinat tampilan)."""
    pix = page.get_pixmap(clip=rect, dpi=72)
    px = [pix.pixel(x, y) for x in range(pix.width) for y in range(pix.height)]
    return sum(p == (255, 255, 255) for p in px) / max(len(px), 1)


def test_whiteout_is_an_object():
    doc = pymupdf.open()
    for rot in (0, 90):
        page = doc.new_page(width=595, height=842)
        page.set_rotation(rot)
        page.insert_text((72, 100), "NPWP 01.234.567.8-901.000", fontsize=14)
        hit = page.search_for("NPWP")[0]
        cover_page = pymupdf.Rect(hit.x0 - 4, hit.y0 - 4, hit.x1 + 160, hit.y1 + 4)
        cover = E.to_display_rect(page, cover_page)
        assert _white_ratio(page, cover) < 0.99
        a = E.whiteout(page, cover)
        assert E.is_whiteout(a) and E.annot_label(a) == "tutup putih" and S.label(a) == "tutup putih"
        assert a.border["width"] == 0 and not a.colors["stroke"], (a.border, a.colors)
        # Tutupan menutup teks sepenuhnya, tanpa garis tepi.
        assert _white_ratio(page, cover) > 0.99
        # Kotak tampilan sama dengan kotak yang ditarik, dan alat Pilih menemukannya.
        box = S.display_box(page, a)
        assert all(abs(u - v) < 0.6 for u, v in zip(box, cover)), (box, cover)
        assert E.annot_at(page, E.to_page_point(page, cover.tl + (3, 3))).xref == a.xref
        # Ganti warna isi dari tab Format bentuk tetap tanpa garis.
        S.apply_style(a, S.ShapeStyle(stroke="#c0392b", fill="#fff4b3", width=3, opacity=0.5))
        a = page.load_annot(a.xref)
        assert a.border["width"] == 0 and not a.colors["stroke"] and a.opacity in (-1, 1.0), (a.border, a.opacity)
        assert S.kind_of(a) == "Whiteout"
        # Warna dari menu klik kanan juga hanya mengubah isinya.
        assert E.set_annot_color(page, a, "#ffffff")
        a = page.load_annot(a.xref)
        assert not a.colors["stroke"] and a.colors["fill"] == [1.0, 1.0, 1.0]
        # Pindah dan ubah ukuran.
        new = pymupdf.Rect(cover.x0 + 20, cover.y0 + 30, cover.x1 + 40, cover.y1 + 60)
        a = S.reshape(page, a, new)
        box = S.display_box(page, a)
        assert all(abs(u - v) < 0.6 for u, v in zip(box, new)), (box, new)
        # Dihapus: teks terlihat lagi.
        page.delete_annot(a)
        assert _white_ratio(page, cover) < 0.99
    print("OK tutup putih bisa dipilih, diwarnai, dipindah, dan dihapus")


def test_old_whiteout_can_be_lifted():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.set_rotation(90)
    page.insert_text((72, 100), "Rahasia", fontsize=14)
    page.draw_rect(pymupdf.Rect(0, 0, 595, 842), color=None, fill=(1, 1, 1), overlay=False)  # latar, bukan tutupan
    old = pymupdf.Rect(70, 85, 250, 106)
    page.draw_rect(old, color=None, fill=(1, 1, 1), overlay=True)  # cara versi 0.5.0
    path = os.path.join(TMP, "lama.pdf")
    doc.save(path, garbage=4, deflate=True, clean=True, use_objstms=1)

    d = E.Document.open(path)
    page = d.doc[0]
    found = E.old_whiteouts(page)
    assert len(found) == 1 and all(abs(u - v) < 0.01 for u, v in zip(found[0][3], old)), found
    disp = E.to_display_rect(page, old)
    assert E.lift_old_whiteout(page, disp.br + (30, 30)) is None   # klik di luar tutupan
    with d.op("angkat"):
        a = E.lift_old_whiteout(page, disp.tl + (5, 5))
    assert a is not None and E.is_whiteout(a)
    assert E.old_whiteouts(page) == []
    assert "Rahasia" in page.get_text()
    # Tampilan tidak berubah: teks masih tertutup.
    assert _white_ratio(page, disp) > 0.99
    page.delete_annot(page.load_annot(a.xref))
    assert _white_ratio(page, disp) < 0.99
    d.undo()
    d.undo()
    page = d.doc[0]
    assert len(E.old_whiteouts(page)) == 1 and not list(page.annots())
    d.close()
    print("OK tutup putih lama bisa diangkat menjadi objek, dan bisa diurungkan")


if __name__ == "__main__":
    test_whiteout_is_an_object()
    test_old_whiteout_can_be_lifted()
