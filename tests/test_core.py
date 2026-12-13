"""Uji otomatis modul inti. Jalankan: python -m pytest tests  (atau python tests/test_core.py)"""
import io, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf
from PIL import Image, ImageDraw, ImageFont
import core

TMP = tempfile.mkdtemp(prefix="primedf_test_")
NIK = "3201012345670001"

def _font(size):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()

def make_text_pdf(path, n=4, rotate_second=True):
    d = pymupdf.open()
    for i in range(n):
        p = d.new_page(width=595, height=842)
        p.insert_text((72, 100), f"Halaman {i+1}. Nama: Budi Santoso", fontsize=12)
        p.insert_text((72, 130), f"NIK: {NIK}", fontsize=12)
        p.insert_text((72, 160), "NPWP: 01.234.567.8-901.000", fontsize=12)
        p.insert_text((72, 190), "NIK spasi 3201 0123 4567 0002 surel budi@contoh.co.id hp 0812-3456-7890", fontsize=10)
        p.insert_text((72, 220), "Teks aman yang tidak boleh hilang: Kantor Pelayanan Pajak", fontsize=12)
    if rotate_second and n > 1:
        d[1].set_rotation(90)
    d.set_metadata({"author": "Penulis Rahasia", "title": "Judul Rahasia"})
    d.save(path)

def scan_image():
    img = Image.new("RGB", (1240, 1754), "white"); dr = ImageDraw.Draw(img); f = _font(28)
    lines = ["SURAT TEGURAN", "Nama Wajib Pajak: PT Contoh Makmur", "NPWP: 01.234.567.8-901.000",
             f"NIK: {NIK}", "Alamat: Jl. Raya Cianjur No. 10", "Telepon: 0812 3456 7890"]
    for k, l in enumerate(lines):
        dr.text((120, 150 + k * 55), l, fill="black", font=f)
    return img

def make_scan_pdf(path, big=False):
    img = scan_image()
    d = pymupdf.open()
    for rot in (0, 90, 270):
        im = img.rotate(rot, expand=True)
        if big:
            im = im.resize((im.width * 2, im.height * 2))
        b = io.BytesIO(); im.save(b, "PNG" if big else "JPEG", **({} if big else {"quality": 85}))
        w, h = (595, 842) if rot % 180 == 0 else (842, 595)
        p = d.new_page(width=w, height=h); p.insert_image(p.rect, stream=b.getvalue()); p.set_rotation(rot)
    d.save(path)

def test_pages():
    a = os.path.join(TMP, "a.pdf"); make_text_pdf(a, 4)
    b = os.path.join(TMP, "b.pdf"); make_text_pdf(b, 3, rotate_second=False)
    refs = [core.PageRef(a, i) for i in range(4)] + [core.PageRef(b, i) for i in range(3)]
    # susun ulang: pindah halaman b1 ke depan, hapus a3, putar a0
    refs = [refs[4]] + refs[:3] + refs[5:]
    refs[1].rotate = 90
    out = os.path.join(TMP, "gabung.pdf")
    assert core.build_pdf(refs, out) == 6
    d = pymupdf.open(out)
    assert "Halaman 1" in d[0].get_text() and d[1].rotation == 90 and d[2].rotation == 90
    d.close()
    groups = core.parse_ranges("1-2, 4, 5-", 6)
    assert groups == [[0, 1], [3], [4, 5]]
    files = core.split_pages(refs, groups, os.path.join(TMP, "pisah"), "dok")
    assert len(files) == 3 and all(os.path.exists(f) for f in files)
    assert core.split_every(7, 3) == [[0, 1, 2], [3, 4, 5], [6]]
    for bad in ("0-2", "3-1", "9", "x"):
        try:
            core.parse_ranges(bad, 6); raise AssertionError(bad)
        except ValueError:
            pass
    print("OK halaman:", [os.path.basename(f) for f in files])

def test_compress():
    src = os.path.join(TMP, "besar.pdf"); make_scan_pdf(src, big=True)
    for preset in core.COMPRESS_PRESETS:
        out = core.suffixed_path(src, "_kompres")
        r = core.compress_pdf(src, out, preset)
        assert r.out and r.after < r.before, preset
        print(f"OK kompres {preset}: {core.human_size(r.before)} -> {core.human_size(r.after)} ({r.saved_pct:.0f}%)")
    small = os.path.join(TMP, "kecil.pdf"); make_text_pdf(small, 1)
    r = core.compress_pdf(small, core.suffixed_path(small, "_kompres"))
    print("OK kompres teks:", r.out is None or r.after < r.before)

def test_ocr():
    src = os.path.join(TMP, "scan.pdf"); make_scan_pdf(src)
    out = core.suffixed_path(src, "_ocr")
    t = time.time()
    r = core.ocr_pdf(src, out, "ind+eng", 300)
    d = pymupdf.open(out)
    for i, p in enumerate(d):
        assert p.search_for(NIK), f"NIK tidak ditemukan di halaman OCR {i}"
        assert p.search_for("Cianjur"), i
    d.close()
    print(f"OK OCR: {r.pages_ocr} halaman, {r.words} kata, {time.time()-t:.1f} dtk, "
          f"{core.human_size(os.path.getsize(src))} -> {core.human_size(os.path.getsize(out))}")
    return out

def test_redact_text():
    src = os.path.join(TMP, "teks.pdf"); make_text_pdf(src, 3)
    s = core.RedactionSession(src)
    keys = list(core.REDACTION_PATTERNS)
    found = s.find(keys, ["Budi Santoso"])
    kinds = {(t.page, t.kind) for t in found}
    for pg in range(3):
        for k in keys + ["frasa"]:
            assert (pg, k) in kinds, (pg, k, [ (t.page,t.kind,t.text) for t in found])
    # area manual pada halaman berotasi: kotak di tampilan -> koordinat halaman
    page = s.doc[1]
    hit = page.search_for("Kantor Pelayanan")[0]
    disp = core.page_rect_to_display(page, hit)
    back = core.display_rect_to_page(page, disp)
    assert abs(back.x0 - hit.x0) < 0.01 and abs(back.y1 - hit.y1) < 0.01
    out = core.suffixed_path(src, "_redaksi")
    n = s.apply_and_save(found, {1: [back]}, out, scrub=True)
    s.close()
    left = core.verify_redaction(out, found)
    assert not left, left
    d = pymupdf.open(out); txt = "".join(p.get_text() for p in d)
    assert NIK not in txt and "budi@contoh" not in txt and "Budi Santoso" not in txt
    assert "Teks aman" in txt and "Kantor Pelayanan" in d[0].get_text() and "Kantor Pelayanan" not in d[1].get_text()
    assert not d.metadata.get("author"), d.metadata
    d.close()
    print(f"OK redaksi teks: {len(found)} temuan, {n} kotak, metadata bersih")

def test_redact_scan(ocr_out):
    src = os.path.join(TMP, "scan2.pdf"); make_scan_pdf(src)
    s = core.RedactionSession(src)
    assert s.pages_without_text() == 3
    s.run_ocr("ind+eng", 300)
    found = s.find(["nik", "npwp15", "telepon"], ["Contoh Makmur"])
    pages = {t.page for t in found}
    assert pages == {0, 1, 2}, [(t.page, t.kind, t.text) for t in found]
    out = core.suffixed_path(src, "_redaksi")
    s.apply_and_save(found, {}, out)
    s.close()
    assert not core.verify_redaction(out, found)
    d = pymupdf.open(out)
    for i, p in enumerate(d):
        assert "Cianjur" in p.get_text(), "lapisan OCR lain harus tetap ada"
        p.get_pixmap(dpi=60).save(os.path.join(TMP, f"redaksi_scan_{i}.png"))
    d.close()
    print(f"OK redaksi scan: {len(found)} temuan di {len(pages)} halaman (gambar: {TMP})")

if __name__ == "__main__":
    test_pages(); test_compress(); o = test_ocr(); test_redact_text(); test_redact_scan(o)
    print("SEMUA UJI LULUS")
