"""Uji otomatis operasi edit. Jalankan: python tests/test_editing.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pymupdf
from PIL import Image

import core
import editing as E
import test_core as T

TMP = tempfile.mkdtemp(prefix="primedf_edit_")


def fresh(n=3):
    path = os.path.join(TMP, f"doc{n}.pdf")
    T.make_text_pdf(path, n)
    return path


def test_open_save_undo():
    path = fresh()
    d = E.Document.open(path)
    assert not d.dirty
    with d.op("kotak"):
        E.add_shape(d.doc[0], "kotak", (100, 400, 200, 450))
    with d.op("teks"):
        E.add_text_box(d.doc[0], (300, 300), "Halo\nDunia", 14, "#2F5E18")
    assert d.dirty and len(list(d.doc[0].annots())) == 2
    d.undo()
    assert len(list(d.doc[0].annots())) == 1 and d.can_redo()
    d.redo()
    assert len(list(d.doc[0].annots())) == 2
    d.save()
    assert not d.dirty
    again = pymupdf.open(path)
    assert len(list(again[0].annots())) == 2
    again.close()
    d.undo()
    assert d.dirty, "mengurungkan sesudah simpan harus menandai dokumen berubah"
    d.close()
    print("OK buka, simpan menimpa berkas yang sama, urungkan/ulangi")


def test_failed_op_rolls_back():
    d = E.Document.open(fresh())
    try:
        with d.op("gagal"):
            E.add_shape(d.doc[0], "kotak", (10, 10, 50, 50))
            raise RuntimeError("sengaja")
    except RuntimeError:
        pass
    assert len(list(d.doc[0].annots())) == 0 and not d.dirty
    d.close()
    print("OK langkah gagal dibatalkan otomatis")


def test_all_tools_on_rotated_page():
    d = E.Document.open(fresh())
    page = d.doc[1]  # halaman ini diputar 90 derajat
    assert page.rotation == 90
    img = os.path.join(TMP, "ttd.png")
    Image.new("RGB", (300, 120), (30, 60, 30)).save(img)
    with d.op("semua"):
        E.add_text_box(page, (400, 300), "Teks tegak", 12)
        E.add_image(page, E.default_image_rect(page, (500, 350), img), img)
        E.whiteout(page, (50, 50, 120, 80))
        E.add_shape(page, "elips", (100, 300, 200, 360))
        E.add_line(page, (100, 400), (300, 450), arrow=True)
        E.add_ink(page, [(100, 500), (150, 520), (200, 500)])
        E.add_note(page, (60, 60), "catatan")
    kinds = sorted(a.type[1] for a in page.annots())
    assert kinds == ["Circle", "FreeText", "Ink", "Line", "Square", "Text"], kinds
    assert sum(E.is_whiteout(a) for a in page.annots()) == 1
    ft = [a for a in page.annots() if a.type[1] == "FreeText"][0]
    disp = E.to_display_rect(page, ft.rect)
    assert abs(disp.x0 - 400) < 1 and abs(disp.y0 - 300) < 1, disp
    assert E.annot_at(page, E.to_page_point(page, (405, 305))).type[1] == "FreeText"
    with d.op("pindah"):
        assert E.move_annot(page, ft, 50, 20)
    disp2 = E.to_display_rect(page, page.load_annot(ft.xref).rect)
    assert abs(disp2.x0 - 450) < 1 and abs(disp2.y0 - 320) < 1, disp2
    with d.op("ubah teks"):
        E.edit_text_box(page, page.load_annot(ft.xref), "Sudah diubah", 16)
    assert page.load_annot(ft.xref).info["content"] == "Sudah diubah"
    page.get_pixmap(dpi=50).save(os.path.join(TMP, "rotasi.png"))
    d.close()
    print(f"OK semua alat bekerja di halaman berputar (gambar: {TMP})")


def test_selection_markup_copy():
    d = E.Document.open(fresh())
    page = d.doc[0]
    words = E.page_words(page)
    a = page.search_for("Budi")[0]
    b = page.search_for("Santoso")[0]
    sel = E.words_between(page, a.tl + (1, 1), b.br - (1, 1), words)
    assert E.words_text(sel) == "Budi Santoso", E.words_text(sel)
    multi = E.words_between(page, a.tl, page.search_for("3201012345670001")[0].br, words)
    assert E.words_text(multi).startswith("Budi Santoso\nNIK:"), E.words_text(multi)
    with d.op("stabilo"):
        for kind in E.MARKUP_KINDS:
            E.add_markup(page, kind, [w[:4] for w in sel])
    assert len(list(page.annots())) == 3
    d.close()
    print("OK pilih teks lintas baris, salin, stabilo, garis bawah, coret")


SERIF = next((p for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "C:/Windows/Fonts/times.ttf")
              if os.path.exists(p)), None)


def plain(text: str) -> str:
    """Times New Roman di Windows memetakan spasi ke U+00A0 saat teks diambil dari PDF."""
    return text.replace("\xa0", " ")


def make_letter(path):
    """Surat dengan huruf tertanam yang dipangkas (subset), seperti PDF dari Word."""
    d = pymupdf.open()
    p = d.new_page(width=595, height=842)
    p.insert_font(fontname="srf", fontfile=SERIF)
    p.insert_textbox(pymupdf.Rect(72, 80, 400, 200),
                     "Kepada Yth. Bapak Budi Santoso\nDi tempat, Cianjur. Ini paragraf kedua yang cukup panjang "
                     "untuk dibungkus otomatis oleh pembuat dokumen.", fontname="srf", fontsize=12,
                     color=(0.1, 0.1, 0.5))
    p.insert_textbox(pymupdf.Rect(72, 300, 400, 330), "Hormat kami, Kantor Pelayanan Pajak", fontname="helv",
                     fontsize=11)
    d.subset_fonts()
    d.save(path)


def test_text_blocks():
    path = os.path.join(TMP, "surat.pdf")
    make_letter(path)
    d = E.Document.open(path)
    page = d.doc[0]
    blocks = E.text_blocks(page)
    assert len(blocks) == 2, [b.text for b in blocks]
    para = E.block_at(blocks, page.search_for("Cianjur")[0].tl + (1, 1))
    assert para.text.startswith("Kepada Yth. Bapak Budi Santoso\nDi tempat"), ascii(para.text[:60])
    assert "dibungkus otomatis oleh" in para.text and "\n" not in para.text.split("\n", 1)[1], \
        "baris yang terbungkus otomatis harus disambung kembali menjadi satu paragraf"
    with d.op("edit paragraf"):
        choice = E.replace_text_block(page, para, para.text.replace("Budi Santoso", "Andi Wijaya Kusuma"))
    assert "(pengganti)" not in choice.label, f"huruf yang sama harus ditemukan di komputer ini: {choice.label}"
    d.fonts_added = True
    txt = plain(page.get_text("text"))
    assert "Andi Wijaya Kusuma" in txt and "Budi Santoso" not in txt and "Hormat kami" in txt
    new_blocks = E.text_blocks(page)
    edited = E.block_at(new_blocks, page.search_for("Andi")[0].tl + (1, 1))
    assert abs(edited.size - para.size) < 0.1 and abs(edited.bbox.x0 - para.bbox.x0) < 1.5, (edited, para)
    assert all(abs(a - b) < 0.02 for a, b in zip(edited.color, para.color))
    closing = [b for b in new_blocks if b.text.startswith("Hormat")][0]
    with d.op("pindah blok"):
        E.replace_text_block(page, closing, closing.text, (72, 500, 400, 530))
    moved = [b for b in E.text_blocks(page) if b.text.startswith("Hormat")][0]
    assert abs(moved.bbox.y0 - 500) < 4, moved.bbox
    with d.op("hapus blok"):
        assert E.replace_text_block(page, moved, "") is None
    assert "Hormat" not in page.get_text("text")
    out = os.path.join(TMP, "surat_edit.pdf")
    d.save(out)
    assert os.path.getsize(out) < 200_000, "huruf yang disematkan harus dipangkas saat disimpan"
    assert "Andi Wijaya Kusuma" in plain(pymupdf.open(out)[0].get_text("text"))
    pymupdf.open(out)[0].get_pixmap(dpi=60).save(os.path.join(TMP, "surat_edit.png"))
    d.undo()
    d.undo()
    assert "Hormat kami" in d.doc[0].get_text("text")
    assert E.family_key("ABCDEF+TimesNewRomanPS-BoldMT") == "timesnewroman"
    assert E.family_key("Calibri,Bold") == "calibri" and E.family_key("DejaVu Serif Book") == "dejavuserif"
    d.close()
    print(f"OK edit paragraf di tempat (huruf: {choice.label}), pindah blok, hapus blok, simpan ringkas")


def make_signatures(path):
    """Dua kolom tanda tangan rata tengah dalam satu BT, seperti tabel tanpa garis dari Word,
    dengan surel biru bergaris bawah dan bertautan di atas nama hitam."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_font(fontname="helv")
    page.insert_text((0, -50), " ", fontname="helv")
    L = lambda t: pymupdf.get_text_length(t, "helv", 11)
    body = "BT /helv 11 Tf\n"
    for y, t, c in ((700, "markathing.id@gmail.com", "0 0.4 0.8 rg"), (686, "Wannanda Azhar Saputra", "0 0 0 rg")):
        for cx in (150, 430):
            body += f"{c} 1 0 0 1 {cx - L(t) / 2:.2f} {y} Tm ({t}) Tj\n"
    doc.update_stream(page.get_contents()[0], (body + "ET\n").encode())
    page = doc.reload_page(page)
    page.insert_textbox(pymupdf.Rect(72, 200, 400, 300), "Dengan ini kami memberikan kuasa kepada pihak yang "
                        "namanya tersebut di atas untuk mewakili perusahaan dalam seluruh proses pengadaan.",
                        fontname="helv", fontsize=11)
    for w in page.search_for("markathing.id@gmail.com"):
        page.draw_line((w.x0, w.y1 - 1.2), (w.x1, w.y1 - 1.2), color=(0, 0.4, 0.8), width=0.6)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": w, "uri": "mailto:markathing.id@gmail.com"})
    doc.save(path)


def test_columns():
    path = os.path.join(TMP, "ttd.pdf")
    make_signatures(path)
    doc = pymupdf.open(path)
    assert len(doc[0].get_text("dict")["blocks"]) == 2, "uji harus memuat dua kolom dalam satu blok MuPDF"
    blocks = E.text_blocks(doc[0])
    sig = [b for b in blocks if "markathing" in b.text]
    assert len(sig) == 2 and all(b.text == "markathing.id@gmail.com\nWannanda Azhar Saputra" for b in sig), sig
    for b in sig:
        email, name = b.paras
        assert len(b.decor) == 1 and email.runs[0][1].underline and not name.runs[0][1].underline
        assert email.runs[0][1].color != "#000000" and name.runs[0][1].color == "#000000"
    para = [b for b in blocks if "kuasa" in b.text][0]
    assert "\n" not in para.text, "baris paragraf yang terbungkus harus disambung dengan spasi"
    left = min(sig, key=lambda b: b.bbox.x0)
    E.replace_text_block(doc[0], left, "info@markathing.id\nWannanda A. Saputra")
    words = doc[0].get_text("words")
    assert any(w[4] == "info@markathing.id" for w in words)
    assert any(w[4] == "markathing.id@gmail.com" and w[0] > 300 for w in words), "kolom kanan harus tetap utuh"
    assert any(w[4] == "Azhar" and w[0] > 300 for w in words), "kolom kanan harus tetap utuh"
    spans = {s["text"]: s["color"] for b in doc[0].get_text("dict")["blocks"] for l in b["lines"] for s in l["spans"]}
    assert spans["Wannanda A. Saputra"] == 0 and spans["info@markathing.id"] != 0, "warna per baris dipertahankan"
    assert len(doc[0].get_links()) == 2
    right = [b for b in E.text_blocks(doc[0]) if "gmail" in b.text][0]
    E.replace_text_block(doc[0], right, right.text, new_display_rect=pymupdf.Rect(right.bbox) + (0, 300, 0, 300))
    moved = [l for l in doc[0].get_links() if l["from"].y0 > 400]
    assert len(moved) == 1, "tautan ikut berpindah bersama teksnya"
    rules = [d["rect"] for d in doc[0].get_drawings() if d["rect"].height < 2]
    assert len(rules) == 2 and any(r.y0 > 400 for r in rules), "garis bawah ikut berpindah, tidak tertinggal"
    print("OK dua kolom dalam satu blok, warna per baris, garis bawah, dan tautan")


def test_rich_text():
    from dataclasses import replace as rp
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(72, 100, 420, 200), "Paragraf contoh untuk format teks kaya.\nBaris kedua.",
                        fontname="helv", fontsize=11)
    block = [b for b in E.text_blocks(page) if "contoh" in b.text][0]
    base = block.paras[0].runs[0][1]
    S = lambda **k: rp(base, **k)
    paras = [E.Para(0, [("Kata ", S()), ("tebal", S(bold=True)), (" dan ", S()), ("miring", S(italic=True)),
                        (" ", S()), ("garis", S(underline=True)), (" ", S()), ("coret", S(strike=True)),
                        (" ", S()), ("biru", S(color="#0066cc")), (" ", S()), ("stabilo", S(highlight="#ffff00")),
                        (" x", S()), ("2", S(script=1)), (" ", S()), ("besar", S(size=16))]),
             E.Para(1, [("Tengah", S())])]
    E.replace_text_block(page, block, paras=paras)

    def runs_of(pg):
        b = [b for b in E.text_blocks(pg) if "tebal" in b.text][0]
        return b, {t.strip(): st for p in b.paras for t, st in p.runs if t.strip()}

    b2, got = runs_of(page)
    assert got["tebal"].bold and not got["Kata"].bold, got
    assert got["miring"].italic and got["garis"].underline and got["coret"].strike, got
    assert got["biru"].color == "#0066cc" and got["stabilo"].highlight == "#ffff00", got
    assert abs(got["besar"].size - 16) < 0.2 and got["2"].script == 1, got
    assert b2.paras[-1].align == 1 and b2.paras[-1].text == "Tengah"
    assert abs(b2.bbox.y0 - block.bbox.y0) < 3, "garis dasar baris pertama tetap di tempat"
    # Penyuntingan kedua tidak boleh meninggalkan stabilo, garis, atau teks ganda.
    E.replace_text_block(page, b2, paras=b2.paras)
    fills = [d for d in page.get_drawings() if d.get("fill") and d["fill"][2] < 0.1]
    assert len(fills) == 1, fills
    assert page.get_text().count("tebal") == 1
    b3, got3 = runs_of(page)
    assert got3["coret"].strike and got3["garis"].underline and got3["stabilo"].highlight == "#ffff00"
    # Spasi baris pada paragraf berukuran seragam: 2,0 tertulis dan terbaca kembali, dan bertahan
    # saat blok disunting ulang tanpa perubahan.
    pg = doc.new_page()
    pg.insert_textbox(pymupdf.Rect(72, 100, 300, 300), "Paragraf contoh yang cukup panjang supaya terbungkus "
                      "menjadi beberapa baris di dalam kotak teks ini.", fontname="helv", fontsize=11)
    pb = E.text_blocks(pg)[0]
    E.replace_text_block(pg, rp(pb, lineheight=2.0), paras=pb.paras)
    pb2 = E.text_blocks(pg)[0]
    assert pb2.lineheight and abs(pb2.lineheight - 2.0) < 0.05 and pb2.text == pb.text, (pb2.lineheight, pb2.text)
    E.replace_text_block(pg, pb2, paras=pb2.paras)
    pb3 = E.text_blocks(pg)[0]
    assert abs(pb3.bbox.y0 - pb2.bbox.y0) < 0.5 and abs(pb3.bbox.y1 - pb2.bbox.y1) < 0.5, "sunting ulang tidak menggeser"
    # Rata kanan-kiri: kata-kata yang direnggangkan tetap terbaca sebagai satu paragraf utuh.
    jp = [rp(p, align=3) for p in pb3.paras]
    E.replace_text_block(pg, pb3, paras=jp)
    jb = E.text_blocks(pg)
    assert len(jb) == 1 and jb[0].text == pb.text and jb[0].paras[0].align == 3, [(b.text, b.paras[0].align) for b in jb]
    # Halaman berputar: teks hasil edit tetap di posisi dan arah teks aslinya.
    page2 = doc.new_page()
    page2.insert_text((72, 120), "Teks di halaman berputar", fontname="helv", fontsize=11)
    page2.set_rotation(90)
    blk = E.text_blocks(page2)[0]
    E.replace_text_block(page2, blk, "Teks sudah diubah")
    nb = E.text_blocks(page2)[0]
    assert nb.text == "Teks sudah diubah" and abs(nb.bbox.x0 - blk.bbox.x0) < 3 and abs(nb.bbox.y0 - blk.bbox.y0) < 3, \
        (nb.text, nb.bbox, blk.bbox)
    print("OK format per kata: tebal, miring, garis bawah, coret, warna, stabilo, superskrip, ukuran, perataan, "
          "spasi baris, sunting ulang, halaman berputar")


def test_images():
    d = pymupdf.open()
    logo = os.path.join(TMP, "logo.png")
    Image.new("RGBA", (200, 100), (200, 30, 30, 160)).save(logo)
    bg = os.path.join(TMP, "latar.jpg")
    Image.new("RGB", (600, 800), (230, 230, 250)).save(bg)
    p1 = d.new_page()
    p1.insert_image(p1.rect, filename=bg)
    lx = p1.insert_image(pymupdf.Rect(300, 400, 500, 500), filename=logo)
    p2 = d.new_page()
    p2.insert_image(pymupdf.Rect(50, 50, 250, 150), xref=lx)
    p2.set_rotation(90)
    path = os.path.join(TMP, "gambar.pdf")
    d.save(path)
    doc = E.Document.open(path)
    page = doc.doc[0]
    items = E.image_items(page)
    assert len(items) == 2
    it = E.image_at(items, (350, 450))
    assert it.xref == lx, "titik di atas logo harus memilih logo, bukan latar"
    with doc.op("pindah"):
        page = E.move_image(page, it, (100, 100, 300, 250))
    after = E.image_items(page)
    small = min(after, key=lambda i: i.bbox.get_area())
    assert abs(small.bbox.x0 - 100) < 1 and abs(small.bbox.y1 - 250) < 1, small.bbox
    saved = E.save_image(doc.doc, small.xref, os.path.join(TMP, "logo_keluar"))
    assert saved.endswith(".png") and Image.open(saved).mode == "RGBA"
    with doc.op("hapus"):
        page = E.remove_image(page, small.xref)
    assert len(E.image_items(page)) == 1
    p2 = doc.doc[1]
    assert len(E.image_items(p2)) == 1, "logo yang sama di halaman lain harus tetap ada"
    it2 = E.image_items(p2)[0]
    with doc.op("ganti"):
        p2 = E.replace_image(p2, it2, bg)
    assert len(E.image_items(p2)) == 1
    with doc.op("pindah di halaman berputar"):
        p2 = E.move_image(p2, E.image_items(p2)[0], (400, 300, 600, 400))
    disp = E.to_display_rect(p2, E.image_items(p2)[0].bbox)
    assert abs(disp.x0 - 400) < 1 and abs(disp.y0 - 300) < 1, disp
    doc.close()
    print("OK pilih, pindah, simpan, ganti, dan hapus gambar; halaman lain tidak terpengaruh")


def test_clear_area():
    d = E.Document.open(fresh())
    page = d.doc[0]
    r = page.search_for("NPWP: 01.234.567.8-901.000")[0]
    with d.op("hapus area"):
        E.clear_area(page, (r.x0 - 1, r.y0 - 1, r.x1 + 1, r.y1 + 1))
    txt = page.get_text("text")
    assert "01.234.567.8" not in txt and "Budi Santoso" in txt
    assert not list(page.annots()), "tidak boleh meninggalkan anotasi"
    path = os.path.join(TMP, "rapat.pdf")
    make_letter(path)
    d2 = E.Document.open(path)
    p2 = d2.doc[0]
    r = p2.search_for("Cianjur")[0]
    E.clear_area(p2, (r.x0 - 1, r.y0 - 1, r.x1 + 1, r.y1 + 1))
    t2 = plain(p2.get_text("text"))
    assert "Cianjur" not in t2, t2
    # Letak pemenggalan baris bergantung pada huruf serif yang ada (DejaVu di Linux, Times di Windows).
    assert "Kepada Yth. Bapak Budi Santoso" in t2 and "panjang untuk" in t2 and "dibungkus otomatis" in t2, \
        "baris di atas dan di bawah area tidak boleh terpotong: " + ascii(t2)
    d2.close()
    d.close()
    print("OK hapus isi area tanpa kotak hitam")


def test_pages_and_search():
    d = E.Document.open(fresh(4))
    other = fresh(2)
    with d.op("halaman"):
        E.rotate_pages(d.doc, [0], 90)
        E.insert_pdf(d.doc, other, 1)
        E.insert_blank(d.doc, 0)
        E.move_page(d.doc, 3, 0)
    assert d.doc.page_count == 7
    with d.op("hapus"):
        E.delete_pages(d.doc, [0, 1])
    assert d.doc.page_count == 5
    try:
        E.delete_pages(d.doc, range(5))
        raise AssertionError("harus ditolak")
    except ValueError:
        pass
    hits = E.search(d.doc, "budi santoso")
    assert len(hits) == 5, hits
    out = os.path.join(TMP, "ekstrak.pdf")
    assert E.extract_pages(d.doc, [0, 2], out) == 2
    d.close()
    print("OK putar, sisip PDF, halaman kosong, pindah, hapus, ekstrak, cari")


def test_password_and_metadata():
    path = fresh()
    d = E.Document.open(path)
    locked = os.path.join(TMP, "terkunci.pdf")
    d.save(locked, user_pw="rahasia")
    assert d.path == os.path.abspath(path), "simpan dengan password menghasilkan salinan"
    try:
        E.Document.open(locked)
        raise AssertionError("harus minta password")
    except core.PasswordDiperlukan:
        pass
    d2 = E.Document.open(locked, "rahasia")
    with d2.op("anotasi"):
        E.add_note(d2.doc[0], (50, 50), "x")
    d2.save()
    assert pymupdf.open(locked).needs_pass, "Simpan biasa mempertahankan password"
    plain = os.path.join(TMP, "terbuka.pdf")
    d2.save(plain, remove_password=True)
    assert not pymupdf.open(plain).needs_pass
    with d2.op("metadata"):
        E.clean_metadata(d2.doc)
    assert not d2.doc.metadata.get("author")
    d.close()
    d2.close()
    print("OK tambah, pertahankan, dan hapus password; bersihkan metadata")


if __name__ == "__main__":
    test_open_save_undo()
    test_failed_op_rolls_back()
    test_all_tools_on_rotated_page()
    test_selection_markup_copy()
    test_text_blocks()
    test_columns()
    test_rich_text()
    test_images()
    test_clear_area()
    test_pages_and_search()
    test_password_and_metadata()
    print("SEMUA UJI EDIT LULUS")
