"""
Mode "Edit konten": menyunting teks dan gambar langsung di halaman.

Klik sebuah blok teks untuk mengetik di tempatnya, tarik blok teks untuk
memindahkannya, klik gambar untuk memilihnya, tarik untuk memindah, tarik
sudutnya untuk mengubah ukuran, dan Delete untuk menghapus.
"""

from __future__ import annotations

import os
from dataclasses import replace
from typing import Optional

import tkinter as tk
from tkinter import filedialog

import editing as E
from panels import BRAND, BRAND_DEEP, INK, SURFACE, UI_FONT
from richtext import RichEditor

GUIDE = "#8E9A8E"       # garis bantu blok saat mode edit; bukan teks, hanya penanda posisi
IMAGE_TYPES = [("Gambar", "*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff"), ("Semua berkas", "*.*")]


class ContentEditor:
    def __init__(self, view):
        self.v = view
        self.cache: dict = {}
        self.hover = None          # (pno, "text"|"image", obj)
        self.sel_image: Optional[tuple[int, int]] = None   # (pno, xref)
        self.editor: Optional[dict] = None
        self.drag: Optional[dict] = None
        self.temp = None

    @property
    def active(self) -> bool:
        return self.v.app.tool.get() == "edit"

    def items(self, pno: int):
        key = (self.v.generation, pno)
        if key not in self.cache:
            if len(self.cache) > 40:
                self.cache.clear()
            page = self.v.doc[pno]
            self.cache[key] = (E.text_blocks(page), E.image_items(page))
        return self.cache[key]

    def _hit(self, pno: int, disp):
        page = self.v.doc[pno]
        ppt = E.to_page_point(page, disp)
        blocks, imgs = self.items(pno)
        if self.sel_image and self.sel_image[0] == pno:
            sel = self._selected_item()
            if sel is not None and ppt in sel.bbox:
                return "image", sel
        b = E.block_at(blocks, ppt)
        if b is not None:
            return "text", b
        i = E.image_at(imgs, ppt)
        if i is not None:
            return "image", i
        return None

    def _selected_item(self) -> Optional[E.ImageItem]:
        if not self.sel_image:
            return None
        pno, xref = self.sel_image
        if pno >= self.v.doc.page_count:
            self.sel_image = None
            return None
        for it in self.items(pno)[1]:
            if it.xref == xref:
                return it
        self.sel_image = None
        return None

    def _canvas_rect(self, pno: int, page_rect) -> tuple:
        return self.v._to_canvas_rect(pno, page_rect)

    def _handles(self) -> dict:
        it = self._selected_item()
        if it is None:
            return {}
        x0, y0, x1, y1 = self._canvas_rect(self.sel_image[0], it.bbox)
        return {"nw": (x0, y0), "ne": (x1, y0), "sw": (x0, y1), "se": (x1, y1)}

    def _grip_box(self) -> Optional[tuple]:
        """Pegangan pindah di kiri atas blok teks yang sedang ditunjuk tetikus (koordinat kanvas)."""
        if not self.hover or self.hover[1] != "text" or self.editor:
            return None
        pno, _kind, block = self.hover
        x0, y0, _x1, _y1 = self._canvas_rect(pno, block.bbox)
        g = 14 * self.v.app.scale
        return x0 - g - 3, y0 - 2, x0 - 3, y0 - 2 + g

    def _on_grip(self, cx, cy) -> bool:
        g = self._grip_box()
        # Sedikit kelonggaran ke kanan agar tetikus tidak "jatuh" di celah antara blok dan pegangan.
        return bool(g) and g[0] - 2 <= cx <= g[2] + 4 and g[1] - 2 <= cy <= g[3] + 2

    def _handle_at(self, cx, cy) -> Optional[str]:
        r = 7 * self.v.app.scale
        for name, (hx, hy) in self._handles().items():
            if abs(cx - hx) <= r and abs(cy - hy) <= r:
                return name
        return None

    def draw(self, visible):
        c = self.v.canvas
        for pno in visible:
            blocks, imgs = self.items(pno)
            for b in blocks:
                c.create_rectangle(*self._canvas_rect(pno, b.bbox), outline=GUIDE, dash=(2, 3), tags=("ov",))
            for it in imgs:
                c.create_rectangle(*self._canvas_rect(pno, it.bbox), outline=GUIDE, dash=(6, 3), tags=("ov",))
        if self.hover and self.hover[0] in visible and not self.editor:
            pno, _kind, obj = self.hover
            x0, y0, x1, y1 = self._canvas_rect(pno, obj.bbox)
            c.create_rectangle(x0 - 2, y0 - 2, x1 + 2, y1 + 2, outline=BRAND_DEEP, width=2, tags=("ov",))
            g = self._grip_box()
            if g:
                c.create_rectangle(*g, fill=BRAND, outline=BRAND_DEEP, width=1, tags=("ov",))
                gx, gy = (g[0] + g[2]) / 2, (g[1] + g[3]) / 2
                d = (g[2] - g[0]) / 5
                for ox in (-d, d):  # enam titik, tanda umum "seret untuk memindah"
                    for oy in (-1.6 * d, 0, 1.6 * d):
                        c.create_oval(gx + ox - 1.2, gy + oy - 1.2, gx + ox + 1.2, gy + oy + 1.2, fill=INK,
                                      outline="", tags=("ov",))
        it = self._selected_item()
        if it is not None and self.sel_image[0] in visible:
            x0, y0, x1, y1 = self._canvas_rect(self.sel_image[0], it.bbox)
            c.create_rectangle(x0, y0, x1, y1, outline=BRAND_DEEP, width=2, tags=("ov",))
            h = 5 * self.v.app.scale
            for hx, hy in self._handles().values():
                c.create_rectangle(hx - h, hy - h, hx + h, hy + h, fill=SURFACE, outline=BRAND_DEEP, width=2,
                                   tags=("ov",))

    def on_hover(self, e):
        if self.drag or self.editor:
            return
        cx, cy = self.v._event_xy(e)
        if self._on_grip(cx, cy):
            self.v.canvas.configure(cursor="fleur")
            return
        handle = self._handle_at(cx, cy)
        pno = self.v._page_at(cx, cy)
        hit = self._hit(pno, self.v._to_display(pno, cx, cy)) if pno is not None else None
        new = (pno, hit[0], hit[1]) if hit else None
        cursor = "xterm" if hit and hit[0] == "text" else "fleur" if hit else "arrow"
        if handle:
            cursor = {"nw": "top_left_corner", "ne": "top_right_corner", "sw": "bottom_left_corner",
                      "se": "bottom_right_corner"}[handle]
        try:
            self.v.canvas.configure(cursor=cursor)
        except tk.TclError:
            pass
        old = self.hover
        if (old is None) != (new is None) or (old and new and (old[0], id(old[2])) != (new[0], id(new[2]))):
            self.hover = new
            self.v._draw_overlays()

    def press(self, e):
        self.v.canvas.focus_set()
        if self.editor:
            self.commit()
        cx, cy = self.v._event_xy(e)
        if self._on_grip(cx, cy):
            pno, _kind, block = self.hover
            self.drag = {"kind": "text", "pno": pno, "obj": block, "start": (cx, cy), "moved": False}
            return
        handle = self._handle_at(cx, cy)
        if handle:
            it = self._selected_item()
            self.drag = {"kind": "resize", "corner": handle, "pno": self.sel_image[0], "obj": it,
                         "start": (cx, cy), "moved": False}
            return
        pno = self.v._page_at(cx, cy)
        if pno is None:
            self.sel_image = None
            self.v._draw_overlays()
            return
        hit = self._hit(pno, self.v._to_display(pno, cx, cy))
        if hit is None:
            self.sel_image = None
            self.drag = None
            self.v._draw_overlays()
            return
        kind, obj = hit
        if kind == "text":
            # Seperti di Word: klik menaruh kursor, seret memilih teks. Blok dipindah lewat pegangannya.
            self.sel_image = None
            self.hover = None
            self.open_editor(pno, obj, cx, cy)
            if self.editor:
                self.drag = {"kind": "select", "pno": pno, "anchor": self.editor["txt"].index("insert"),
                             "start": (cx, cy), "moved": False}
            return
        self.sel_image = (pno, obj.xref)
        self.drag = {"kind": kind, "pno": pno, "obj": obj, "start": (cx, cy), "moved": False}
        self.v._draw_overlays()
        if kind == "image":
            label = " (dipakai lebih dari sekali di halaman ini)" if obj.count > 1 else ""
            self.v.app.set_status(f"Gambar dipilih{label}. Tarik untuk memindah, tarik sudutnya untuk mengubah "
                                  "ukuran, Delete untuk menghapus, klik kanan untuk pilihan lain.")

    def _target_rect(self, d: dict, cx, cy) -> tuple:
        """Kotak baru dalam koordinat tampilan halaman untuk seretan d."""
        sx, sy = d["start"]
        z = self.v.zoom
        page = self.v.doc[d["pno"]]
        disp = E.to_display_rect(page, d["obj"].bbox)
        if d["kind"] in ("text", "image"):
            dx, dy = (cx - sx) / z, (cy - sy) / z
            return disp.x0 + dx, disp.y0 + dy, disp.x1 + dx, disp.y1 + dy
        corner = d["corner"]
        fx = disp.x1 if "w" in corner else disp.x0
        fy = disp.y1 if "n" in corner else disp.y0
        x0 = self.v.layout[d["pno"]][1]
        px = (cx - x0) / z
        # Ukuran mengikuti gerak horizontal; tinggi menjaga perbandingan asli gambar.
        w = max(8.0, abs(px - fx))
        ratio = disp.height / max(disp.width, 1e-6)
        h = w * ratio
        nx0 = fx - w if "w" in corner else fx
        ny0 = fy - h if "n" in corner else fy
        return nx0, ny0, nx0 + w, ny0 + h

    def _index_at(self, cx, cy) -> Optional[str]:
        ed = self.editor
        if not ed:
            return None
        wx, wy = self.v.canvas.coords(ed["win"])
        bw = int(ed["txt"].cget("highlightthickness"))
        return ed["txt"].index(f"@{int(cx - wx - bw)},{int(cy - wy - bw)}")

    def motion(self, e):
        if not self.drag:
            return
        cx, cy = self.v._event_xy(e)
        if self.drag["kind"] == "select":
            idx = self._index_at(cx, cy)
            if idx is None:
                return
            txt, anchor = self.editor["txt"], self.drag["anchor"]
            a, b = (anchor, idx) if txt.compare(anchor, "<=", idx) else (idx, anchor)
            txt.tag_remove("sel", "1.0", "end")
            if txt.compare(a, "<", b):
                txt.tag_add("sel", a, b)
            txt.mark_set("insert", idx)
            self.drag["moved"] = True
            return
        sx, sy = self.drag["start"]
        if not self.drag["moved"] and abs(cx - sx) + abs(cy - sy) < 6:
            return
        self.drag["moved"] = True
        if self.temp:
            self.v.canvas.delete(self.temp)
        r = self._target_rect(self.drag, cx, cy)
        y0, x0 = self.v.layout[self.drag["pno"]][0], self.v.layout[self.drag["pno"]][1]
        z = self.v.zoom
        self.temp = self.v.canvas.create_rectangle(x0 + r[0] * z, y0 + r[1] * z, x0 + r[2] * z, y0 + r[3] * z,
                                                   outline=BRAND_DEEP, width=2, dash=(5, 3))

    def release(self, e):
        if self.temp:
            self.v.canvas.delete(self.temp)
            self.temp = None
        d, self.drag = self.drag, None
        if not d:
            return
        if d["kind"] == "select":
            if self.editor:
                self._on_state(self.editor["txt"])
            return
        cx, cy = self.v._event_xy(e)
        pno, obj = d["pno"], d["obj"]
        try:
            if d["kind"] == "text" and not d["moved"]:
                self.open_editor(pno, obj, cx, cy)
            elif d["kind"] == "text":
                rect = self._target_rect(d, cx, cy)
                with self.v.document.op("Pindah teks"):
                    choice = E.replace_text_block(self.v.doc[pno], obj, obj.text, rect)
                self._note_font(choice, "Teks dipindah")
                self.v.changed()
            elif d["moved"] and obj is not None:
                rect = self._target_rect(d, cx, cy)
                with self.v.document.op("Ubah ukuran gambar" if d["kind"] == "resize" else "Pindah gambar"):
                    page = E.move_image(self.v.doc[pno], obj, rect)
                    new_items = E.image_items(page)
                target = E.to_page_rect(page, rect)
                if new_items:
                    best = min(new_items, key=lambda it: abs(it.bbox.x0 - target.x0) + abs(it.bbox.y0 - target.y0))
                    self.sel_image = (pno, best.xref)
                self.v.changed()
        except Exception as ex:  # noqa: BLE001
            self.v.app.report_error("Perubahan tidak bisa diterapkan.", ex)

    def _note_font(self, choice, prefix: str):
        if choice is None:
            self.v.app.set_status(f"{prefix}.")
            return
        # Mesin HTML menanam huruf secara utuh, termasuk pengganti Helvetica dan Times;
        # tandai agar berkas dirampingkan saat disimpan.
        self.v.document.fonts_added = True
        note = "" if "(pengganti)" not in choice.label else " Huruf aslinya tidak tersedia di komputer ini."
        self.v.app.set_status(f"{prefix}. Huruf: {choice.label}.{note}")

    def open_new(self, pno: int, disp) -> None:
        """"Tambah teks": kotak ketik kosong langsung di titik klik, dengan format seperti mode Edit."""
        v = self.v
        if not v.app.fonts_ready:
            v.app.set_status("Menyiapkan daftar huruf di komputer ini (hanya sekali)…")
            v.update_idletasks()
        E.font_index()
        v.app.fonts_ready = True
        page = v.doc[pno]
        block = E.new_text_block(page, disp, size=v.app.font_size.get(), color=v.app.text_color.get())
        del page
        x0, y0, _x1, _y1 = self._canvas_rect(pno, block.bbox)
        self.open_editor(pno, block, x0 + 1, y0 + 1, new=True)

    def open_editor(self, pno: int, block: E.TextBlock, cx: float, cy: float, new: bool = False):
        v = self.v
        if not self.v.app.fonts_ready:
            v.app.set_status("Menyiapkan daftar huruf di komputer ini (hanya sekali)…")
            v.update_idletasks()
        E.font_index()
        v.app.fonts_ready = True
        x0, y0, x1, y1 = self._canvas_rect(pno, block.bbox)
        txt = RichEditor(v.canvas, v.zoom, block, on_state=self._on_state)
        txt.load(block.paras or E.plain_paras(block.text, block))
        pad = 3
        width = (x1 - x0) * 1.03 + 2 * pad + 4
        height = (y1 - y0) + 2 * pad + 4
        win = v.canvas.create_window(x0 - pad, y0 - pad, window=txt, anchor="nw", width=width, height=height,
                                     tags=("editor",))
        self.editor = {"pno": pno, "block": block, "txt": txt, "win": win, "min_h": height, "new": new}
        txt.bind("<Escape>", lambda e: (self.cancel(), "break")[1])
        txt.bind("<Control-Return>", lambda e: (self.commit(), "break")[1])
        # Pintasan seperti Word.
        keys = {"b": lambda st: replace(st, bold=not st.bold), "i": lambda st: replace(st, italic=not st.italic),
                "u": lambda st: replace(st, underline=not st.underline),
                "bracketright": lambda st: replace(st, size=st.size + 1),
                "bracketleft": lambda st: replace(st, size=max(4, st.size - 1))}
        for key, fn in keys.items():
            txt.bind(f"<Control-{key}>", lambda e, fn=fn: (txt.format(fn), "break")[1])
            if len(key) == 1:
                txt.bind(f"<Control-{key.upper()}>", lambda e, fn=fn: (txt.format(fn), "break")[1])
        for key, align in (("l", 0), ("e", 1), ("r", 2), ("j", 3)):
            txt.bind(f"<Control-{key}>", lambda e, a=align: (txt.set_align(a), "break")[1])
        # Kotak harus sudah tertata sebelum posisi klik diterjemahkan ke posisi huruf; tanpa ini Tk
        # menaruh kursor di baris pertama.
        v.update_idletasks()
        txt.update_idletasks()
        idx = self._index_at(cx, cy)
        txt.mark_set("insert", idx or "end-1c")
        txt.focus_set()
        self._autosize()
        bar = getattr(v.app, "format_bar", None)
        if bar is not None:
            bar.attach(txt)
        if new:
            v.app.set_status("Ketik teks baru. Format huruf ada di tab Format teks. Ctrl+Enter atau klik di luar "
                             "kotak untuk menempatkannya, Esc untuk batal.")
        else:
            v.app.set_status("Mengedit teks. Format huruf ada di tab Format teks. "
                             "Ctrl+Enter atau klik di luar kotak untuk menerapkan, Esc untuk batal.")

    def _on_state(self, txt):
        self._autosize()
        # Tinggi baris baru terhitung setelah Tk menata ulang; ukur sekali lagi saat itu.
        self.v.after_idle(self._autosize)
        bar = getattr(self.v.app, "format_bar", None)
        if bar is not None:
            bar.sync(txt)

    def _autosize(self):
        ed = self.editor
        if not ed:
            return
        txt = ed["txt"]
        try:
            h = int(txt.count("1.0", "end", "ypixels")[0])
        except (tk.TclError, TypeError, IndexError):
            return
        self.v.canvas.itemconfigure(ed["win"], height=max(ed["min_h"], h + 10))

    def _close_editor(self) -> Optional[dict]:
        ed, self.editor = self.editor, None
        if ed:
            bar = getattr(self.v.app, "format_bar", None)
            if bar is not None:
                bar.detach()
            self.v.canvas.delete(ed["win"])
            ed["txt"].destroy()
        return ed

    def cancel(self):
        if self._close_editor():
            self.v.app.set_status("Edit teks dibatalkan.")
            self.v.canvas.focus_set()

    def commit(self):
        """Terapkan isi kotak edit ke dokumen. Aman dipanggil kapan saja."""
        ed = self.editor
        if not ed:
            return
        txt, block = ed["txt"], ed["block"]
        paras, lineheight = txt.paras(), txt.lineheight
        self._close_editor()
        if ed.get("new"):
            self._commit_new(ed, paras, lineheight)
            return
        same_lh = abs(lineheight - (block.lineheight or 1.2)) < 1e-6
        if paras == block.paras and same_lh:
            self.v.app.set_status("Tidak ada perubahan teks.")
            self.v._draw_overlays()
            return
        target = block if same_lh else replace(block, lineheight=lineheight)
        has_text = any(p.text.strip() for p in paras)
        try:
            with self.v.document.op("Edit teks" if has_text else "Hapus teks"):
                choice = E.replace_text_block(self.v.doc[ed["pno"]], target, paras=paras)
            self._note_font(choice, "Teks diubah" if has_text else "Blok teks dihapus")
        except Exception as ex:  # noqa: BLE001
            self.v.app.report_error("Teks tidak bisa diterapkan.", ex)
        self.v.changed()
        self.v.canvas.focus_set()

    def _commit_new(self, ed: dict, paras: list, lineheight: float):
        v = self.v
        if not any(p.text.strip() for p in paras):
            v.app.set_status("Kotak teks kosong, tidak ada yang ditambahkan.")
            v._draw_overlays()
            v.canvas.focus_set()
            return
        block = replace(ed["block"], lineheight=lineheight)
        try:
            with v.document.op("Tambah teks"):
                choice = E.insert_text_block(v.doc[ed["pno"]], block, paras)
            self._note_font(choice, "Teks ditambahkan. Untuk mengubahnya lagi, pakai alat Edit")
        except Exception as ex:  # noqa: BLE001
            v.app.report_error("Teks tidak bisa ditambahkan.", ex)
        v.changed()
        v.canvas.focus_set()

    def delete_selected(self):
        it = self._selected_item()
        if it is None:
            return False
        pno = self.sel_image[0]
        try:
            with self.v.document.op("Hapus gambar"):
                E.remove_image(self.v.doc[pno], it.xref)
        except ValueError as ex:
            self.v.app.set_status(str(ex))
            return True
        self.sel_image = None
        self.v.changed()
        self.v.app.set_status("Gambar dihapus dari halaman ini. Ctrl+Z untuk mengurungkan.")
        return True

    def delete_block(self, pno: int, block: E.TextBlock):
        with self.v.document.op("Hapus teks"):
            E.delete_text_block(self.v.doc[pno], block)
        self.v.changed()
        self.v.app.set_status("Blok teks dihapus. Ctrl+Z untuk mengurungkan.")

    def replace_selected(self, pno: int, item: E.ImageItem):
        path = filedialog.askopenfilename(parent=self.v, title="Pilih gambar pengganti", filetypes=IMAGE_TYPES)
        if not path:
            return
        with self.v.document.op("Ganti gambar"):
            page = E.replace_image(self.v.doc[pno], item, path)
            items = E.image_items(page)
        if items:
            best = min(items, key=lambda it: abs(it.bbox.x0 - item.bbox.x0) + abs(it.bbox.y0 - item.bbox.y0))
            self.sel_image = (pno, best.xref)
        self.v.changed()

    def save_selected(self, item: E.ImageItem):
        base = os.path.splitext(self.v.document.title)[0]
        path = filedialog.asksaveasfilename(parent=self.v, title="Simpan gambar", initialfile=f"{base}_gambar",
                                            filetypes=[("Gambar", "*.png *.jpg *.jpeg *.jp2"), ("Semua", "*.*")])
        if not path:
            return
        out = E.save_image(self.v.doc, item.xref, path)
        self.v.app.set_status(f"Gambar disimpan: {out}")

    def context(self, e) -> bool:
        cx, cy = self.v._event_xy(e)
        pno = self.v._page_at(cx, cy)
        if pno is None:
            return False
        hit = self._hit(pno, self.v._to_display(pno, cx, cy))
        if hit is None:
            return False
        kind, obj = hit
        menu = tk.Menu(self.v, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                       activeforeground=INK, font=(UI_FONT, 10))
        if kind == "text":
            menu.add_command(label="Edit teks", command=lambda: self.open_editor(pno, obj, cx, cy))
            menu.add_command(label="Hapus blok teks", command=lambda: self.delete_block(pno, obj))
        else:
            self.sel_image = (pno, obj.xref)
            self.v._draw_overlays()
            menu.add_command(label="Ganti gambar…", command=lambda: self.replace_selected(pno, obj))
            menu.add_command(label="Simpan gambar…", command=lambda: self.save_selected(obj))
            menu.add_separator()
            menu.add_command(label="Hapus gambar (Delete)", command=self.delete_selected)
        menu.tk_popup(e.x_root, e.y_root)
        return True

    def reset(self):
        self.cache.clear()
        self.hover = None
