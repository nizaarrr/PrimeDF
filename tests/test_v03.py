"""Uji fitur 0.3.0: formulir, izin dokumen, bookmark, tautan, dan potong halaman."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

import pymupdf  # noqa: E402

import bookmarks as B  # noqa: E402
import editing as E  # noqa: E402
import forms as F  # noqa: E402


def make_form(path: str, rotation: int = 0) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 80), "Formulir Permohonan", fontsize=16)

    def add(kind, name, rect, **kw):
        w = pymupdf.Widget()
        w.field_type, w.field_name, w.rect = kind, name, pymupdf.Rect(rect)
        for k, v in kw.items():
            setattr(w, k, v)
        page.add_widget(w)

    add(F.T_TEXT, "nama", (72, 100, 300, 122), text_fontsize=11)
    add(F.T_TEXT, "alamat", (72, 130, 300, 190), field_flags=F.MULTILINE, text_fontsize=10)
    add(F.T_TEXT, "nomor", (72, 200, 200, 222), field_value="TETAP", field_flags=F.READ_ONLY)
    add(F.T_CHECK, "setuju", (72, 232, 88, 248))
    add(F.T_RADIO, "jenis", (72, 260, 88, 276), field_value=False)
    add(F.T_RADIO, "jenis", (120, 260, 136, 276), field_value=False)
    add(F.T_COMBO, "kota", (72, 290, 240, 312), choice_values=["Cianjur", "Bandung", "Bogor"])
    page.set_rotation(rotation)
    doc.save(path)


def test_forms():
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "formulir.pdf")
    make_form(path, rotation=90)
    d = E.Document.open(path)
    page = d.doc[0]
    fields = F.fields(page)
    names = [f.name for f in fields]
    assert set(names) == {"nama", "alamat", "nomor", "setuju", "jenis", "kota"}, names
    # Kotak kolom sudah dalam koordinat tampilan halaman yang diputar.
    nama = next(f for f in fields if f.name == "nama")
    assert nama.rect.width < nama.rect.height and page.rect.contains(nama.rect)
    assert F.field_at(page, nama.rect.tl + (3, 3)).name == "nama"
    assert next(f for f in fields if f.name == "nomor").read_only
    assert next(f for f in fields if f.name == "alamat").multiline

    with d.op("Isi", need=pymupdf.PDF_PERM_FORM):
        F.set_text(d.doc[0], nama.xref, "Budi Santoso")
        chk = next(f for f in F.fields(d.doc[0]) if f.name == "setuju")
        assert F.toggle_check(d.doc[0], chk.xref) is True
        radios = [f for f in F.fields(d.doc[0]) if f.name == "jenis"]
        F.choose_radio(d.doc[0], radios[0].xref)
        F.choose_radio(d.doc[0], radios[1].xref)
        kota = next(f for f in F.fields(d.doc[0]) if f.name == "kota")
        F.set_choice(d.doc[0], kota.xref, "Bandung")
    vals = {(f.name, f.xref): f.value for f in F.fields(d.doc[0])}
    radio_on = [x for (n, x), v in vals.items() if n == "jenis" and F.is_checked(v)]
    assert radio_on == [radios[1].xref], vals  # hanya satu tombol dalam grup yang menyala
    out = os.path.join(tmp, "terisi.pdf")
    d.save(out)
    re = pymupdf.open(out)
    got = {w.field_name: w.field_value for w in re[0].widgets() if w.field_name != "jenis"}
    assert got["nama"] == "Budi Santoso" and got["kota"] == "Bandung" and F.is_checked(got["setuju"]), got
    assert "Budi Santoso" in re[0].get_text()  # tampilan kolom ikut diperbarui
    re.close()

    # Menyimpan menomori ulang objek di memori; kolom dibaca ulang seperti yang dilakukan penampil.
    nama = next(f for f in F.fields(d.doc[0]) if f.name == "nama")
    with d.op("Kosongkan", need=pymupdf.PDF_PERM_FORM):
        n = F.reset(d.doc)
    assert n == 6  # kolom hanya-baca tidak ikut dikosongkan
    left = [(f.name, f.value) for f in F.fields(d.doc[0]) if F.is_checked(f.value) and not f.read_only]
    assert not left, left
    assert "Budi Santoso" not in d.doc[0].get_text()  # tampilan kolom ikut kosong
    d.undo()
    assert next(f for f in F.fields(d.doc[0]) if f.name == "nama").value == "Budi Santoso"
    with d.op("Hapus isi", need=pymupdf.PDF_PERM_FORM):
        F.set_text(d.doc[0], nama.xref, "")
    assert next(f for f in F.fields(d.doc[0]) if f.name == "nama").value in ("", None)
    d.undo()

    with d.op("Ratakan"):
        F.flatten(d.doc)
    assert F.count_fields(d.doc) == 0 and "Budi Santoso" in d.doc[0].get_text()
    d.close()
    print("formulir: OK")


def test_permissions():
    tmp = tempfile.mkdtemp()
    src = os.path.join(tmp, "asli.pdf")
    make_form(src)
    d = E.Document.open(src)
    assert d.denied() == []
    perms = pymupdf.PDF_PERM_ACCESSIBILITY | pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_FORM
    locked = os.path.join(tmp, "terbatas.pdf")
    d.save(locked, owner_pw="pemilik-rahasia", permissions=perms)
    assert d.path == src  # salinan terkunci tidak mengganti berkas yang sedang dibuka
    d.close()

    r = E.Document.open(locked)  # tanpa password pembuka: bisa dibuka siapa saja
    assert not r.allowed(pymupdf.PDF_PERM_COPY) and not r.allowed(pymupdf.PDF_PERM_MODIFY)
    assert r.allowed(pymupdf.PDF_PERM_PRINT) and r.allowed(pymupdf.PDF_PERM_FORM)
    assert "menyalin teks dan gambar" in r.denied()
    try:
        with r.op("Ubah"):
            pass
        raise AssertionError("seharusnya ditolak")
    except E.Dibatasi:
        pass
    with r.op("Isi", need=pymupdf.PDF_PERM_FORM):  # isi formulir tetap diizinkan
        F.set_text(r.doc[0], F.fields(r.doc[0])[0].xref, "Isi boleh")
    r.save()
    again = pymupdf.open(locked)
    assert again.permissions & pymupdf.PDF_PERM_COPY == 0, "batasan harus tetap ada setelah disimpan"
    again.close()
    assert not r.unlock("salah") and r.unlock("pemilik-rahasia") and r.denied() == []
    with r.op("Ubah"):
        r.doc[0].insert_text((72, 400), "Diubah pemilik")
    r.undo()
    r.redo()
    assert r.denied() == []  # izin pemilik bertahan setelah urungkan dan ulangi
    r.close()

    both = os.path.join(tmp, "dua_password.pdf")
    d = E.Document.open(src)
    d.save(both, user_pw="buka", owner_pw="pemilik", permissions=pymupdf.PDF_PERM_ACCESSIBILITY)
    d.close()
    x = pymupdf.open(both)
    assert x.needs_pass and x.authenticate("buka") and x.permissions & pymupdf.PDF_PERM_PRINT == 0
    x.close()
    print("izin dokumen: OK")


def test_bookmarks():
    toc = [[1, "Bab 1", 1], [2, "1.1", 2], [2, "1.2", 3], [1, "Bab 2", 4], [2, "2.1", 5]]
    assert B.subtree_end(toc, 0) == 3 and B.subtree_end(toc, 3) == 5
    new, pos = B.add(toc, 0, "Bab 1A", 3)  # saudara: sesudah seluruh Bab 1
    assert pos == 3 and new[3] == [1, "Bab 1A", 3] and B.valid(new)
    new, pos = B.add(toc, 0, "Pembuka", 1, child=True)
    assert pos == 1 and new[1][0] == 2 and B.valid(new)
    moved, pos = B.move(toc, 3, -1)  # Bab 2 naik beserta anaknya
    assert [r[1] for r in moved] == ["Bab 2", "2.1", "Bab 1", "1.1", "1.2"] and pos == 0
    moved, pos = B.move(toc, 1, 1)
    assert [r[1] for r in moved][:3] == ["Bab 1", "1.2", "1.1"] and pos == 2
    assert B.move(toc, 2, 1) == (toc, 2)  # anak terakhir tidak bisa turun keluar dari induknya
    ind = B.indent(toc, 3)
    assert ind[3][0] == 2 and ind[4][0] == 3 and B.valid(ind)
    assert B.indent(toc, 0) == toc
    out = B.outdent(toc, 1)
    assert out[1][0] == 1 and B.valid(out)
    rest = B.delete(toc, 0)
    assert [r[1] for r in rest] == ["Bab 2", "2.1"] and B.valid(rest)
    assert B.valid(B.delete([[1, "a", 1], [2, "b", 1], [3, "c", 1]], 1))

    doc = pymupdf.open()
    for _ in range(5):
        doc.new_page()
    doc.set_toc(B.indent(toc, 3))
    assert len(doc.get_toc()) == 5
    print("bookmark: OK")


def test_links_and_crop():
    doc = pymupdf.open()
    for rot in (0, 90, 270):
        p = doc.new_page(width=595, height=842)
        p.insert_text((72, 100), "Kunjungi www.pajak.go.id atau kirim ke info@pajak.go.id", fontsize=11)
        p.insert_text((72, 160), "Teks tengah", fontsize=20)
        p.set_rotation(rot)
    del p
    assert F.auto_links(doc) == 6 and F.auto_links(doc) == 0
    for pno in range(3):
        page = doc[pno]
        uris = sorted(link["uri"] for link in F.links(page))
        assert uris == ["https://www.pajak.go.id", "mailto:info@pajak.go.id"], uris
        hit = E.to_display_rect(page, page.search_for("www.pajak.go.id")[0])
        assert F.link_at(page, hit.tl + (2, 2))["uri"] == "https://www.pajak.go.id"
        box = pymupdf.Rect(20, 20, 90, 40)
        F.add_link(page, box, {"kind": "page", "page": 2})
        del page
        page = doc[pno]
        goto = [link for link in F.links(page) if link["kind"] == pymupdf.LINK_GOTO]
        assert len(goto) == 1 and abs(goto[0]["display"] - box) < 0.5 and F.describe(goto[0]) == "Ke halaman 3"
        F.update_link(page, goto[0], {"kind": "uri", "uri": "https://contoh.id"})
        del page
        page = doc[pno]
        assert "https://contoh.id" in [link.get("uri") for link in F.links(page)]
        F.delete_link(page, next(link for link in F.links(page) if link.get("uri") == "https://contoh.id"))
        del page
        assert len(F.links(doc[pno])) == 2

        page = doc[pno]
        hit = E.to_display_rect(page, page.search_for("Teks tengah")[0])
        del page
        assert E.crop_pages(doc, [pno], pymupdf.Rect(hit.x0 - 30, hit.y0 - 30, hit.x1 + 30, hit.y1 + 30)) == 1
        page = doc[pno]
        assert E.is_cropped(page)
        after = E.to_display_rect(page, page.search_for("Teks tengah")[0])
        assert abs(after.x0 - 30) < 1 and abs(after.y0 - 30) < 1, after
        del page
        assert E.crop_pages(doc, [pno], pymupdf.Rect(0, 0, 10, 10)) == 0  # terlalu kecil
        assert E.uncrop_pages(doc, [pno]) == 1 and not E.is_cropped(doc[pno])
    print("tautan dan potong halaman: OK")


if __name__ == "__main__":
    test_forms()
    test_permissions()
    test_bookmarks()
    test_links_and_crop()
    print("Semua uji 0.3.0 lulus.")
