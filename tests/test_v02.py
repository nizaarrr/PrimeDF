"""Uji fitur vers. 0.2.0: cetak, buat PDF, header/footer/Bates/watermark, stempel.
Jalankan: python tests/test_v02.py"""
import ctypes
import io
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="primedf_v02_")
os.environ["LOCALAPPDATA"] = TMP  # pustaka stempel uji tidak mengotori milik pengguna
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf
from PIL import Image

import core
import create as C
import pagemarks as M
import printing as P
import stamps as S



def _word_installed() -> bool:
    """Komputer uji otomatis GitHub tidak punya Office; konversi Word hanya diuji bila Word terpasang."""
    if not sys.platform.startswith("win"):
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "Word.Application"))
        return True
    except OSError:
        return False

def test_printing_plan():
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(P.PRINTDLGW) == 120 and P.PRINTDLGW.hInstance.offset == 56
        assert ctypes.sizeof(P.DOCINFOW) == 40
    assert ctypes.sizeof(P.BITMAPINFOHEADER) == 40
    a4 = P.plan_page(595, 842, 600, 600, 4760, 6814)
    assert not a4.rotate and a4.w <= 4760 and a4.h <= 6814 and a4.zoom <= 300 / 72 + 0.01
    land = P.plan_page(842, 595, 600, 600, 4760, 6814)
    assert land.rotate, "halaman mendatar diputar agar memenuhi kertas tegak"
    small = P.plan_page(200, 200, 300, 300, 2400, 3300)
    assert small.w == round(200 / 72 * 300), "halaman kecil tidak diperbesar"
    pix = pymupdf.open().new_page(width=101, height=50).get_pixmap(alpha=False)
    bits, w, h = P.dib_bytes(pix)
    assert len(bits) == ((w * 3 + 3) & ~3) * h
    print("OK cetak: struktur Windows, putar otomatis, tidak memperbesar, baris DIB rata 4 byte")


def test_create():
    im = Image.new("RGB", (3000, 2000), (200, 30, 30))
    im.paste((30, 30, 200), (0, 0, 3000, 200))
    ex = im.getexif()
    ex[0x0112] = 6
    im.save(os.path.join(TMP, "foto.jpg"), exif=ex, quality=85)
    Image.new("RGBA", (400, 200), (0, 120, 0, 120)).save(os.path.join(TMP, "logo.png"))
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "PDF sumber")
    d.save(os.path.join(TMP, "sumber.pdf"))
    files = [os.path.join(TMP, n) for n in ("foto.jpg", "logo.png", "sumber.pdf")]
    if C.find_libreoffice() or _word_installed():
        from docx import Document
        w = Document()
        w.add_paragraph("Isi surat dari Word.")
        w.save(os.path.join(TMP, "surat.docx"))
        files.append(os.path.join(TMP, "surat.docx"))
    doc = C.build(files, size="f4")
    assert doc.page_count == len(files)
    p0 = doc[0]
    assert round(p0.rect.width) == 609 and round(p0.rect.height) == 935, "F4 tegak untuk foto potret"
    pix = p0.get_pixmap(dpi=20)
    assert pix.pixel(pix.width - 8, pix.height // 2)[2] > 150, "orientasi EXIF dibetulkan"
    assert doc[1].rect.width > doc[1].rect.height, "gambar melebar memakai halaman mendatar"
    assert "PDF sumber" in doc[2].get_text()
    if len(files) == 4:
        assert "Isi surat" in doc[3].get_text()
    big = C._image_bytes(files[0], shrink=True)
    assert max(big[1], big[2]) <= C.MAX_SIDE
    print(f"OK buat PDF: {len(files)} berkas, foto ponsel tegak, F4, PDF{' dan Word' if len(files) == 4 else ''}")


def test_marks():
    doc = pymupdf.open()
    for i in range(3):
        doc.new_page().insert_text((72, 100), f"Isi halaman {i + 1} EMC", fontsize=11)
    doc[1].set_rotation(90)
    spec = M.HFSpec(texts={"bc": "Halaman {halaman} dari {jumlah} EMC", "br": "{bates}", "tr": "{berkas}"},
                    bates_prefix="KPP-", bates_digits=5, start=1)
    M.apply_header_footer(doc, spec, "surat.pdf")
    M.apply_watermark(doc, M.WMSpec(text="RAHASIA"))
    words = [w[4] for w in doc[2].get_text("words")]
    assert "KPP-00003" in words and "surat.pdf" in words and words.count("3") >= 2 and "RAHASIA" in words, words
    # Halaman berputar: footer tetap di bawah dan tegak menurut tampilan.
    p = doc[1]
    for b in p.get_text("dict")["blocks"]:
        for line in b["lines"]:
            if "Halaman" in "".join(s["text"] for s in line["spans"]):
                d = pymupdf.Point(line["dir"]) * p.rotation_matrix - pymupdf.Point(0, 0) * p.rotation_matrix
                box = pymupdf.Rect(line["bbox"]) * p.rotation_matrix
                assert abs(d.x - 1) < 0.01 and box.y0 > p.rect.height * 0.9, (d, box)
    # Redaksi menulis ulang isi halaman; penghapusan tetap menemukan tandanya.
    page = doc[0]
    page.add_redact_annot(page.search_for("Isi")[0])
    page.apply_redactions()
    path = os.path.join(TMP, "marks.pdf")
    core.save_pdf(doc, path)
    doc = pymupdf.open(path)
    assert M.has_marks(doc, ("Header", "Footer")) and M.has_marks(doc, ("Watermark",))
    assert M.remove_marks(doc, ("Header", "Footer")) == 9
    left = [w[4] for w in doc[0].get_text("words")]
    assert left == ["halaman", "1", "EMC", "RAHASIA"], left
    assert M.remove_marks(doc, ("Watermark",)) == 3 and "RAHASIA" not in doc[1].get_text()
    # Watermark gambar tampil tegak di halaman berputar.
    img = Image.new("RGBA", (300, 150), (0, 0, 255, 255))
    img.paste((255, 0, 0, 255), (0, 0, 150, 150))
    img.save(os.path.join(TMP, "wm.png"))
    d2 = pymupdf.open()
    q = d2.new_page()
    q.set_rotation(90)
    M.apply_watermark(d2, M.WMSpec(image_path=os.path.join(TMP, "wm.png"), opacity=1.0))
    pix = q.get_pixmap(dpi=36)
    assert pix.pixel(pix.width // 2 - pix.width // 8, pix.height // 2)[0] > 200
    assert M.preview_png(doc, 0, spec, None, "surat.pdf")
    print("OK header/footer/Bates/watermark: kode terisi, halaman berputar, hapus setelah redaksi dan simpan")


def test_stamps():
    for item in S.PRESETS:
        png, w, h = S.render(item)
        assert png[:4] == b"\x89PNG" and w > 50 and h > 30
    png, w, h = S.render({"type": "text", "text": "DITERIMA", "color": "#1F4E99", "date": True}, date="13/12/2026")
    for rot in (0, 90, 270):
        d = pymupdf.open()
        p = d.new_page()
        p.set_rotation(rot)
        a = S.place(p, S.default_rect(pymupdf.Point(250, 300), w, h), png, "DITERIMA")
        assert a.info["content"] == "Stempel: DITERIMA"
        shown = a.rect * p.rotation_matrix
        assert abs(shown.width - w) < 1 and abs(shown.height - h) < 1, (rot, shown, w, h)
    # Stempel dari gambar scan: latar putih menjadi transparan.
    scan = Image.new("RGB", (300, 160), (255, 255, 255))
    scan.paste((20, 40, 160), (40, 30, 260, 130))
    scan.save(os.path.join(TMP, "cap.jpg"), quality=95)
    item = S.add_image_stamp(os.path.join(TMP, "cap.jpg"), "Cap kantor", drop_white=True)
    S.save_library(S.load_library() + [item])
    assert S.load_library()[-1]["name"] == "Cap kantor"
    data, w2, h2 = S.render(item)
    im = Image.open(io.BytesIO(data))
    assert im.mode == "RGBA" and im.size[0] <= 230, "latar putih dipangkas"
    S.remove_from_library(item)
    assert S.load_library() == []
    print("OK stempel: 9 bawaan, tanggal, tegak di halaman berputar, gambar scan transparan, pustaka")


if __name__ == "__main__":
    test_printing_plan()
    test_create()
    test_marks()
    test_stamps()
    print("SEMUA UJI 0.2.0 LULUS")
