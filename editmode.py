"""
Mode "Edit konten": menyunting teks dan gambar langsung di halaman.

Klik sebuah blok teks untuk mengetik di tempatnya, tarik blok teks untuk
memindahkannya, klik gambar untuk memilihnya, tarik untuk memindah, tarik
sudutnya untuk mengubah ukuran, dan Delete untuk menghapus.
"""

from __future__ import annotations

import os
from typing import Optional

import tkinter as tk
from tkinter import filedialog, font as tkfont

import editing as E
from panels import BRAND, BRAND_DEEP, INK, SURFACE, UI_FONT

GUIDE = "#8E9A8E"       # garis bantu blok saat mode edit; bukan teks, hanya penanda posisi
IMAGE_TYPES = [("Gambar", "*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff"), ("Semua berkas", "*.*")]


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(c * 255))) for c in rgb[:3])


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
        self.sel_image = (pno, obj.xref) if kind == "image" else None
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

    def motion(self, e):
        if not self.drag:
            return
        cx, cy = self.v._event_xy(e)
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
        if not choice.builtin:
            self.v.document.fonts_added = True
        note = "" if "(pengganti)" not in choice.label else " Huruf aslinya tidak tersedia di komputer ini."
        self.v.app.set_status(f"{prefix}. Huruf: {choice.label}.{note}")

    def open_editor(self, pno: int, block: E.TextBlock, cx: float, cy: float):
        v = self.v
        if not self.v.app.fonts_ready:
            v.app.set_status("Menyiapkan daftar huruf di komputer ini (hanya sekali)…")
            v.update_idletasks()
        family = E.tk_font_for(block)
        v.app.fonts_ready = True
        x0, y0, x1, y1 = self._canvas_rect(pno, block.bbox)
        size_px = max(6, round(block.size * v.zoom))
        f = tkfont.Font(family=family, size=-size_px, weight="bold" if block.bold else "normal",
                        slant="italic" if block.italic else "roman")
        line_px = (block.lineheight or 1.2) * block.size * v.zoom
        extra = max(0, round(line_px - f.metrics("linespace")))
        txt = tk.Text(v.canvas, font=f, foreground=_hex(block.color), background=SURFACE, wrap="word",
                      borderwidth=0, padx=0, pady=0, highlightthickness=2, highlightcolor=BRAND_DEEP,
                      highlightbackground=BRAND_DEEP, insertbackground=INK, insertwidth=2, undo=True,
                      spacing1=0, spacing2=extra, spacing3=extra, relief="flat",
                      selectbackground=BRAND, selectforeground=INK)
        txt.insert("1.0", block.text)
        txt.tag_configure("align", justify={0: "left", 1: "center", 2: "right"}.get(block.align, "left"))
        txt.tag_add("align", "1.0", "end")
        styles = block.line_styles
        fonts = [f]
        if len(set(styles)) > 1 and len(styles) == int(txt.index("end-1c").split(".")[0]):
            # Setiap baris keras tampil dengan warna dan ketebalan aslinya, misalnya surel biru di atas nama hitam.
            for i, (_font, bold, italic, color) in enumerate(styles):
                lf = tkfont.Font(family=family, size=-size_px, weight="bold" if bold else "normal",
                                 slant="italic" if italic else "roman")
                fonts.append(lf)
                txt.tag_configure(f"l{i}", foreground=_hex(color), font=lf)
                txt.tag_add(f"l{i}", f"{i + 1}.0", f"{i + 2}.0")
        marked = {u[4] for u in block.underlines}
        if marked:
            txt.tag_configure("ul", underline=True)
            if len(marked) == len(block.line_rects):
                txt.tag_add("ul", "1.0", "end")
            elif block.text.count("\n") + 1 == len(block.line_rects):
                for i in marked:
                    txt.tag_add("ul", f"{i + 1}.0", f"{i + 1}.end")
        txt.edit_reset()
        pad = 3
        width = (x1 - x0) * 1.03 + 2 * pad + 4
        height = (y1 - y0) + 2 * pad + 4
        win = v.canvas.create_window(x0 - pad, y0 - pad, window=txt, anchor="nw", width=width, height=height,
                                     tags=("editor",))
        self.editor = {"pno": pno, "block": block, "txt": txt, "win": win, "min_h": height,
                       "line_px": f.metrics("linespace") + extra, "font": f, "fonts": fonts}
        txt.bind("<Escape>", lambda e: (self.cancel(), "break")[1])
        txt.bind("<Control-Return>", lambda e: (self.commit(), "break")[1])
        txt.bind("<KeyRelease>", lambda e: self._autosize())
        v.update_idletasks()
        txt.mark_set("insert", txt.index(f"@{int(cx - x0)},{int(cy - y0)}"))
        txt.focus_set()
        self._autosize()
        v.app.set_status("Mengedit teks. Klik di luar kotak atau tekan Ctrl+Enter untuk menerapkan, Esc untuk batal.")

    def _autosize(self):
        ed = self.editor
        if not ed:
            return
        txt = ed["txt"]
        txt.tag_add("align", "1.0", "end")
        try:
            lines = int(txt.count("1.0", "end", "displaylines")[0])
        except (tk.TclError, TypeError, IndexError):
            return
        h = max(ed["min_h"], lines * ed["line_px"] + 10)
        self.v.canvas.itemconfigure(ed["win"], height=h)

    def _close_editor(self) -> Optional[dict]:
        ed, self.editor = self.editor, None
        if ed:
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
        new = ed["txt"].get("1.0", "end-1c")
        self._close_editor()
        block = ed["block"]
        if new == block.text:
            self.v.app.set_status("Tidak ada perubahan teks.")
            self.v._draw_overlays()
            return
        try:
            with self.v.document.op("Edit teks" if new.strip() else "Hapus teks"):
                choice = E.replace_text_block(self.v.doc[ed["pno"]], block, new)
            self._note_font(choice, "Teks diubah" if new.strip() else "Blok teks dihapus")
        except Exception as ex:  # noqa: BLE001
            self.v.app.report_error("Teks tidak bisa diterapkan.", ex)
        self.v.changed()
        self.v.canvas.focus_set()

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
