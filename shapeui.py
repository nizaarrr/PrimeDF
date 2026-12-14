"""Tab kontekstual "Format bentuk", seperti Shape Format di Word.

Tab ini muncul saat alat bentuk aktif atau saat bentuk atau stempel dipilih. Pilihannya menjadi gaya
untuk bentuk baru, dan sekaligus diterapkan ke bentuk yang sedang dipilih."""
from __future__ import annotations

from typing import Optional

import tkinter as tk
from tkinter import colorchooser, ttk

import pymupdf

import shapes as S
from icons import Tooltip, icon_bar
from panels import BRAND, INK, SURFACE, UI_FONT

SHAPE_TOOLS = ("kotak", "elips", "awan", "garis", "panah", "panah_dua", "poligon", "garis_berantai", "pena")
TOOL_KIND = {"kotak": "Square", "awan": "Square", "elips": "Circle", "garis": "Line", "panah": "Line",
             "panah_dua": "Line", "poligon": "Polygon", "garis_berantai": "PolyLine", "pena": "Ink"}
TOOL_ENDS = {"garis": ("tanpa", "tanpa"), "panah": ("tanpa", "panah_penuh"), "panah_dua": ("panah_penuh", "panah_penuh")}
FILL_COLORS = [("Kuning muda", "#fff4b3"), ("Hijau muda", "#d6f5d0"), ("Biru muda", "#d6ecff"),
               ("Merah muda", "#ffd9e3"), ("Abu-abu muda", "#e9ece6"), ("Putih", "#ffffff")]
OPACITY = ("100%", "75%", "50%", "25%")
MM = 25.4 / 72


class ShapeFormatBar:
    def __init__(self, app, tab):
        self.app, self.tab = app, tab
        self.loading = False
        self.saved_opacity: Optional[str] = None
        self.saved_fill: Optional[str] = None
        self.shown = False
        self.synced = None
        a = app
        self.dash_label = tk.StringVar(value=S.DASH_LABELS[0][1])
        self.start_label = tk.StringVar(value=S.ENDS[0][1])
        self.end_label = tk.StringVar(value=S.ENDS[0][1])
        self.width_mm = tk.StringVar(value="")
        self.height_mm = tk.StringVar(value="")
        self.ctrl: dict[str, list] = {}

        def column(parent):
            f = ttk.Frame(parent, style="Ribbon.TFrame")
            f.pack(side="left", padx=(6, 2), fill="y")
            return f

        def row(col, text: Optional[str] = None):
            r = ttk.Frame(col, style="Ribbon.TFrame")
            r.pack(anchor="w", pady=2)
            if text:
                ttk.Label(r, text=text, style="Ribbon.TLabel", width=7).pack(side="left")
            return r

        g = a._group(tab, "Garis")
        self._color_button(g, "Warna garis", a.color, a.LINE_COLORS, "color", none=False, key="stroke")
        col = column(g)
        r = row(col, "Tebal")
        sb = ttk.Spinbox(r, from_=0.5, to=12, increment=0.5, textvariable=a.stroke, width=5, command=self.changed)
        sb.pack(side="left")
        ttk.Label(r, text="pt", style="Ribbon.TLabel").pack(side="left", padx=(2, 0))
        sb.bind("<Return>", lambda e: self.changed())
        sb.bind("<FocusOut>", lambda e: self.changed())
        Tooltip(sb, "Tebal garis dalam poin")
        r = row(col, "Jenis")
        cb = ttk.Combobox(r, textvariable=self.dash_label, state="readonly", width=11,
                          values=[lab for _k, lab in S.DASH_LABELS])
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.changed())
        self.ctrl["stroke"] += [sb, cb]

        g = a._group(tab, "Isi")
        self._color_button(g, "Warna isi", a.fill_color, FILL_COLORS, "fill", none=True, key="fill")
        col = column(g)
        cloud = ttk.Checkbutton(row(col), text="Tepi awan", variable=a.cloudy, command=self.changed,
                                style="Ribbon.TCheckbutton")
        cloud.pack(side="left")
        Tooltip(cloud, "Tepi bergelombang seperti awan, untuk menandai bagian yang perlu diperhatikan")
        self.ctrl["cloud"] = [cloud]

        g = a._group(tab, "Ujung garis")
        col = column(g)
        boxes = []
        for text, var in (("Awal", self.start_label), ("Akhir", self.end_label)):
            c = ttk.Combobox(row(col, text), textvariable=var, state="readonly", width=12,
                             values=[lab for _k, lab, _c in S.ENDS])
            c.pack(side="left")
            c.bind("<<ComboboxSelected>>", lambda e: self.changed())
            boxes.append(c)
        self.ctrl["ends"] = boxes

        g = a._group(tab, "Efek")
        col = column(g)
        ttk.Label(row(col), text="Kepekatan", style="Ribbon.TLabel").pack(side="left")
        op = ttk.Combobox(row(col), textvariable=a.opacity, state="readonly", width=6, values=OPACITY)
        op.pack(side="left")
        op.bind("<<ComboboxSelected>>", lambda e: self.changed())
        Tooltip(op, "100% berarti tidak tembus pandang")
        self.ctrl["opacity"] = [op]

        g = a._group(tab, "Ukuran")
        col = column(g)
        sizes = []
        for text, var in (("Lebar", self.width_mm), ("Tinggi", self.height_mm)):
            r = row(col, text)
            e = ttk.Entry(r, textvariable=var, width=6)
            e.pack(side="left")
            ttk.Label(r, text="mm", style="Ribbon.TLabel").pack(side="left", padx=(2, 0))
            e.bind("<Return>", lambda ev: self.resize_to())
            e.bind("<FocusOut>", lambda ev: self.resize_to())
            sizes.append(e)
        self.ctrl["size"] = sizes

        g = a._group(tab, "Atur")
        a._btn(g, "Hapus", lambda: a._view_do(lambda v: v.delete_selected_annot()), icon="delete",
               tip="Hapus bentuk, stempel, atau tutup putih terpilih (Delete)")

    def _color_button(self, parent, text: str, var: tk.StringVar, palette, icon: str, none: bool, key: str):
        app = self.app
        btn = ttk.Menubutton(parent, text=text, style="Rib.TMenubutton")
        menu = tk.Menu(btn, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                       activeforeground=INK, font=(UI_FONT, 10))

        def show():
            img = icon_bar(icon, 24 * app.scale, var.get() or "#ffffff")
            if img:
                btn.configure(image=img, compound="top")

        def choose(c: Optional[str]):
            if c == "?":
                _rgb, c = colorchooser.askcolor(var.get() or None, parent=app.root, title=text)
                if not c:
                    return
            var.set((c or "").lower())
            show()
            self.changed()

        if none:
            menu.add_command(label="Tanpa isian", command=lambda: choose(""))
            menu.add_separator()
        for label, hexcolor in palette:
            menu.add_command(label=label, image=app._swatch(hexcolor), compound="left",
                             command=lambda c=hexcolor: choose(c))
        menu.add_separator()
        menu.add_command(label="Warna lain…", command=lambda: choose("?"))
        btn.configure(menu=menu)
        show()
        btn.pack(side="left", padx=1, fill="y")
        Tooltip(btn, text)
        self.ctrl[key] = [btn]
        var.trace_add("write", lambda *a: show())
        return btn

    # Tampil dan sembunyi

    def selected(self, v) -> Optional[tuple]:
        """(pno, xref, jenis, kotak tampilan) bentuk atau stempel terpilih, atau None."""
        if v is None or not v.sel_annot:
            return None
        annot = v._annot(v.sel_annot)
        if annot is None or annot.type[1] not in S.RESIZABLE:
            return None
        return v.sel_annot[0], v.sel_annot[1], S.kind_of(annot), S.display_box(annot.parent, annot)

    def refresh(self, v=None, select_tab: bool = False):
        """Dipanggil saat alat atau pilihan berubah: atur kemunculan tab dan isi kontrolnya."""
        v = v or self.app.view
        tool = self.app.tool.get()
        sel = self.selected(v)
        want = tool in SHAPE_TOOLS or sel is not None
        rb = self.app.ribbon
        try:
            if want and not self.shown:
                rb.add(self.tab)
                self.shown = True
            elif not want and self.shown:
                if str(rb.select()) == str(self.tab):
                    rb.select(3)
                rb.hide(self.tab)
                self.shown = False
            if want and select_tab:
                rb.select(self.tab)
        except tk.TclError:
            pass
        if want:
            key = (id(v), sel[:2] if sel else None, getattr(v, "generation", 0), tool)
            if key != self.synced:
                self.synced = key
                self._load(v, sel, tool)

    def _load(self, v, sel, tool):
        """Isi kontrol dari bentuk terpilih (atau dari gaya alat yang aktif) tanpa memicu perubahan."""
        a = self.app
        self.loading = True
        try:
            if sel:
                kind = sel[2]
                annot = v._annot(v.sel_annot)
                st = S.style_of(annot)
                if kind == "Whiteout":
                    # Warna tutup putih tidak boleh menjadi warna isi bentuk baru berikutnya.
                    if self.saved_fill is None:
                        self.saved_fill = a.fill_color.get()
                    a.fill_color.set(S._hex((annot.colors or {}).get("fill")) or "#ffffff")
                elif self.saved_fill is not None:
                    a.fill_color.set(self.saved_fill)
                    self.saved_fill = None
                if kind not in ("Stamp", "FreeText", "Whiteout"):
                    a.color.set(st.stroke)
                    a.stroke.set(round(st.width, 1))
                    a.fill_color.set(st.fill or "")
                    a.cloudy.set(st.cloudy)
                    self.dash_label.set(dict(S.DASH_LABELS)[st.dash])
                    self.start_label.set(next(lab for k, lab, _c in S.ENDS if k == st.start))
                    self.end_label.set(next(lab for k, lab, _c in S.ENDS if k == st.end))
                if kind in ("Stamp", "FreeText") and self.saved_opacity is None:
                    # Kepekatan stempel tidak boleh menjadi kepekatan bentuk baru berikutnya.
                    self.saved_opacity = a.opacity.get()
                if kind != "Whiteout":
                    a.opacity.set(f"{round(st.opacity * 100)}%")
                box = sel[3]
                self.width_mm.set(f"{box.width * MM:.0f}")
                self.height_mm.set(f"{box.height * MM:.0f}")
            else:
                if self.saved_fill is not None:
                    a.fill_color.set(self.saved_fill)
                    self.saved_fill = None
                if self.saved_opacity is not None:
                    a.opacity.set(self.saved_opacity)
                    self.saved_opacity = None
                kind = TOOL_KIND.get(tool, "Square")
                if tool in TOOL_ENDS:
                    s, e = TOOL_ENDS[tool]
                    self.start_label.set(next(lab for k, lab, _c in S.ENDS if k == s))
                    self.end_label.set(next(lab for k, lab, _c in S.ENDS if k == e))
                if tool == "awan":
                    a.cloudy.set(True)
                elif tool in ("kotak", "poligon"):
                    a.cloudy.set(False)
                self.width_mm.set("")
                self.height_mm.set("")
        finally:
            self.loading = False
        self._states(kind, bool(sel))

    def _states(self, kind: str, has_sel: bool):
        plain = kind in ("Stamp", "FreeText", "Whiteout")
        enable = {"stroke": not plain, "fill": kind in S.FILLABLE or kind == "Whiteout",
                  "cloud": kind in ("Square", "Polygon"), "ends": kind in S.LINE_ENDS,
                  "opacity": kind != "Whiteout", "size": has_sel}
        for key, widgets in self.ctrl.items():
            for w in widgets:
                try:
                    w.state(["!disabled"] if enable.get(key, True) else ["disabled"])
                except tk.TclError:
                    pass

    # Perubahan

    def style(self, tool: Optional[str] = None) -> S.ShapeStyle:
        a = self.app
        try:
            width = float(a.stroke.get())
        except (tk.TclError, ValueError):
            width = 1.5
        try:
            opacity = int(a.opacity.get().rstrip("%")) / 100
        except ValueError:
            opacity = 1.0
        dash = next(k for k, lab in S.DASH_LABELS if lab == self.dash_label.get())
        start = next(k for k, lab, _c in S.ENDS if lab == self.start_label.get())
        end = next(k for k, lab, _c in S.ENDS if lab == self.end_label.get())
        return S.ShapeStyle(stroke=a.color.get(), fill=a.fill_color.get() or None, width=max(0.5, min(width, 12)),
                            dash=dash, opacity=max(0.1, min(opacity, 1.0)), start=start, end=end,
                            cloudy=True if tool == "awan" else bool(a.cloudy.get()))

    def changed(self):
        if self.loading:
            return
        v = self.app.view
        sel = self.selected(v)
        if sel is None:
            return
        pno, xref, kind, _box = sel
        st = self.style()
        with v.document.op("Format " + S.LABELS.get(kind, "bentuk"), need=pymupdf.PDF_PERM_ANNOTATE):
            page = v.doc[pno]
            S.apply_style(page.load_annot(xref), st)
            del page
        v.changed()
        self.app.set_status(f"Format {S.LABELS.get(kind, 'bentuk')} diubah. Ctrl+Z untuk mengurungkan.")

    def resize_to(self):
        if self.loading:
            return
        v = self.app.view
        sel = self.selected(v)
        if sel is None:
            return
        pno, xref, kind, box = sel
        try:
            w = float(self.width_mm.get().replace(",", ".")) / MM
            h = float(self.height_mm.get().replace(",", ".")) / MM
        except ValueError:
            self.app.set_status("Isi lebar dan tinggi dengan angka dalam milimeter.")
            return
        if abs(w - box.width) < 0.5 and abs(h - box.height) < 0.5:
            return
        w, h = max(w, 3), max(h, 3)
        v.reshape_selected(pymupdf.Rect(box.x0, box.y0, box.x0 + w, box.y0 + h), "Ubah ukuran")
