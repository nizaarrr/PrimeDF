"""Uji fitur 0.5.0: bentuk baru, gaya bentuk, pindah dan ubah ukuran, serta pengelolaan stempel."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

import pymupdf  # noqa: E402

import shapes as S  # noqa: E402
import stamps  # noqa: E402


def test_styles_and_reshape():
    doc = pymupdf.open()
    for rot in (0, 90, 180, 270):
        page = doc.new_page(width=595, height=842)
        page.set_rotation(rot)
        st = S.ShapeStyle(stroke="#1f5fa8", fill="#fff4b3", width=2, dash="putus", opacity=0.5)
        made = [
            S.add_box(page, "kotak", pymupdf.Rect(50, 50, 150, 100), st),
            S.add_box(page, "elips", pymupdf.Rect(170, 50, 250, 110), S.ShapeStyle(cloudy=False)),
            S.add_box(page, "kotak", pymupdf.Rect(270, 50, 370, 110), S.ShapeStyle(cloudy=True)),
            S.add_line(page, (50, 200), (200, 250), S.ShapeStyle(start="panah_penuh", end="panah_penuh")),
            S.add_poly(page, [(250, 200), (330, 210), (310, 280), (240, 260)], True, S.ShapeStyle(fill="#d6ecff")),
            S.add_poly(page, [(400, 200), (450, 260), (500, 210)], False, S.ShapeStyle(end="bulat")),
        ]
        ink = page.add_ink_annot([[(60, 400), (90, 420), (120, 400)]])
        S.apply_style(ink, S.ShapeStyle(width=3, opacity=0.75))
        made.append(ink)
        assert S.add_poly(page, [(1, 1), (2, 2)], True, S.ShapeStyle()) is None  # poligon butuh tiga titik
        kinds = [a.type[1] for a in made]
        assert kinds == ["Square", "Circle", "Square", "Line", "Polygon", "PolyLine", "Ink"], kinds
        first = S.style_of(made[0])
        assert (first.fill, first.dash, round(first.opacity, 2), first.width) == ("#fff4b3", "putus", 0.5, 2.0)
        assert S.style_of(made[2]).cloudy and not S.style_of(made[1]).cloudy
        line = S.style_of(made[3])
        assert (line.start, line.end) == ("panah_penuh", "panah_penuh")
        assert S.style_of(made[5]).end == "bulat"
        # Kotak bentuk di tampilan sama dengan kotak yang ditarik, juga di halaman berputar.
        box = S.display_box(page, made[0])
        assert max(abs(box.x0 - 50), abs(box.y0 - 50), abs(box.x1 - 150), abs(box.y1 - 100)) < 0.6, (rot, box)
        for annot in list(page.annots()):
            before_style = S.style_of(annot)
            before = S.display_box(page, annot)
            target = pymupdf.Rect(before.x0 + 10, before.y0 + 20, before.x0 + 10 + before.width * 1.5,
                                  before.y0 + 20 + max(before.height, 1) * 2)
            new = S.reshape(page, annot, target)
            after = S.display_box(page, new)
            assert abs(after.x0 - target.x0) < 0.6 and abs(after.y0 - target.y0) < 0.6, (rot, new.type[1], after)
            assert abs(after.width - target.width) < 0.6, (rot, new.type[1], after, target)
            assert S.style_of(new) == before_style, (rot, new.type[1])
        assert len(list(page.annots())) == 7  # dibuat ulang, bukan digandakan
    print("bentuk dan gayanya: OK")


def test_stamp_library():
    assert len(stamps.visible_presets()) == len(stamps.PRESETS)
    stamps.set_preset_hidden(stamps.PRESETS[1], True)
    assert stamps.PRESETS[1] not in stamps.visible_presets() and stamps.is_preset(stamps.PRESETS[1])
    stamps.set_preset_hidden(stamps.PRESETS[1], False)
    assert stamps.PRESETS[1] in stamps.visible_presets()
    a = {"type": "text", "text": "SUDAH DIBAYAR", "color": "#1E7B34"}
    b = {"type": "text", "text": "TINDAK LANJUT", "color": "#B00020", "date": True}
    stamps.save_library([a, b])
    stamps.move_in_library(b, -1)
    assert stamps.load_library() == [b, a]
    a2 = {**a, "text": "LUNAS"}
    stamps.replace_in_library(a, a2)
    assert stamps.load_library() == [b, a2]
    stamps.remove_from_library(b)
    assert stamps.load_library() == [a2] and not stamps.is_preset(a2)
    png, w, h = stamps.render(a2, scale=1)
    assert png[:4] == b"\x89PNG" and w > h > 0
    print("pustaka stempel: OK")


if __name__ == "__main__":
    test_styles_and_reshape()
    test_stamp_library()
    print("Semua uji 0.5.0 lulus.")
