"""Uji fitur 0.4.0: tanda tangan digital bersertifikat dan perbandingan dokumen."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

import pymupdf  # noqa: E402

import compare as C  # noqa: E402
import forms as F  # noqa: E402
import signing as S  # noqa: E402


def make_doc() -> bytes:
    doc = pymupdf.open()
    for rot in (0, 90, 180, 270):
        p = doc.new_page(width=595, height=842)
        p.set_rotation(rot)
        p.insert_text(pymupdf.Point(72, 100) * p.derotation_matrix, f"Halaman putaran {rot}", fontsize=14,
                      rotate=p.rotation)
    return doc.tobytes()


def test_ids():
    d = S.create_id("Budi Santoso", "budi@contoh.id", "KPP Pratama Cianjur", "rahasia123")
    assert d.made_here and d.self_signed and os.path.exists(d.path)
    assert [x.name for x in S.list_ids()] == ["Budi Santoso"]
    for bad in ("", "salah123"):
        try:
            S.load_signer(d, bad)
            raise AssertionError("password salah seharusnya ditolak")
        except ValueError:
            pass
    try:
        S.create_id("X", "", "", "12345")
        raise AssertionError("password pendek seharusnya ditolak")
    except ValueError:
        pass
    # Impor: berkas PFX dari luar hanya dicatat lokasinya.
    tmp = tempfile.mkdtemp()
    outside = os.path.join(tmp, "dari_psre.p12")
    with open(d.path, "rb") as src, open(outside, "wb") as dst:
        dst.write(src.read())
    imported = S.import_id(outside, "rahasia123")
    assert not imported.made_here and len(S.list_ids()) == 2
    S.forget_id(imported)
    assert os.path.exists(outside) and len(S.list_ids()) == 1  # berkas milik pengguna tidak dihapus
    print("ID digital: OK")
    return d


def test_sign_and_verify(d):
    signer = S.load_signer(d, "rahasia123")
    data = make_doc()
    doc = pymupdf.open("pdf", data)
    for pno in range(4):
        spec = S.SignSpec(pno=pno, rect=S.default_rect(doc[pno]), reason=S.REASONS[0], location="Cianjur")
        data = S.sign(data, d, signer, spec, S.next_field_name(doc))
        doc = pymupdf.open("pdf", data)
    assert S.signed_count(doc) == 4
    # Tampilan tanda tangan tegak dan berada di pojok kanan bawah pada setiap putaran halaman.
    for pno in range(4):
        page = doc[pno]
        name, rect, signed = F.signature_fields(page)[0]
        assert signed and rect.x1 > page.rect.width * 0.6 and rect.y1 > page.rect.height * 0.7, (pno, rect)
        words = [w for w in page.get_text("words") if w[4] == "Budi"]
        assert words, f"teks tampilan tidak terbaca di halaman {pno}"
        # Arah baris tampilan harus sama dengan teks halaman yang tegak.
        lines = [line for blk in page.get_text("dict")["blocks"] for line in blk.get("lines", [])]
        upright = [ln["dir"] for ln in lines if any("Halaman" in sp["text"] for sp in ln["spans"])][0]
        dirs = [ln["dir"] for ln in lines if any("Budi" in sp["text"] for sp in ln["spans"])]
        assert dirs and all(abs(dx - upright[0]) < 0.01 and abs(dy - upright[1]) < 0.01 for dx, dy in dirs), \
            (pno, dirs, upright)
    statuses = S.verify(data)
    assert len(statuses) == 4 and all(st.level == "sah" for st in statuses), [st.level for st in statuses]
    assert statuses[-1].changes == "tidak_ada" and statuses[0].changes == "diizinkan"
    assert statuses[0].signer == "Budi Santoso" and statuses[0].reason == S.REASONS[0] and statuses[0].pno == 0

    # Tanda tangan tak tampak.
    hidden = S.sign(make_doc(), d, signer, S.SignSpec(rect=None, reason=""), "Tanda_tangan_1")
    assert S.verify(hidden)[0].level == "sah" and F.signature_fields(pymupdf.open("pdf", hidden)[0]) == []

    # Disimpan ulang oleh aplikasi biasa: tanda tangan menjadi tidak sah.
    t = pymupdf.open("pdf", data)
    t[0].insert_text((72, 300), "diubah")
    assert all(st.level == "rusak" for st in S.verify(t.tobytes(garbage=3)))

    # Di komputer lain: utuh tetapi belum dipercaya, sampai sertifikatnya dipercayai.
    os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
    other = S.verify(data)
    assert all(st.level == "belum_dipercaya" for st in other)
    S.trust_certificate(other[0].cert)
    assert all(st.level == "sah" for st in S.verify(data))
    print("tanda tangan dan verifikasi: OK")


def test_existing_field(d):
    signer = S.load_signer(d, "rahasia123") if os.path.exists(d.path) else None
    if signer is None:
        return
    doc = pymupdf.open()
    page = doc.new_page()
    w = pymupdf.Widget()
    w.field_type, w.field_name, w.rect = pymupdf.PDF_WIDGET_TYPE_SIGNATURE, "TTD_Kepala", pymupdf.Rect(300, 600, 540, 680)
    page.add_widget(w)
    data = doc.tobytes()
    name, rect, signed = F.signature_fields(pymupdf.open("pdf", data)[0])[0]
    assert name == "TTD_Kepala" and not signed
    out = S.sign(data, d, signer, S.SignSpec(pno=0, rect=rect, existing=True), name)
    st = S.verify(out)
    assert len(st) == 1 and st[0].field == "TTD_Kepala" and st[0].intact
    print("kolom tanda tangan yang sudah ada: OK")


def test_compare():
    def mk(pages):
        doc = pymupdf.open()
        for text in pages:
            doc.new_page().insert_textbox(pymupdf.Rect(72, 72, 520, 700), text, fontsize=11)
        return doc
    old = mk(["Surat teguran nomor ST-12/2026. Utang pajak sebesar Rp 12.500.000.", "Rincian sanksi administrasi."])
    new = mk(["Surat teguran nomor ST-14/2026. Utang pajak sebesar Rp 15.750.000.", "Rincian sanksi.", "Lampiran."])
    report, s = C.build_report(old, new, "lama.pdf", "baru.pdf")
    assert report.page_count == 1 + 3 and s["pages_old"] == 2 and s["pages_new"] == 3
    assert s["changes"] >= 3 and s["removed"] >= 3 and s["added"] >= 3
    first = report[1]
    contents = [a.info["content"] for a in first.annots()]
    assert any("12.500.000" in c and "15.750.000" in c for c in contents), contents
    assert "Hasil perbandingan dokumen" in report[0].get_text()
    same, s2 = C.build_report(old, mk(["surat TEGURAN nomor ST-12/2026. Utang pajak sebesar Rp 12.500.000.",
                                       "Rincian sanksi administrasi."]), "a", "b", ignore_case=True)
    assert s2["changes"] == 0 and "Tidak ada perbedaan teks" in same[0].get_text()
    print("perbandingan dokumen: OK")


if __name__ == "__main__":
    ident = test_ids()
    test_existing_field(ident)
    test_compare()
    test_sign_and_verify(ident)
    print("Semua uji 0.4.0 lulus.")
