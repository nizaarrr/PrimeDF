"""Uji otomatis konversi PDF ke gambar, Word, dan Excel. Jalankan: python tests/test_convert.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf
from PIL import Image

import convert as C

TMP = tempfile.mkdtemp(prefix="primedf_conv_")
HEAD = ["No", "Nama Wajib Pajak", "NIK", "Tanggal", "Tunggakan"]
ROWS = [
    ["1", "PT Maju Jaya", "3203012345678901", "06/12/2026", "Rp 12.500.000"],
    ["2", "CV Sinar Abadi", "3203019876543210", "07/12/2026", "Rp 1.250.000,50"],
    ["3", "Budi Santoso", "3203010101010101", "08/12/2026", "Rp 750.000"],
    ["4", "Siti Rahma", "3203012222333344", "09/12/2026", "Rp 3.000.000"],
]
WIDTHS = [30, 150, 130, 80, 110]


def draw_table(page, top, rows):
    y = top
    for r in rows:
        x = 50
        for w, text in zip(WIDTHS, r):
            rect = pymupdf.Rect(x, y, x + w, y + 20)
            page.draw_rect(rect, color=(0, 0, 0), width=0.6)
            page.insert_textbox(rect + (3, 4, -3, 0), text, fontname="helv", fontsize=9)
            x += w
        y += 20
    return y


def make_sample(path):
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((50, 60), "Daftar Tunggakan Pajak", fontname="hebo", fontsize=14)
    p1.insert_textbox(pymupdf.Rect(50, 75, 545, 120), "Berikut daftar wajib pajak yang menerima surat teguran "
                      "pada bulan Desember. Mohon ditindaklanjuti sesuai ketentuan.", fontname="helv", fontsize=10)
    draw_table(p1, 130, [HEAD] + ROWS[:2])
    logo = os.path.join(TMP, "logo.png")
    Image.new("RGB", (120, 60), (30, 90, 160)).save(logo)
    p1.insert_image(pymupdf.Rect(430, 30, 545, 70), filename=logo)
    annot = p1.add_freetext_annot(pymupdf.Rect(50, 250, 300, 270), "Catatan JSPN: prioritas", fontsize=10)
    annot.update()
    p2 = doc.new_page()
    draw_table(p2, 60, [HEAD] + ROWS[2:])
    p2.insert_text((50, 200), "Jumlah\t\tRp 17.500.000", fontname="helv", fontsize=10)
    p3 = doc.new_page()
    p3.insert_image(pymupdf.Rect(50, 50, 545, 400), filename=logo)  # halaman hasil scan: gambar saja
    doc.save(path)


def test_images():
    src = os.path.join(TMP, "contoh.pdf")
    make_sample(src)
    doc = pymupdf.open(src)
    out = os.path.join(TMP, "gambar")
    os.makedirs(out)
    r = C.to_images(doc, [0, 1], out, "contoh", "png", 150)
    assert [os.path.basename(f) for f in r.files] == ["contoh_hal001.png", "contoh_hal002.png"], r.files
    im = Image.open(r.files[0])
    assert abs(im.width - 595 * 150 / 72) < 3, im.size
    r2 = C.to_images(doc, [0], out, "contoh", "jpg", 96)
    assert r2.files[0].endswith(".jpg") and Image.open(r2.files[0]).width < im.width
    r3 = C.to_images(doc, [0], out, "contoh", "png", 150)
    assert r3.files[0].endswith("contoh_hal001 (2).png"), "berkas lama tidak boleh tertimpa"
    print("OK gambar: PNG dan JPG, resolusi sesuai, berkas lama tidak tertimpa")


def test_word():
    from docx import Document as Docx
    src = os.path.join(TMP, "contoh.pdf")
    doc = pymupdf.open(src)
    out = os.path.join(TMP, "contoh.docx")
    steps = []
    r = C.to_word(doc, [0, 1, 2], out, progress=lambda d, t, m: steps.append((d, t)))
    assert os.path.getsize(out) > 5000 and r.scan_pages == [2]
    d = Docx(out)
    body = "\n".join(p.text for p in d.paragraphs)
    cells = [c.text.strip() for t in d.tables for row in t.rows for c in row.cells]
    assert "Daftar Tunggakan Pajak" in body, body[:200]
    assert "PT Maju Jaya" in cells and "Siti Rahma" in cells, cells[:12]
    assert "Catatan JSPN" in body + " ".join(cells), "anotasi kotak teks harus ikut terbawa"
    assert len(d.inline_shapes) >= 1, "gambar harus ikut terbawa"
    assert steps and steps[-1][0] == steps[-1][1], "progres harus sampai selesai"
    # Kop surat (judul dengan logo di sampingnya) tidak boleh mendorong isi ke halaman baru.
    first = d.paragraphs[0]._p.getparent()
    assert "w:cols w:num=\"2\"" not in first.xml, "kop surat tidak boleh dijadikan dua kolom"
    # Tautan surel: pdf2docx menaruh w:hyperlink di dalam w:r sehingga teksnya hilang di Word.
    import re
    import zipfile
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import test_editing as TE
    sig = os.path.join(TMP, "ttd.pdf")
    TE.make_signatures(sig)
    out2 = os.path.join(TMP, "ttd.docx")
    C.to_word(pymupdf.open(sig), [0], out2)
    xml = zipfile.ZipFile(out2).read("word/document.xml").decode()
    assert "<w:hyperlink" in xml and not re.search(r"<w:r>(?:(?!</w:r>).)*<w:hyperlink", xml), "tautan bersarang"
    assert Docx(out2) is not None and xml.count("markathing.id@gmail.com") == 2
    print("OK Word: judul, paragraf, tabel, gambar, anotasi, kop surat, dan tautan surel terbawa")


def test_excel():
    from openpyxl import load_workbook
    src = os.path.join(TMP, "contoh.pdf")
    doc = pymupdf.open(src)
    out = os.path.join(TMP, "contoh.xlsx")
    r = C.to_excel(doc, [0, 1, 2], out, combine=True)
    assert r.tables == 2 and r.scan_pages == [2], (r.tables, r.scan_pages)
    ws = load_workbook(out)["Hasil"]
    values = [[c.value for c in row] for row in ws.iter_rows()]
    table = [v for v in values if v and v[1] and v[1] != "Nama Wajib Pajak" and isinstance(v[0], int)]
    assert [v[1] for v in table] == ["PT Maju Jaya", "CV Sinar Abadi", "Budi Santoso", "Siti Rahma"], values
    headers = [v for v in values if v and v[1] == "Nama Wajib Pajak"]
    assert len(headers) == 1, "judul tabel di halaman 2 tidak boleh terulang"
    assert all(isinstance(v[2], str) and len(v[2]) == 16 for v in table), "NIK harus tetap teks utuh"
    assert table[0][4] == 12500000 and table[1][4] == 1250000.5, [v[4] for v in table]
    assert table[0][3].year == 2026 and table[0][3].day == 6, "tanggal dd/mm/yyyy"
    assert ws.freeze_panes == "A2"
    C.to_excel(doc, [1], os.path.join(TMP, "per_hal.xlsx"), combine=False)
    wb = load_workbook(os.path.join(TMP, "per_hal.xlsx"))
    assert wb.sheetnames == ["Hal 2"], wb.sheetnames
    # Halaman tanpa tabel bergaris: baris teks dipecah di celah lebar.
    plain = pymupdf.open()
    pg = plain.new_page()
    pg.insert_text((50, 80), "Kode", fontname="helv", fontsize=10)
    pg.insert_text((200, 80), "Jumlah", fontname="helv", fontsize=10)
    pg.insert_text((50, 95), "A-01", fontname="helv", fontsize=10)
    pg.insert_text((200, 95), "1.250.000", fontname="helv", fontsize=10)
    r3 = C.to_excel(plain, [0], os.path.join(TMP, "teks.xlsx"))
    rows = [[c.value for c in row] for row in load_workbook(os.path.join(TMP, "teks.xlsx"))["Hasil"].iter_rows()]
    assert r3.text_pages == [0] and ["A-01", 1250000] in rows, rows
    print("OK Excel: tabel bersambung digabung, NIK tetap teks, rupiah dan tanggal jadi angka, teks tanpa garis")


if __name__ == "__main__":
    test_images()
    test_word()
    test_excel()
    print("SEMUA UJI KONVERSI LULUS")
