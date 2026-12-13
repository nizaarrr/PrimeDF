"""Tab pita "Format teks": muncul saat kotak edit teks terbuka, berisi format huruf dan paragraf
seperti di Word. Setiap perintah diteruskan ke RichEditor yang sedang aktif."""
from __future__ import annotations

from dataclasses import replace
from typing import Optional

import tkinter as tk
from tkinter import colorchooser, ttk
from tkinter import font as tkfont

import editing as E
from icons import Tooltip, icon_bar, ttk_image
from panels import BRAND, INK, SURFACE, UI_FONT

SIZES = [8, 9, 10, 10.5, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 36, 48, 72]
SPACING = [("1,0", 1.0), ("1,15", 1.15), ("1,5", 1.5), ("2,0", 2.0), ("2,5", 2.5), ("3,0", 3.0)]
HIGHLIGHTS = [("Kuning", "#ffff00"), ("Hijau terang", "#00ff00"), ("Biru muda", "#00ffff"),
              ("Merah muda", "#ff66cc"), ("Abu-abu", "#d9d9d9")]


def display_name(font: str) -> str:
    """Nama keluarga huruf yang mudah dibaca dari nama huruf PDF ('ABCDEF+Arial-BoldMT' menjadi 'Arial')."""
    return E._tk_family(font)


class FormatBar:
    def __init__(self, app, tab: ttk.Frame):
        self.app = app
        self.tab = tab
        self.txt = None
        self.prev_tab = None
        self.families: Optional[list] = None
        s = app.scale
        self.family = tk.StringVar()
        self.size = tk.StringVar()
        self.flags = {k: tk.BooleanVar() for k in ("bold", "italic", "underline", "strike", "sub", "sup")}
        self.align = tk.IntVar(value=0)
        self.spacing = tk.DoubleVar(value=1.15)
        self.color = "#000000"
        self.highlight = "#ffff00"
        self.buttons: dict = {}

        g = app._group(tab, "Huruf")
        row1, row2 = ttk.Frame(g, style="Ribbon.TFrame"), ttk.Frame(g, style="Ribbon.TFrame")
        row1.pack(side="top", anchor="w", pady=(0, 2))
        row2.pack(side="top", anchor="w")
        self.family_box = ttk.Combobox(row1, textvariable=self.family, width=22, exportselection=False)
        self.family_box.pack(side="left", padx=(2, 2))
        self.family_box.bind("<<ComboboxSelected>>", lambda e: self._set_family())
        self.family_box.bind("<Return>", lambda e: (self._set_family(), "break")[1])
        self.family_box.bind("<Button-1>", lambda e: self._load_families(), add="+")
        Tooltip(self.family_box, "Jenis huruf")
        self.size_box = ttk.Combobox(row1, textvariable=self.size, width=5, values=[f"{v:g}" for v in SIZES],
                                     exportselection=False)
        self.size_box.pack(side="left", padx=(0, 4))
        self.size_box.bind("<<ComboboxSelected>>", lambda e: self._set_size())
        self.size_box.bind("<Return>", lambda e: (self._set_size(), "break")[1])
        Tooltip(self.size_box, "Ukuran huruf")
        self._small(row1, "font_up", "Perbesar huruf (Ctrl+])", lambda: self._step_size(1))
        self._small(row1, "font_down", "Perkecil huruf (Ctrl+[)", lambda: self._step_size(-1))
        case = ttk.Menubutton(row1, image=ttk_image("change_case", 20 * s), style="Rib.TMenubutton")
        menu = tk.Menu(case, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                       activeforeground=INK, font=(UI_FONT, 10))
        menu.add_command(label="huruf kecil", command=lambda: self._case("lower"))
        menu.add_command(label="HURUF BESAR", command=lambda: self._case("upper"))
        menu.add_command(label="Huruf Awal Kapital", command=lambda: self._case("title"))
        case.configure(menu=menu)
        case.pack(side="left", padx=1)
        Tooltip(case, "Ubah huruf besar dan kecil")
        self._small(row1, "clear_format", "Hapus semua format", self._clear)

        for key, ic, tip, fn in (
                ("bold", "bold", "Tebal (Ctrl+B)", lambda v: dict(bold=v)),
                ("italic", "italic", "Miring (Ctrl+I)", lambda v: dict(italic=v)),
                ("underline", "underline", "Garis bawah (Ctrl+U)", lambda v: dict(underline=v)),
                ("strike", "strike", "Coret", lambda v: dict(strike=v)),
                ("sub", "subscript", "Subskrip", lambda v: dict(script=-1 if v else 0)),
                ("sup", "superscript", "Superskrip", lambda v: dict(script=1 if v else 0))):
            b = ttk.Checkbutton(row2, image=ttk_image(ic, 20 * s), variable=self.flags[key],
                                style="RibTool.Toolbutton",
                                command=lambda key=key, fn=fn: self._toggle(key, fn))
            b.pack(side="left", padx=1)
            Tooltip(b, tip)
            self.buttons[key] = b
        tk.Frame(row2, background="#C9D3C1", width=1, height=20).pack(side="left", padx=4)
        self.color_btn = ttk.Button(row2, image=icon_bar("text_color", 20 * s, self.color), style="Rib.TButton",
                                    command=self._apply_color)
        self.color_btn.pack(side="left", padx=(1, 0))
        Tooltip(self.color_btn, "Warna huruf")
        cmenu_btn = ttk.Menubutton(row2, style="RibArrow.TMenubutton", width=0)
        cmenu = tk.Menu(cmenu_btn, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                        activeforeground=INK, font=(UI_FONT, 10))
        for label, hexcolor in (("Hitam", "#000000"), ("Biru", "#0066cc"), ("Merah", "#c00000"),
                                ("Hijau", "#00803c"), ("Abu-abu", "#595959")):
            cmenu.add_command(label=label, command=lambda c=hexcolor: self._pick_color(c))
        cmenu.add_separator()
        cmenu.add_command(label="Warna lain…", command=self._choose_color)
        cmenu_btn.configure(menu=cmenu)
        cmenu_btn.pack(side="left", padx=(0, 2))
        Tooltip(cmenu_btn, "Pilihan warna huruf")
        self.hl_btn = ttk.Button(row2, image=icon_bar("highlight", 20 * s, self.highlight), style="Rib.TButton",
                                 command=self._apply_highlight)
        self.hl_btn.pack(side="left", padx=(1, 0))
        Tooltip(self.hl_btn, "Stabilo")
        hmenu_btn = ttk.Menubutton(row2, style="RibArrow.TMenubutton", width=0)
        hmenu = tk.Menu(hmenu_btn, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                        activeforeground=INK, font=(UI_FONT, 10))
        for label, hexcolor in HIGHLIGHTS:
            hmenu.add_command(label=label, command=lambda c=hexcolor: self._pick_highlight(c))
        hmenu.add_separator()
        hmenu.add_command(label="Tanpa stabilo", command=lambda: self._pick_highlight(None))
        hmenu_btn.configure(menu=hmenu)
        hmenu_btn.pack(side="left")
        Tooltip(hmenu_btn, "Pilihan warna stabilo")

        g = app._group(tab, "Paragraf")
        row1, row2 = ttk.Frame(g, style="Ribbon.TFrame"), ttk.Frame(g, style="Ribbon.TFrame")
        row1.pack(side="top", anchor="w", pady=(0, 2))
        row2.pack(side="top", anchor="w")
        for value, ic, tip in ((0, "align_left", "Rata kiri (Ctrl+L)"), (1, "align_center", "Rata tengah (Ctrl+E)"),
                               (2, "align_right", "Rata kanan (Ctrl+R)"),
                               (3, "align_justify", "Rata kanan-kiri (Ctrl+J)")):
            b = ttk.Radiobutton(row1, image=ttk_image(ic, 20 * s), value=value, variable=self.align,
                                style="RibTool.Toolbutton", command=self._set_align)
            b.pack(side="left", padx=1)
            Tooltip(b, tip)
            self.buttons[f"align{value}"] = b
        sp = ttk.Menubutton(row2, text="Spasi baris", image=ttk_image("line_spacing", 20 * s), compound="left",
                            style="Rib.TMenubutton")
        smenu = tk.Menu(sp, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                        activeforeground=INK, font=(UI_FONT, 10))
        for label, value in SPACING:
            smenu.add_radiobutton(label=label, value=value, variable=self.spacing, command=self._set_spacing)
        sp.configure(menu=smenu)
        sp.pack(side="left", padx=1)
        Tooltip(sp, "Jarak antarbaris untuk seluruh blok")

        g = app._group(tab, "Selesai")
        app._btn(g, "Terapkan", self._commit, needs_doc=False, icon="apply", tip="Terapkan ke dokumen (Ctrl+Enter)")
        app._btn(g, "Batal", self._cancel, needs_doc=False, icon="dismiss", tip="Batalkan perubahan teks (Esc)")

    def _small(self, parent, icon: str, tip: str, cmd):
        b = ttk.Button(parent, image=ttk_image(icon, 20 * self.app.scale), style="Rib.TButton", command=cmd)
        b.pack(side="left", padx=1)
        Tooltip(b, tip)
        return b

    # Menempel dan melepas

    def attach(self, txt):
        self.txt = txt
        rb = self.app.ribbon
        try:
            current = rb.select()
            if str(current) != str(self.tab):
                self.prev_tab = current
        except tk.TclError:
            self.prev_tab = None
        rb.add(self.tab)
        rb.select(self.tab)
        self.sync(txt)
        txt.focus_set()

    def detach(self):
        self.txt = None
        rb = self.app.ribbon
        try:
            if str(rb.select()) == str(self.tab) and self.prev_tab is not None:
                rb.select(self.prev_tab)
            rb.hide(self.tab)
        except tk.TclError:
            pass

    def _load_families(self):
        if self.families is None:
            known = {k[0] for k in E.font_index()}
            names = {f for f in tkfont.families(self.app.root) if not f.startswith("@") and E._norm(f) in known}
            self.families = sorted(names, key=str.lower)
        current = []
        if self.txt is not None:
            current = sorted({display_name(st.font) for st in self.txt.styles.values()}, key=str.lower)
        self.family_box.configure(values=current + [f for f in self.families if f not in current])

    def sync(self, txt):
        if txt is not self.txt:
            return
        st = txt.current_style()
        if self.app.root.focus_get() not in (self.family_box, self.size_box):
            self.family.set(display_name(st.font))
            self.size.set(f"{st.size:g}")
        for key, val in (("bold", st.bold), ("italic", st.italic), ("underline", st.underline),
                         ("strike", st.strike), ("sub", st.script < 0), ("sup", st.script > 0)):
            self.flags[key].set(val)
        self.align.set(txt.current_align())
        self.spacing.set(round(txt.lineheight, 2))

    # Perintah

    def _format(self, fn):
        if self.txt is not None:
            self.txt.format(fn)

    def _toggle(self, key: str, fn):
        value = self.flags[key].get()
        if key in ("sub", "sup") and value:
            self.flags["sup" if key == "sub" else "sub"].set(False)
        self._format(lambda st: replace(st, **fn(value)))

    def _set_family(self):
        name = self.family.get().strip()
        if not name:
            return
        # Nama yang sama dengan huruf asli dokumen memakai huruf aslinya lagi.
        originals = {display_name(st.font): st.font for st in (self.txt.styles.values() if self.txt else [])}
        font = originals.get(name, name)
        self._format(lambda st: replace(st, font=font))

    def _set_size(self):
        try:
            value = float(self.size.get().replace(",", "."))
        except ValueError:
            return
        if 1 <= value <= 400:
            self._format(lambda st: replace(st, size=value))

    def _step_size(self, step: int):
        def fn(st):
            if step > 0:
                bigger = [v for v in SIZES if v > st.size + 0.01]
                return replace(st, size=bigger[0] if bigger else st.size + 12)
            smaller = [v for v in SIZES if v < st.size - 0.01]
            return replace(st, size=smaller[-1] if smaller else max(1, st.size - 1))
        self._format(fn)

    def _case(self, mode: str):
        if self.txt is not None:
            self.txt.change_case(mode)

    def _clear(self):
        if self.txt is not None:
            self.txt.clear_format()

    def _apply_color(self):
        c = self.color
        self._format(lambda st: replace(st, color=c))

    def _pick_color(self, c: str):
        self.color = c
        self.color_btn.configure(image=icon_bar("text_color", 20 * self.app.scale, c))
        self._apply_color()

    def _choose_color(self):
        _rgb, hexcolor = colorchooser.askcolor(self.color, parent=self.app.root, title="Warna huruf")
        if hexcolor:
            self._pick_color(hexcolor.lower())

    def _apply_highlight(self):
        c = self.highlight
        self._format(lambda st: replace(st, highlight=c))

    def _pick_highlight(self, c: Optional[str]):
        if c is not None:
            self.highlight = c
            self.hl_btn.configure(image=icon_bar("highlight", 20 * self.app.scale, c))
        self._format(lambda st: replace(st, highlight=c))

    def _set_align(self):
        if self.txt is not None:
            self.txt.set_align(self.align.get())

    def _set_spacing(self):
        if self.txt is not None:
            self.txt.set_lineheight(float(self.spacing.get()))

    def _commit(self):
        v = self.app.view
        if v is not None:
            v.content.commit()

    def _cancel(self):
        v = self.app.view
        if v is not None:
            v.content.cancel()
