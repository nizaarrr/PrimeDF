"""
PrimeDF: membaca dan menyunting PDF secara offline di Windows.

Jendela utama memakai menu pita (ribbon) dengan tab Berkas, Beranda, Edit, Ulas,
Halaman, Lindungi, dan Alat. Setiap PDF dibuka di tab dokumennya sendiri.
"""

from __future__ import annotations

import gc
import json
import os
import sys
import traceback
from typing import Optional

import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk
from PIL import Image, ImageTk

import pymupdf

import core
import editing as E
import forms as F
from docview import TOOL_HINTS, DocView, wheel_steps
import printing
from protect import ProtectDialog
from shapeui import ShapeFormatBar
import signing
from signui import CompareDialog, IdManager, SignDialog, VerifyDialog
import stamps
from convertui import ConvertDialog, open_external
from createui import CreatePdfDialog
from pagemarksui import PageMarksDialog
from formatbar import FormatBar
from icons import Tooltip, icon_bar, ttk_image
from tabbar import DocTabBar
from panels import (BRAND, BRAND_DEEP, BRAND_HOVER, BRAND_PRESS, BRAND_TINT, EDGE, INK, IS_WIN, MUTED, place_dialog,
                    PAPER, SUNKEN, SURFACE, UI_FONT, AboutTab, CompressTab, OcrTab, PagesTab, RedactTab,
                    Styler, ToolWindow, Worker, ask_password, log_dir, log_error, open_in_explorer,
                    same_file, section_title, show_error)

ZOOM_CHOICES = ["50%", "75%", "100%", "125%", "150%", "200%", "300%", "400%",
                "Lebar halaman", "Satu halaman"]
PDF_TYPES = [("Berkas PDF", "*.pdf"), ("Semua berkas", "*.*")]
RECENT_FILE = "terbaru.json"
MAX_RECENT = 10


def load_recent() -> list[str]:
    try:
        with open(os.path.join(log_dir(), RECENT_FILE), encoding="utf-8") as f:
            items = json.load(f)
        return [p for p in items if isinstance(p, str)][:MAX_RECENT]
    except (OSError, ValueError):
        return []


def save_recent(items: list[str]) -> None:
    try:
        with open(os.path.join(log_dir(), RECENT_FILE), "w", encoding="utf-8") as f:
            json.dump(items[:MAX_RECENT], f, ensure_ascii=False, indent=1)
    except OSError:
        pass


MARK_COLORS = [("Kuning", "#ffe14d"), ("Hijau", "#8ee38a"), ("Biru muda", "#80d8ff"), ("Merah muda", "#ff9fd1"),
               ("Oranye", "#ffb54d")]
LINE_COLORS = [("Merah", "#c0392b"), ("Biru", "#1f5fa8"), ("Hijau", "#2e7d32"), ("Hitam", "#000000"),
               ("Oranye", "#d35400")]
TEXT_COLORS = [("Hitam", "#000000"), ("Biru", "#0066cc"), ("Merah", "#c00000"), ("Hijau", "#00803c"),
               ("Abu-abu", "#595959")]


class RangeDialog(tk.Toplevel):
    """Dialog rentang halaman untuk ekstrak dan pisah."""

    def __init__(self, parent, title: str, n_pages: int, initial: str, split: bool):
        super().__init__(parent, background=PAPER)
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        self.n = n_pages
        self.split = split
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=f"Dokumen berisi {n_pages} halaman.").grid(row=0, column=0, columnspan=3, sticky="w")
        self.mode = tk.StringVar(value="ranges")
        self.k = tk.IntVar(value=1)
        self.ranges = tk.StringVar(value=initial)
        row = 1
        if split:
            ttk.Radiobutton(frm, text="Setiap", variable=self.mode, value="every").grid(row=1, column=0, sticky="w",
                                                                                      pady=(10, 0))
            ttk.Spinbox(frm, from_=1, to=max(1, n_pages), textvariable=self.k, width=6).grid(row=1, column=1,
                                                                                           sticky="w", pady=(10, 0))
            ttk.Label(frm, text="halaman menjadi satu berkas").grid(row=1, column=2, sticky="w", pady=(10, 0))
            ttk.Radiobutton(frm, text="Rentang:", variable=self.mode, value="ranges").grid(row=2, column=0,
                                                                                         sticky="w", pady=(6, 0))
            row = 2
        else:
            ttk.Label(frm, text="Halaman yang diambil:").grid(row=1, column=0, sticky="w", pady=(10, 0))
        entry = ttk.Entry(frm, textvariable=self.ranges, width=30)
        entry.grid(row=row, column=1, columnspan=2, sticky="we", pady=(6 if split else 10, 0))
        hint = ("Contoh: 1-3, 4, 5-   (setiap bagian yang dipisah koma menjadi satu berkas)" if split
                else "Contoh: 1-3, 7, 10-   (semua bagian digabung menjadi satu berkas)")
        ttk.Label(frm, text=hint, style="Muted.TLabel").grid(row=row + 1, column=0, columnspan=3, sticky="w",
                                                            pady=(2, 0))
        btns = ttk.Frame(frm)
        btns.grid(row=row + 2, column=0, columnspan=3, sticky="e", pady=(16, 0))
        ttk.Button(btns, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="Lanjut, pilih lokasi simpan…", style="Accent.TButton",
                   command=self._ok).pack(side="right", padx=6)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._ok())
        place_dialog(self)
        self.grab_set()
        entry.focus_set()
        entry.select_range(0, "end")
        self.wait_window()

    def _ok(self):
        try:
            if self.split and self.mode.get() == "every":
                self.result = core.split_every(self.n, int(self.k.get()))
            else:
                groups = core.parse_ranges(self.ranges.get(), self.n)
                self.result = groups if self.split else [sorted({p for g in groups for p in g})]
        except (ValueError, tk.TclError) as e:
            messagebox.showerror(core.APP_NAME, str(e), parent=self)
            return
        self.destroy()


class ChoiceDialog(tk.Toplevel):
    """Dialog pilihan tingkat kompresi untuk dokumen yang sedang dibuka."""

    def __init__(self, parent):
        super().__init__(parent, background=PAPER)
        self.title("Kompres dokumen ini")
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        self.preset = tk.StringVar(value="sedang")
        self.gray = tk.BooleanVar(value=False)
        ttk.Label(frm, text="Tingkat kompresi").pack(anchor="w")
        for key, p in core.COMPRESS_PRESETS.items():
            ttk.Radiobutton(frm, text=p["label"], variable=self.preset, value=key).pack(anchor="w", pady=1)
        ttk.Checkbutton(frm, text="Ubah gambar menjadi abu-abu", variable=self.gray).pack(anchor="w", pady=(8, 0))
        ttk.Label(frm, text="Hasilnya disimpan sebagai berkas baru. Dokumen yang terbuka tidak berubah.",
                  style="Muted.TLabel").pack(anchor="w", pady=(8, 0))
        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(14, 0))
        ttk.Button(btns, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="Lanjut, pilih lokasi simpan…", style="Accent.TButton",
                   command=self._ok).pack(side="right", padx=6)
        self.bind("<Escape>", lambda e: self.destroy())
        place_dialog(self)
        self.grab_set()
        self.focus_set()
        self.wait_window()

    def _ok(self):
        self.result = (self.preset.get(), self.gray.get())
        self.destroy()


class App:
    def __init__(self, files: Optional[list[str]] = None):
        if IS_WIN:
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:  # noqa: BLE001
                pass
        self.root = tk.Tk()
        self.root.report_callback_exception = self._callback_error
        self.root.title(core.APP_NAME)
        self.root.configure(background=PAPER)
        self.scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        width = min(int(1280 * self.scale), self.root.winfo_screenwidth() - 40)
        height = min(int(860 * self.scale), self.root.winfo_screenheight() - 80)
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(min(int(900 * self.scale), width), min(int(600 * self.scale), height))
        icon = os.path.join(core.app_dir(), "icon.png")
        if os.path.exists(icon):
            try:
                self._icon = tk.PhotoImage(file=icon)
                self.root.iconphoto(True, self._icon)
            except tk.TclError:
                pass
        Styler(self.root, self.scale).apply()
        self._ribbon_style()

        self.worker = Worker(self.root)
        self.tool = tk.StringVar(value="teks")
        self.color = tk.StringVar(value="#C0392B")       # garis bawah, coret, bentuk, pena
        self.mark_color = tk.StringVar(value="#FFE14D")  # stabilo
        self.text_color = tk.StringVar(value="#000000")  # teks baru
        self.fill_color = tk.StringVar(value="")         # isi bentuk; kosong berarti tanpa isian
        self.cloudy = tk.BooleanVar(value=False)
        self.opacity = tk.StringVar(value="100%")
        self.LINE_COLORS = LINE_COLORS
        self.stamp_item: Optional[dict] = None
        self.font_size = tk.IntVar(value=12)
        self.stroke = tk.DoubleVar(value=1.5)
        self.form_highlight = tk.BooleanVar(value=True)
        self.recent = load_recent()
        self.fonts_ready = False
        self.views: list[DocView] = []
        self.doc_widgets: list[tk.Widget] = []
        self.tool_windows: dict[str, ToolWindow] = {}

        self._build_header()
        self._build_ribbon()
        self.content = ttk.Frame(self.root)
        self.content.pack(fill="both", expand=True)
        self.tabbar = DocTabBar(self.content, self)
        self.tabs = ttk.Notebook(self.content, style="Docs.TNotebook", takefocus=0)
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self._on_tab_changed())
        self.start = self._build_start()
        self._build_statusbar()
        self._bind_keys()
        self.tool.trace_add("write", lambda *a: self._on_tool_changed())
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self._show_start()
        self._update_state()
        for f in files or []:
            self.open_path(f)

    def _ribbon_style(self):
        st = ttk.Style(self.root)
        st.configure("Ribbon.TNotebook", background=PAPER, bordercolor=EDGE, tabmargins=(8, 4, 8, 0))
        st.configure("Ribbon.TNotebook.Tab", background=PAPER, foreground=INK, padding=(16, 5), bordercolor=PAPER,
                     lightcolor=PAPER)
        st.map("Ribbon.TNotebook.Tab",
               background=[("selected", SURFACE), ("active", BRAND_TINT)],
               lightcolor=[("selected", SURFACE)],
               bordercolor=[("selected", EDGE)],
               font=[("selected", (UI_FONT, 10, "bold"))],
               expand=[("selected", (0, 2, 0, 0))])
        st.configure("Ribbon.TFrame", background=SURFACE)
        st.configure("Group.TLabel", background=SURFACE, foreground=MUTED, font=(UI_FONT, 9))
        st.configure("Ribbon.TLabel", background=SURFACE, foreground=INK)
        st.configure("Ribbon.TCheckbutton", background=SURFACE, foreground=INK)
        st.map("Ribbon.TCheckbutton", background=[("active", BRAND_TINT), ("disabled", SURFACE)])
        st.configure("Rib.TButton", background=SURFACE, bordercolor=SURFACE, lightcolor=SURFACE, darkcolor=SURFACE,
                     padding=(8, 3), width=0)
        st.map("Rib.TButton",
               background=[("disabled", SURFACE), ("pressed", "#DCEBCF"), ("active", BRAND_TINT)],
               bordercolor=[("focus", BRAND_DEEP), ("active", BRAND_DEEP)],
               lightcolor=[("focus", BRAND_DEEP), ("pressed", "#DCEBCF"), ("active", BRAND_TINT)],
               darkcolor=[("focus", BRAND_DEEP), ("pressed", "#DCEBCF"), ("active", BRAND_TINT)])
        st.configure("Side.Toolbutton", background=PAPER, foreground=INK, bordercolor=EDGE, lightcolor=PAPER,
                     darkcolor=PAPER, padding=(8, 2), anchor="center", width=0)
        st.map("Side.Toolbutton",
               background=[("selected", BRAND), ("active", BRAND_TINT)],
               bordercolor=[("selected", BRAND_DEEP), ("focus", BRAND_DEEP)],
               lightcolor=[("selected", BRAND), ("active", BRAND_TINT)],
               darkcolor=[("selected", BRAND), ("active", BRAND_TINT)])
        st.configure("RibTool.Toolbutton", background=SURFACE, foreground=INK, bordercolor=SURFACE,
                     lightcolor=SURFACE, darkcolor=SURFACE, padding=(8, 3), anchor="center", width=0)
        st.map("RibTool.Toolbutton",
               background=[("disabled", SURFACE), ("selected", BRAND), ("active", BRAND_TINT)],
               bordercolor=[("selected", BRAND_DEEP), ("focus", BRAND_DEEP), ("active", BRAND_DEEP)],
               lightcolor=[("focus", BRAND_DEEP), ("selected", BRAND), ("active", BRAND_TINT)],
               darkcolor=[("focus", BRAND_DEEP), ("selected", BRAND), ("active", BRAND_TINT)],
               foreground=[("disabled", "#6B7766")],
               font=[("selected", (UI_FONT, 10, "bold"))])
        st.configure("Rib.TMenubutton", background=SURFACE, bordercolor=SURFACE, lightcolor=SURFACE,
                     darkcolor=SURFACE, arrowcolor=INK, padding=(10, 5))
        st.map("Rib.TMenubutton", background=[("active", BRAND_TINT)],
               bordercolor=[("focus", BRAND_DEEP), ("active", BRAND_DEEP)])
        st.configure("RibArrow.TMenubutton", background=SURFACE, bordercolor=SURFACE, lightcolor=SURFACE,
                     darkcolor=SURFACE, arrowcolor=INK, padding=(0, 5), arrowsize=8)
        st.map("RibArrow.TMenubutton", background=[("active", BRAND_TINT)],
               bordercolor=[("focus", BRAND_DEEP), ("active", BRAND_DEEP)])
        # Tab bawaan Notebook disembunyikan; tab dokumen digambar oleh DocTabBar.
        st.configure("Docs.TNotebook", background=PAPER, borderwidth=0, tabmargins=(0, 0, 0, 0))
        st.layout("Docs.TNotebook.Tab", [])
        st.configure("TabAction.TButton", background=PAPER, bordercolor=PAPER, lightcolor=PAPER, darkcolor=PAPER,
                     padding=(8, 2), width=0)
        st.map("TabAction.TButton",
               background=[("disabled", PAPER), ("pressed", "#DCEBCF"), ("active", BRAND_TINT)],
               foreground=[("disabled", "#6B7766")],
               bordercolor=[("focus", BRAND_DEEP), ("active", BRAND_DEEP)],
               lightcolor=[("pressed", "#DCEBCF"), ("active", BRAND_TINT)],
               darkcolor=[("pressed", "#DCEBCF"), ("active", BRAND_TINT)])
        st.configure("Quick.TButton", background=BRAND, bordercolor=BRAND, lightcolor=BRAND, darkcolor=BRAND,
                     padding=(10, 3), width=0)
        st.map("Quick.TButton",
               background=[("disabled", BRAND), ("pressed", BRAND_PRESS), ("active", BRAND_HOVER)],
               foreground=[("disabled", "#4F5B4A")],
               bordercolor=[("focus", INK), ("active", BRAND_DEEP)],
               lightcolor=[("focus", INK), ("pressed", BRAND_PRESS), ("active", BRAND_HOVER)],
               darkcolor=[("focus", INK), ("pressed", BRAND_PRESS), ("active", BRAND_HOVER)])
        st.configure("QuickIcon.TButton", background=BRAND, bordercolor=BRAND, lightcolor=BRAND, darkcolor=BRAND,
                     padding=(6, 3), width=0)
        st.map("QuickIcon.TButton",
               background=[("disabled", BRAND), ("pressed", BRAND_PRESS), ("active", BRAND_HOVER)],
               bordercolor=[("focus", INK), ("active", BRAND_DEEP)],
               lightcolor=[("focus", INK), ("pressed", BRAND_PRESS), ("active", BRAND_HOVER)],
               darkcolor=[("focus", INK), ("pressed", BRAND_PRESS), ("active", BRAND_HOVER)])
        st.configure("Recent.TButton", anchor="w", width=0, padding=(12, 5))
        st.configure("Status.TFrame", background=SUNKEN)
        st.configure("StatusIcon.TButton", background=SUNKEN, bordercolor=SUNKEN, lightcolor=SUNKEN,
                     darkcolor=SUNKEN, padding=(4, 1), width=0)
        st.map("StatusIcon.TButton", background=[("disabled", SUNKEN), ("pressed", "#DCEBCF"), ("active", BRAND_TINT)],
               bordercolor=[("focus", BRAND_DEEP), ("active", BRAND_DEEP)])
        st.configure("Status.TLabel", background=SUNKEN, foreground=INK)

    def _build_header(self):
        s = self.scale
        header = tk.Frame(self.root, background=BRAND)
        header.pack(fill="x")
        tk.Label(header, text=core.APP_NAME, background=BRAND, foreground=INK,
                 font=(UI_FONT, 13, "bold")).pack(side="left", padx=(14, 14), pady=int(5 * s))
        quick = (("save", "Simpan (Ctrl+S)", self.save), ("print", "Cetak (Ctrl+P)", self.print_current),
                 ("undo", "Urungkan (Ctrl+Z)", self.undo),
                 ("redo", "Ulangi (Ctrl+Y)", self.redo))
        btns = []
        for name, tip, cmd in quick:
            b = ttk.Button(header, image=ttk_image(name, 20 * s), style="QuickIcon.TButton", command=cmd)
            b.pack(side="left", padx=(0, 2))
            Tooltip(b, tip)
            btns.append(b)
        self.q_save, self.q_print, self.q_undo, self.q_redo = btns
        tk.Label(header, text="Berkas diproses di komputer ini dan tidak dikirim ke internet.",
                 background=BRAND, foreground=INK, font=(UI_FONT, 9)).pack(side="right", padx=14)
        tk.Frame(self.root, background=BRAND_DEEP, height=2).pack(fill="x")

    def _group(self, parent, title: str) -> ttk.Frame:
        outer = ttk.Frame(parent, style="Ribbon.TFrame")
        outer.pack(side="left", fill="y", padx=(4, 0))
        inner = ttk.Frame(outer, style="Ribbon.TFrame")
        inner.pack(side="top", fill="both", expand=True, pady=(6, 0))
        ttk.Label(outer, text=title, style="Group.TLabel").pack(side="bottom", pady=(2, 4))
        tk.Frame(parent, background="#C9D3C1", width=1).pack(side="left", fill="y", padx=(6, 2), pady=6)
        return inner

    def _decorate(self, b, text: str, icon: Optional[str], only: bool, tip: Optional[str]):
        """Ikon di atas label seperti pita Nitro. Tombol yang simbolnya sudah umum dikenal
        (simpan, perbesar, putar, garis bawah, bentuk) cukup ikon dengan tooltip."""
        if icon:
            img = ttk_image(icon, (20 if only else 24) * self.scale)
            if img:
                b.configure(image=img, compound="image" if only else "top")
        if only or tip:
            Tooltip(b, tip or text)

    def _btn(self, parent, text: str, cmd, needs_doc: bool = True, icon: Optional[str] = None,
             only: bool = False, tip: Optional[str] = None) -> ttk.Button:
        b = ttk.Button(parent, text=text, style="Rib.TButton", command=cmd, takefocus=1)
        self._decorate(b, text, icon, only, tip)
        b.pack(side="left", padx=1, fill="y")
        if needs_doc:
            self.doc_widgets.append(b)
        return b

    def _tool(self, parent, text: str, value: str, icon: Optional[str] = None, only: bool = False,
              tip: Optional[str] = None) -> ttk.Radiobutton:
        b = ttk.Radiobutton(parent, text=text, value=value, variable=self.tool, style="RibTool.Toolbutton")
        self._decorate(b, text, icon, only, tip)
        b.pack(side="left", padx=1, fill="y")
        self.doc_widgets.append(b)
        return b

    def _swatch(self, hexcolor: str):
        """Kotak warna kecil untuk menu pilihan warna."""
        cache = self.__dict__.setdefault("_swatch_cache", {})
        if hexcolor not in cache:
            px = int(14 * self.scale)
            img = Image.new("RGB", (px, px), hexcolor)
            for i in range(px):  # tepi tipis agar warna terang tetap terlihat batasnya
                for xy in ((i, 0), (i, px - 1), (0, i), (px - 1, i)):
                    img.putpixel(xy, (126, 138, 126))
            cache[hexcolor] = ImageTk.PhotoImage(img)
        return cache[hexcolor]

    @staticmethod
    def color_palette(kind: str):
        """Pilihan warna yang cocok untuk jenis anotasi, atau None bila warnanya tidak bisa diganti."""
        if kind == "Highlight":
            return MARK_COLORS
        if kind == "FreeText":
            return TEXT_COLORS
        if kind in ("Underline", "StrikeOut", "Squiggly", "Square", "Circle", "Line", "PolyLine", "Polygon", "Ink",
                    "Text"):
            return LINE_COLORS
        return None

    def _color_menu(self, parent, text: str, var: tk.StringVar, palette, icon: str, tip: str, kinds: tuple):
        """Tombol warna dengan pilihan siap pakai. Memilih warna juga mengganti warna anotasi terpilih
        yang jenisnya cocok (kinds)."""
        btn = ttk.Menubutton(parent, text=text, style="Rib.TMenubutton")
        menu = tk.Menu(btn, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                       activeforeground=INK, font=(UI_FONT, 10))

        def show():
            img = icon_bar(icon, 24 * self.scale, var.get())
            if img:
                btn.configure(image=img, compound="top")

        def choose(c: Optional[str]):
            if c is None:
                _rgb, c = colorchooser.askcolor(var.get(), parent=self.root, title=text)
                if not c:
                    return
            var.set(c.lower())
            show()
            v = self.view
            if v is not None and v.sel_annot:
                v.recolor_selected(var.get(), kinds)

        for label, hexcolor in palette:
            menu.add_command(label=label, image=self._swatch(hexcolor), compound="left",
                             command=lambda c=hexcolor: choose(c))
        menu.add_separator()
        menu.add_command(label="Warna lain…", command=lambda: choose(None))
        btn.configure(menu=menu)
        show()
        btn.pack(side="left", padx=1, fill="y")
        Tooltip(btn, tip)
        return btn

    def _build_ribbon(self):
        rb = ttk.Notebook(self.root, style="Ribbon.TNotebook")
        rb.pack(fill="x")
        self.ribbon = rb

        def tab(title):
            f = ttk.Frame(rb, style="Ribbon.TFrame", padding=(4, 0))
            rb.add(f, text=title)
            return f

        t = tab("Berkas")
        g = self._group(t, "Dokumen")
        self._btn(g, "Buka", self.open_dialog, needs_doc=False, icon="open", tip="Buka PDF (Ctrl+O)")
        self._btn(g, "Buat PDF", self.create_pdf, needs_doc=False, icon="create_pdf",
                  tip="Buat PDF dari gambar, Word, Excel, PowerPoint, atau PDF lain")
        self._btn(g, "Simpan", self.save, icon="save", tip="Simpan (Ctrl+S)")
        self._btn(g, "Simpan sebagai", self.save_as, icon="save_as", tip="Simpan sebagai (Ctrl+Shift+S)")
        self._btn(g, "Cetak", self.print_current, icon="print", tip="Cetak ke printer (Ctrl+P)")
        self._btn(g, "Tutup", self.close_current, icon="close_doc", tip="Tutup dokumen (Ctrl+W)")
        g = self._group(t, "Riwayat")
        self.recent_btn = ttk.Menubutton(g, text="Berkas terbaru", style="Rib.TMenubutton")
        img = ttk_image("history", 24 * self.scale)
        if img:
            self.recent_btn.configure(image=img, compound="top")
        self.recent_menu = tk.Menu(self.recent_btn, tearoff=0, background=SURFACE, foreground=INK,
                                   activebackground=BRAND, activeforeground=INK, font=(UI_FONT, 10))
        self.recent_btn.configure(menu=self.recent_menu)
        self.recent_btn.pack(side="left", padx=1, fill="y")
        g = self._group(t, "Aplikasi")
        self._btn(g, "Tentang", lambda: self.open_tool("tentang"), needs_doc=False, icon="info",
                  tip="Tentang aplikasi")
        self._btn(g, "Keluar", self.quit, needs_doc=False, icon="exit")

        t = tab("Beranda")
        g = self._group(t, "Alat")
        self._tool(g, "Tangan", "tangan", icon="hand", tip="Geser halaman")
        self._tool(g, "Pilih teks", "teks", icon="select_text")
        self._tool(g, "Pilih objek", "objek", icon="select_object",
                   tip="Pilih stabilo, catatan, bentuk, stempel, atau tutup putih untuk dipindah, diubah, atau dihapus")
        self._tool(g, "Edit", "edit", icon="edit_content", tip="Edit teks dan gambar langsung di halaman")
        g = self._group(t, "Tampilan")
        self._btn(g, "Lebar halaman", lambda: self._view_do(lambda v: v.fit("width")), icon="fit_width",
                  only=True, tip="Sesuaikan dengan lebar halaman (Ctrl+0)")
        self._btn(g, "Satu halaman", lambda: self._view_do(lambda v: v.fit("page")), icon="fit_page",
                  only=True, tip="Tampilkan satu halaman penuh")
        g = self._group(t, "Navigasi")
        self._btn(g, "Halaman sebelumnya", lambda: self._view_do(lambda v: v.step_page(-1)), icon="prev",
                  only=True, tip="Halaman sebelumnya (Page Up)")
        self._btn(g, "Halaman berikutnya", lambda: self._view_do(lambda v: v.step_page(1)), icon="next",
                  only=True, tip="Halaman berikutnya (Page Down)")
        self._btn(g, "Cari", lambda: self._view_do(lambda v: v.open_find()), icon="search", only=True,
                  tip="Cari teks (Ctrl+F)")
        g = self._group(t, "Teks terpilih")
        self._btn(g, "Salin", lambda: self._view_do(lambda v: v.copy_selection()), icon="copy", only=True,
                  tip="Salin teks terpilih (Ctrl+C)")
        self._btn(g, "Stabilo", lambda: self._view_do(lambda v: v.markup_selection("highlight")),
                  icon="highlight", tip="Beri stabilo pada teks terpilih")

        t = tab("Edit")
        g = self._group(t, "Edit langsung")
        self._tool(g, "Edit teks & gambar", "edit", icon="edit_content")
        g = self._group(t, "Tambah")
        self._tool(g, "Teks", "tambah_teks", icon="add_text", tip="Tambah kotak teks baru")
        self._tool(g, "Gambar", "gambar", icon="add_image", tip="Sisipkan gambar atau tanda tangan")
        g = self._group(t, "Hapus & tutup")
        self._tool(g, "Hapus isi area", "hapus_area", icon="erase_area",
                   tip="Hapus permanen teks, gambar, dan garis di dalam kotak yang ditarik")
        self._tool(g, "Tutup putih", "tutup_putih", icon="whiteout",
                   tip="Tutup tampilan dengan kotak putih yang bisa dipindah atau dihapus lagi (bukan redaksi)")
        g = self._group(t, "Objek terpilih")
        self._tool(g, "Pilih", "objek", icon="select_object",
                   tip="Pilih stabilo, catatan, bentuk, stempel, atau tutup putih")
        self.sel_edit_btn = self._btn(g, "Ubah isi", lambda: self._view_do(lambda v: v.edit_selected_annot()),
                                      icon="annot_edit", tip="Ubah tulisan catatan atau kotak teks terpilih",
                                      needs_doc=False)
        self.sel_del_btn = self._btn(g, "Hapus", lambda: self._view_do(lambda v: v._delete_key()),
                                     icon="delete", tip="Hapus objek atau gambar terpilih (Delete)", needs_doc=False)
        g = self._group(t, "Teks baru")
        ttk.Label(g, text="Ukuran", style="Ribbon.TLabel").pack(side="left", padx=(4, 2))
        ttk.Spinbox(g, from_=6, to=72, textvariable=self.font_size, width=4).pack(side="left", padx=(0, 4))
        self._color_menu(g, "Warna huruf", self.text_color, TEXT_COLORS, "text_color",
                         "Warna huruf untuk teks baru dan kotak teks terpilih", ("FreeText",))

        t = tab("Ulas")
        g = self._group(t, "Tandai teks")
        self._tool(g, "Stabilo", "stabilo", icon="highlight")
        self._tool(g, "Garis bawah", "garis_bawah", icon="underline", only=True)
        self._tool(g, "Coret", "coret", icon="strike", only=True)
        self._color_menu(g, "Warna stabilo", self.mark_color, MARK_COLORS, "highlight",
                         "Warna stabilo baru dan stabilo terpilih", ("Highlight",))
        g = self._group(t, "Komentar")
        self._tool(g, "Catatan", "catatan", icon="note", tip="Tempel catatan di halaman")
        g = self._group(t, "Stempel")
        self.stamp_btn = ttk.Menubutton(g, text="Stempel", style="Rib.TMenubutton")
        img = ttk_image("stamp", 24 * self.scale)
        if img:
            self.stamp_btn.configure(image=img, compound="top")
        self.stamp_menu = tk.Menu(self.stamp_btn, tearoff=0, background=SURFACE, foreground=INK,
                                  activebackground=BRAND, activeforeground=INK, font=(UI_FONT, 10),
                                  postcommand=self._fill_stamp_menu)
        self.stamp_btn.configure(menu=self.stamp_menu)
        self.stamp_btn.pack(side="left", padx=1, fill="y")
        self.doc_widgets.append(self.stamp_btn)
        Tooltip(self.stamp_btn, "Pilih stempel, lalu klik di halaman")
        g = self._group(t, "Gambar bentuk")
        for text, val, ic in (("Kotak", "kotak", "rect"), ("Elips", "elips", "ellipse"),
                              ("Awan", "awan", "cloud_shape"), ("Poligon (klik titik-titik, klik ganda untuk selesai)",
                                                                "poligon", "polygon"),
                              ("Garis", "garis", "line"), ("Panah", "panah", "arrow"),
                              ("Panah dua arah", "panah_dua", "arrow_both"),
                              ("Garis berantai (klik titik-titik, klik ganda untuk selesai)", "garis_berantai",
                               "polyline"), ("Pena bebas", "pena", "pen")):
            self._tool(g, text, val, icon=ic, only=True)
        g = self._group(t, "Gaya")
        self._color_menu(g, "Warna", self.color, LINE_COLORS, "color",
                         "Warna garis bawah, coret, catatan, bentuk, dan pena, baru maupun yang terpilih",
                         ("Underline", "StrikeOut", "Squiggly", "Square", "Circle", "Line", "PolyLine", "Polygon",
                          "Ink", "Text"))
        ttk.Label(g, text="Tebal garis", style="Ribbon.TLabel").pack(side="left", padx=(8, 2))
        ttk.Spinbox(g, from_=0.5, to=12, increment=0.5, textvariable=self.stroke,
                    width=4).pack(side="left", padx=(0, 4))

        t = tab("Formulir")
        g = self._group(t, "Isi formulir")
        self._tool(g, "Isi", "tangan", icon="hand",
                   tip="Klik kolom untuk mengisinya. Alat Pilih teks juga bisa mengisi kolom.")
        b = ttk.Checkbutton(g, text="Sorot kolom", variable=self.form_highlight, style="RibTool.Toolbutton",
                            command=lambda: self._view_do(lambda v: v._draw_overlays()))
        self._decorate(b, "Sorot kolom", "fields", False, "Beri garis di sekitar setiap kolom formulir")
        b.pack(side="left", padx=1, fill="y")
        self.doc_widgets.append(b)
        self._btn(g, "Kosongkan", self.reset_form, icon="reset", tip="Kosongkan semua isian formulir")
        self._btn(g, "Ratakan", self.flatten_form, icon="flatten",
                  tip="Jadikan isian bagian halaman sehingga tidak bisa diubah lagi")
        g = self._group(t, "Tautan")
        self._tool(g, "Tautan", "tautan", icon="link_add", tip="Tarik kotak untuk membuat tautan")
        self._btn(g, "Tautan otomatis", self.auto_links, icon="auto_link",
                  tip="Jadikan alamat web dan surel yang tertulis di halaman bisa diklik")
        g = self._group(t, "Bookmark")
        self._btn(g, "Tambah", lambda: self._view_do(lambda v: (v.show_bookmarks(), v.bookmarks.add_current())),
                  icon="bookmark_add", tip="Tambah bookmark untuk halaman ini (Ctrl+B)")
        self._btn(g, "Panel bookmark", lambda: self._view_do(lambda v: v.show_bookmarks()),
                  icon="bookmarks_panel", tip="Tampilkan daftar bookmark di bilah samping")

        t = tab("Halaman")
        g = self._group(t, "Halaman ini")
        self._btn(g, "Putar ke kiri", lambda: self.page_op("rot", -90), icon="rot_left", only=True)
        self._btn(g, "Putar ke kanan", lambda: self.page_op("rot", 90), icon="rot_right", only=True)
        self._btn(g, "Naikkan", lambda: self.page_op("move", -1), icon="move_up", only=True,
                  tip="Pindahkan halaman ke atas")
        self._btn(g, "Turunkan", lambda: self.page_op("move", 1), icon="move_down", only=True,
                  tip="Pindahkan halaman ke bawah")
        self._btn(g, "Hapus", lambda: self.page_op("del"), icon="delete", tip="Hapus halaman ini")
        g = self._group(t, "Sisipkan setelah halaman ini")
        self._btn(g, "Dari PDF lain", lambda: self.page_op("insert_pdf"), icon="insert_pdf",
                  tip="Sisipkan halaman dari PDF lain")
        self._btn(g, "Halaman kosong", lambda: self.page_op("blank"), icon="blank")
        g = self._group(t, "Tanda halaman")
        self._btn(g, "Header & footer", lambda: self.open_marks("hf"), icon="header_footer")
        self._btn(g, "Nomor halaman", lambda: self.open_marks("number"), icon="page_number",
                  tip="Nomor halaman, misalnya Halaman 1 dari 5")
        self._btn(g, "Bates", lambda: self.open_marks("bates"), icon="bates",
                  tip="Nomor Bates berurutan, misalnya KPP-000001")
        self._btn(g, "Watermark", lambda: self.open_marks("wm"), icon="watermark",
                  tip="Teks atau gambar samar di setiap halaman, misalnya RAHASIA")
        g = self._group(t, "Potong")
        self._tool(g, "Potong", "potong", icon="crop", tip="Tarik kotak bagian halaman yang dipertahankan")
        self._btn(g, "Batalkan potongan", self.uncrop, icon="uncrop", tip="Kembalikan halaman ke ukuran asli")
        g = self._group(t, "Ambil halaman")
        self._btn(g, "Ekstrak", self.extract_pages, icon="extract", tip="Simpan sebagian halaman sebagai PDF baru")
        self._btn(g, "Pisahkan", self.split_document, icon="split", tip="Pecah dokumen menjadi beberapa PDF")

        t = tab("Lindungi")
        g = self._group(t, "Data sensitif")
        self._btn(g, "Redaksi permanen", self.open_redaction, icon="redact",
                  tip="Hapus permanen NIK, NPWP, dan data lain")
        self._btn(g, "Bersihkan metadata", self.clean_metadata, icon="metadata")
        g = self._group(t, "Password & izin")
        self._btn(g, "Kunci & batasi", self.protect_dialog, icon="lock",
                  tip="Simpan salinan dengan password dan izin (AES-256)")
        self.pw_remove_btn = self._btn(g, "Buka kunci", self.save_without_password, icon="unlock",
                                       tip="Simpan salinan tanpa password dan tanpa batasan")
        self.perm_btn = self._btn(g, "Buka izin", self.unlock_permissions, icon="permissions",
                                  tip="Masukkan password pemilik untuk membuka batasan di sesi ini")
        g = self._group(t, "Tanda tangan digital")
        self._tool(g, "Tandatangani", "ttd_digital", icon="sign_doc",
                   tip="Tarik kotak tempat tanda tangan digital bersertifikat")
        self._btn(g, "Periksa", lambda: self._view_do(lambda v: self.verify_signatures(v)), icon="verify",
                  tip="Periksa keabsahan tanda tangan digital di dokumen ini")
        self._btn(g, "ID digital", self.manage_ids, needs_doc=False, icon="certificate",
                  tip="Buat, impor, atau bagikan ID digital")

        t = tab("Alat")
        g = self._group(t, "Konversi")
        self._btn(g, "Ke Word", lambda: self.convert_current("word"), icon="to_word",
                  tip="Ubah PDF menjadi dokumen Word (.docx)")
        self._btn(g, "Ke Excel", lambda: self.convert_current("excel"), icon="to_excel",
                  tip="Ambil tabel PDF ke Excel (.xlsx)")
        self._btn(g, "Ke gambar", lambda: self.convert_current("image"), icon="to_image",
                  tip="Simpan halaman sebagai PNG atau JPG")
        g = self._group(t, "Bandingkan")
        self._btn(g, "Bandingkan dokumen", self.compare_current, icon="compare",
                  tip="Bandingkan teks dokumen ini dengan versi lain")
        g = self._group(t, "Dokumen ini")
        self._btn(g, "Kompres", self.compress_current, icon="compress", tip="Simpan versi berukuran lebih kecil")
        self._btn(g, "OCR", self.ocr_current, icon="ocr", tip="Jadikan halaman hasil scan bisa dicari dan disalin")
        g = self._group(t, "Banyak berkas")
        self._btn(g, "Gabungkan", lambda: self.open_tool("gabung"), needs_doc=False, icon="merge",
                  tip="Gabungkan dan susun banyak PDF")
        self._btn(g, "Kompres banyak", lambda: self.open_tool("kompres"), needs_doc=False, icon="compress_many")
        self._btn(g, "OCR banyak", lambda: self.open_tool("ocr"), needs_doc=False, icon="ocr_many")

        # Tab konteks: hanya tampil selama kotak edit teks terbuka.
        self.format_tab = tab("Format teks")
        self.format_bar = FormatBar(self, self.format_tab)
        rb.hide(self.format_tab)
        self.shape_tab = tab("Format bentuk")
        self.shape_bar = ShapeFormatBar(self, self.shape_tab)
        rb.hide(self.shape_tab)

        rb.select(1)
        tk.Frame(self.root, background=EDGE, height=1).pack(fill="x")

    def _build_start(self) -> ttk.Frame:
        s = self.scale
        f = ttk.Frame(self.content, padding=(int(40 * s), int(30 * s)))
        section_title(f, "", "Buka dokumen PDF").pack(anchor="w")
        ttk.Label(f, style="Muted.TLabel",
                  text="Baca, cari, tandai, dan sunting PDF tanpa koneksi internet. "
                       "Pilih berkas, atau buka dari daftar berkas terbaru.").pack(anchor="w", pady=(4, 12))
        first = ttk.Frame(f)
        first.pack(anchor="w")
        ttk.Button(first, text="Buka PDF… (Ctrl+O)", style="Accent.TButton", command=self.open_dialog).pack(side="left")
        ttk.Button(first, text="Buat PDF dari gambar atau dokumen Office…", command=self.create_pdf).pack(
            side="left", padx=8)
        ttk.Label(f, text="Berkas terbaru", style="Section.TLabel").pack(anchor="w", pady=(24, 6))
        self.recent_box = ttk.Frame(f)
        self.recent_box.pack(anchor="w", fill="x")
        ttk.Label(f, text="Alat untuk banyak berkas", style="Section.TLabel").pack(anchor="w", pady=(24, 6))
        row = ttk.Frame(f)
        row.pack(anchor="w")
        ttk.Button(row, text="Gabungkan dan susun berkas…", command=lambda: self.open_tool("gabung")).pack(side="left")
        ttk.Button(row, text="Kompres banyak berkas…", command=lambda: self.open_tool("kompres")).pack(side="left", padx=6)
        ttk.Button(row, text="OCR banyak berkas…", command=lambda: self.open_tool("ocr")).pack(side="left")
        return f

    def _refresh_recent(self):
        for w in self.recent_box.winfo_children():
            w.destroy()
        self.recent_menu.delete(0, "end")
        existing = [p for p in self.recent if os.path.exists(p)]
        if not existing:
            ttk.Label(self.recent_box, text="Belum ada berkas yang pernah dibuka di aplikasi ini.",
                      style="Muted.TLabel").pack(anchor="w")
            self.recent_menu.add_command(label="Belum ada berkas terbaru", state="disabled")
            return
        for p in existing:
            ttk.Button(self.recent_box, text=f"{os.path.basename(p)}    ({os.path.dirname(p)})", style="Recent.TButton",
                       command=lambda p=p: self.open_path(p)).pack(anchor="w", pady=1)
            self.recent_menu.add_command(label=p, command=lambda p=p: self.open_path(p))

    def _build_statusbar(self):
        bar = ttk.Frame(self.root, style="Status.TFrame", padding=(10, 3))
        bar.pack(fill="x", side="bottom")
        self.status_lbl = ttk.Label(bar, text="", style="Status.TLabel")
        self.status_lbl.pack(side="left")
        self.progress = ttk.Progressbar(bar, mode="determinate", length=int(180 * self.scale))
        right = ttk.Frame(bar, style="Status.TFrame")
        right.pack(side="right")
        self.status_right = right
        ttk.Label(right, text="Halaman", style="Status.TLabel").pack(side="left")
        self.page_var = tk.StringVar(value="")
        self.page_entry = ttk.Entry(right, textvariable=self.page_var, width=5, justify="center")
        self.page_entry.pack(side="left", padx=4)
        self.page_entry.bind("<Return>", self._goto_entered)
        self.page_total = ttk.Label(right, text="", style="Status.TLabel")
        self.page_total.pack(side="left", padx=(0, 14))
        # Zoom di pojok kanan bawah seperti Nitro: perkecil, persentase (pilih atau ketik), perbesar.
        zout = ttk.Button(right, image=ttk_image("zoom_out", 16 * self.scale), style="StatusIcon.TButton",
                          command=lambda: self._view_do(lambda v: v.zoom_by(1 / 1.2)))
        zout.pack(side="left")
        Tooltip(zout, "Perkecil (Ctrl+tanda kurang)")
        self.zoom_var = tk.StringVar(value="")
        self.zoom_box = ttk.Combobox(right, textvariable=self.zoom_var, width=19, values=ZOOM_CHOICES)
        self.zoom_box.pack(side="left", padx=2)
        self.zoom_box.bind("<<ComboboxSelected>>", lambda e: self._zoom_entered())
        self.zoom_box.bind("<Return>", lambda e: (self._zoom_entered(), "break")[1])
        Tooltip(self.zoom_box, "Pilih atau ketik persentase zoom, lalu Enter")
        zin = ttk.Button(right, image=ttk_image("zoom_in", 16 * self.scale), style="StatusIcon.TButton",
                         command=lambda: self._view_do(lambda v: v.zoom_by(1.2)))
        zin.pack(side="left")
        Tooltip(zin, "Perbesar (Ctrl+tanda tambah)")
        self.doc_widgets += [zout, self.zoom_box, zin]
        self.doc_widgets.append(self.page_entry)

    def _bind_keys(self):
        r = self.root

        def guarded(fn):
            def handler(e):
                if isinstance(e.widget, (tk.Text, tk.Entry, ttk.Entry, ttk.Spinbox)) and e.widget is not self.page_entry:
                    return None
                fn()
                return "break"
            return handler
        r.bind_all("<Control-o>", lambda e: (self.open_dialog(), "break")[1])
        r.bind_all("<Control-s>", lambda e: (self.save(), "break")[1])
        r.bind_all("<Control-S>", lambda e: (self.save_as(), "break")[1])
        r.bind_all("<Control-w>", lambda e: (self.close_current(), "break")[1])
        r.bind_all("<Control-p>", lambda e: (self.print_current(), "break")[1])
        r.bind_all("<Control-z>", guarded(self.undo))
        r.bind_all("<Control-y>", guarded(self.redo))
        r.bind_all("<Control-Z>", guarded(self.redo))
        # Di mode edit, Ctrl+B berarti tebal; jangan sampai malah membuka dialog bookmark.
        r.bind_all("<Control-b>", guarded(lambda: None if self.tool.get() == "edit" else self._view_do(
            lambda v: (v.show_bookmarks(), v.bookmarks.add_current()))))
        r.bind_all("<Control-f>", lambda e: (self._view_do(lambda v: v.open_find()), "break")[1])
        r.bind_all("<Control-plus>", guarded(lambda: self._view_do(lambda v: v.zoom_by(1.2))))
        r.bind_all("<Control-equal>", guarded(lambda: self._view_do(lambda v: v.zoom_by(1.2))))
        r.bind_all("<Control-minus>", guarded(lambda: self._view_do(lambda v: v.zoom_by(1 / 1.2))))
        r.bind_all("<Control-Key-0>", guarded(lambda: self._view_do(lambda v: v.fit("width"))))
        r.bind_all("<Control-Tab>", lambda e: (self._next_tab(1), "break")[1])
        r.bind_all("<Control-Shift-Tab>", lambda e: (self._next_tab(-1), "break")[1])
        r.bind_all("<MouseWheel>", self._route_wheel)

    def _route_wheel(self, e):
        """Roda mouse menggulir widget di bawah penunjuk, bukan widget yang sedang fokus."""
        w = self.root.winfo_containing(e.x_root, e.y_root)
        while w is not None:
            handler = getattr(w, "_wheel_handler", None)
            if handler:
                return handler(e)
            if isinstance(w, (tk.Canvas, tk.Listbox, tk.Text, ttk.Treeview)):
                w.yview_scroll(wheel_steps(e) * 3, "units")
                return "break"
            w = w.master
        return None

    @property
    def view(self) -> Optional[DocView]:
        if not self.views:
            return None
        try:
            idx = self.tabs.index(self.tabs.select())
        except tk.TclError:
            return None
        return self.views[idx] if 0 <= idx < len(self.views) else None

    def _view_do(self, fn):
        v = self.view
        if v is None:
            self.set_status("Buka dokumen PDF terlebih dahulu.")
            return
        fn(v)

    def _show_start(self):
        self.tabbar.pack_forget()
        self.tabs.pack_forget()
        self._refresh_recent()
        self.start.pack(fill="both", expand=True)

    def _show_tabs(self):
        self.start.pack_forget()
        if not self.tabbar.winfo_manager():
            self.tabbar.pack(fill="x")
            self.tabs.pack(fill="both", expand=True)

    def set_status(self, text: str):
        self.status_lbl.configure(text=text)

    def report_error(self, title: str, ex: Exception):
        if isinstance(ex, E.Dibatasi):
            messagebox.showinfo(core.APP_NAME, str(ex), parent=self.root)
            return
        log_error(traceback.format_exc())
        show_error(self.root, title, ex)

    def _callback_error(self, exc, val, tb):
        """Galat yang lolos dari tombol atau tikus tidak boleh hilang diam-diam."""
        if isinstance(val, E.Dibatasi):
            messagebox.showinfo(core.APP_NAME, str(val), parent=self.root)
            return
        log_error("".join(traceback.format_exception(exc, val, tb)))
        show_error(self.root, "Terjadi galat.", val)

    def _update_state(self):
        v = self.view
        has = v is not None
        if has and not self.status_right.winfo_manager():
            # Dikemas lebih dulu agar pesan status yang panjang terpotong, bukan menghimpit kotak halaman dan zoom.
            self.status_right.pack(side="right", before=self.status_lbl)
        elif not has and self.status_right.winfo_manager():
            self.status_right.pack_forget()
        for w in self.doc_widgets:
            try:
                w.state(["!disabled"] if has else ["disabled"])
            except tk.TclError:
                pass
        self.update_selection_buttons(v)
        if self.worker.busy:
            return
        self.q_save.state(["!disabled"] if has else ["disabled"])
        self.q_print.state(["!disabled"] if has else ["disabled"])
        self.q_undo.state(["!disabled"] if has and v.document.can_undo() else ["disabled"])
        self.q_redo.state(["!disabled"] if has and v.document.can_redo() else ["disabled"])
        if has:
            self.pw_remove_btn.state(["!disabled"] if v.document.encrypted else ["disabled"])
            self.perm_btn.state(["!disabled"] if v.document.denied() else ["disabled"])
        title = core.APP_NAME
        if has:
            title = f"{'* ' if v.document.dirty else ''}{v.document.title} · {core.APP_NAME}"
        self.root.title(title)

    def update_selection_buttons(self, view: Optional[DocView] = None) -> None:
        """Ubah isi dan Hapus hanya aktif bila ada objek terpilih, agar tidak terkesan tombol mati."""
        v = view or self.view
        if v is not self.view or not hasattr(self, "sel_del_btn"):
            return
        annot = v._annot(v.sel_annot) if v is not None and v.sel_annot else None
        kind = annot.type[1] if annot is not None else None
        image = v is not None and self.tool.get() == "edit" and v.content.sel_image is not None
        self.sel_del_btn.state(["!disabled"] if annot is not None or image else ["disabled"])
        self.sel_edit_btn.state(["!disabled"] if kind in ("FreeText", "Text") else ["disabled"])

    def on_view_changed(self, view: DocView):
        if view is not self.view:
            if view in self.views:
                self._set_tab_title(view)
            return
        n = view.doc.page_count
        if self.root.focus_get() is not self.page_entry:
            self.page_var.set(str(view.current_page + 1))
        self.page_total.configure(text=f"dari {n}")
        if self.root.focus_get() is not self.zoom_box:
            mode = {"width": "Lebar halaman", "page": "Satu halaman"}.get(view.fit_mode)
            self.zoom_var.set(f"{view.zoom_percent}%" + (f" ({mode.lower()})" if mode else ""))
        self._set_tab_title(view)
        self._update_state()

    def _set_tab_title(self, view: DocView):
        if view in self.views:
            self.tabbar.refresh()

    def _on_tab_changed(self):
        self.tabbar.refresh()
        v = self.view
        if v is not None:
            self.on_view_changed(v)
            v.canvas.focus_set()
            v._update_cursor()
        self._update_state()

    def _on_tool_changed(self):
        tool = self.tool.get()
        # Petunjuk alat ditampilkan sebagai pesan status, supaya tidak berebut tempat dengan pesan lain.
        self.set_status(TOOL_HINTS.get(tool, ""))
        for v in self.views:
            v.content.commit()
            v.cancel_poly()
            if tool != "edit":
                v.content.sel_image = None
                v.content.hover = None
            v._update_cursor()
            if tool not in ("teks", "stabilo", "garis_bawah", "coret", "objek"):
                v.clear_selection()
            else:
                v._draw_overlays()
        self.shape_bar.refresh()

    def commit_edits(self):
        """Terapkan kotak edit teks yang masih terbuka sebelum menyimpan, menutup, atau mengurungkan."""
        for v in self.views:
            v.content.commit()
            v.fields.commit()

    def _zoom_entered(self):
        v = self.view
        if v is None:
            return
        text = self.zoom_var.get().strip().lower()
        if text.startswith("lebar"):
            v.fit("width")
        elif text.startswith("satu"):
            v.fit("page")
        else:
            try:
                pct = float(text.split("%")[0].split("(")[0].strip().replace(",", "."))
            except ValueError:
                self.set_status("Ketik persentase zoom, misalnya 125.")
                self.on_view_changed(v)
                return
            v.set_zoom(max(10.0, min(pct, 400.0)) / 100 * 96 / 72 * self.scale)
        v.canvas.focus_set()
        self.on_view_changed(v)

    def _goto_entered(self, _e=None):
        v = self.view
        if v is None:
            return "break"
        try:
            v.go_to(int(self.page_var.get()) - 1)
        except ValueError:
            pass
        v.canvas.focus_set()
        return "break"

    def _next_tab(self, step: int):
        if len(self.views) > 1:
            idx = (self.tabs.index(self.tabs.select()) + step) % len(self.views)
            self.tabs.select(idx)

    def open_dialog(self):
        paths = filedialog.askopenfilenames(parent=self.root, title="Buka PDF", filetypes=PDF_TYPES)
        for p in paths:
            self.open_path(p)

    def open_path(self, path: str):
        path = os.path.abspath(path)
        for i, v in enumerate(self.views):
            if v.document.path and same_file(v.document.path, path):
                self.tabs.select(i)
                return
        if not os.path.exists(path):
            messagebox.showerror(core.APP_NAME, f"Berkas tidak ditemukan:\n{path}", parent=self.root)
            self.recent = [p for p in self.recent if not same_file(p, path)]
            save_recent(self.recent)
            self._refresh_recent()
            return
        pw = None
        self.set_status(f"Membuka {os.path.basename(path)}…")
        self.root.update_idletasks()
        try:
            try:
                document = E.Document.open(path)
            except core.PasswordDiperlukan:
                pw = ask_password(self.root, path)
                if pw is None:
                    self.set_status("Pembukaan dibatalkan.")
                    return
                document = E.Document.open(path, pw)
        except Exception as ex:  # noqa: BLE001
            self.set_status("Berkas tidak bisa dibuka.")
            self.report_error(f"Berkas tidak bisa dibuka:\n{path}", ex)
            return
        self._show_tabs()
        view = DocView(self.tabs, self, document)
        self.views.append(view)
        self.tabs.add(view, text=document.title)
        self.tabbar.rebuild()
        self.tabs.select(view)
        self.recent = [path] + [p for p in self.recent if not same_file(p, path)]
        save_recent(self.recent)
        note = f"Membuka {document.title}: {document.doc.page_count} halaman."
        if view.signed:
            note += f" Berisi {view.signed} tanda tangan digital; klik tanda tangannya untuk memeriksa."
        denied = document.denied()
        if denied:
            note += " Pembuat dokumen tidak mengizinkan " + ", ".join(denied) + "."
        else:
            n_fields = F.count_fields(document.doc)
            if n_fields:
                note += f" Ada {n_fields} kolom formulir; klik kolom untuk mengisinya."
        self.set_status(note)
        self.root.after(50, lambda: view.fit("width"))

    def _ask_unsaved(self, view: DocView) -> bool:
        """True bila boleh lanjut menutup."""
        view.content.commit()
        if not view.document.dirty:
            return True
        self.tabs.select(view)
        ans = messagebox.askyesnocancel(core.APP_NAME, f"Simpan perubahan pada '{view.document.title}'?",
                                        parent=self.root)
        if ans is None:
            return False
        if ans:
            return self.save()
        return True

    def select_view(self, view: DocView):
        if view in self.views:
            self.tabs.select(view)

    def close_current(self):
        if self.view is not None:
            self.close_view(self.view)

    def close_view(self, view: DocView) -> bool:
        """Tutup satu dokumen. False bila pengguna membatalkan di pertanyaan simpan."""
        if view not in self.views or self.worker.busy:
            return False
        if not self._ask_unsaved(view):
            return False
        self.views.remove(view)
        self.tabs.forget(view)
        view.document.close()
        view.destroy()
        self.tabbar.rebuild()
        if not self.views:
            self._show_start()
            self.set_status("")
        self._update_state()
        return True

    def _close_many(self, views: list):
        for v in list(views):
            if not self.close_view(v):
                break

    def close_others(self, keep: Optional[DocView]):
        if keep is None:
            return
        self._close_many([v for v in self.views if v is not keep])
        if keep in self.views:
            self.tabs.select(keep)

    def close_right(self, view: DocView):
        self._close_many(self.views[self.views.index(view) + 1:])

    def close_all(self):
        self._close_many(list(self.views))

    def quit(self):
        if self.worker.busy and not messagebox.askyesno(
                core.APP_NAME, "Masih ada proses berjalan. Tetap tutup aplikasi?", parent=self.root):
            return
        for v in list(self.views):
            if not self._ask_unsaved(v):
                return
        self.root.destroy()

    def save(self) -> bool:
        v = self.view
        if v is None or self.worker.busy:
            return False
        self.commit_edits()
        if v.signed:
            if not v.document.dirty:
                self.set_status("Tidak ada perubahan. Berkas bertanda tangan dibiarkan utuh.")
                return True
            if messagebox.askokcancel(core.APP_NAME, "Dokumen ini ditandatangani secara digital. Menyimpan perubahan "
                                                     "membuat tanda tangannya tidak sah lagi. Simpan ke berkas baru "
                                                     "agar berkas bertanda tangan tetap utuh?", parent=self.root):
                self.save_as()
            return False
        try:
            v.document.save()
            v.after_save()
        except Exception as ex:  # noqa: BLE001
            self.report_error("Gagal menyimpan. Coba \"Simpan sebagai\" ke lokasi lain.", ex)
            return False
        self.set_status(f"Tersimpan: {v.document.path}")
        self.on_view_changed(v)
        return True

    def _ask_save_path(self, v: DocView, suffix: str, title: str) -> Optional[str]:
        base = os.path.splitext(v.document.title)[0]
        return filedialog.asksaveasfilename(
            parent=self.root, title=title, defaultextension=".pdf", filetypes=PDF_TYPES,
            initialdir=os.path.dirname(v.document.path) if v.document.path else None,
            initialfile=f"{base}{suffix}.pdf") or None

    def save_as(self):
        v = self.view
        if v is None or self.worker.busy:
            return
        self.commit_edits()
        path = self._ask_save_path(v, "", "Simpan sebagai")
        if not path:
            return
        if v.signed and v.document.path and same_file(v.document.path, path):
            messagebox.showwarning(core.APP_NAME, "Menimpa berkas bertanda tangan membuat tanda tangannya tidak sah. "
                                                  "Pilih nama lain.", parent=self.root)
            return
        if any(o is not v and o.document.path and same_file(o.document.path, path) for o in self.views):
            messagebox.showwarning(core.APP_NAME, "Berkas itu sedang terbuka di tab lain. Pilih nama lain.",
                                   parent=self.root)
            return
        try:
            v.document.save(path)
            v.after_save()
        except Exception as ex:  # noqa: BLE001
            self.report_error("Gagal menyimpan.", ex)
            return
        self.recent = [v.document.path] + [p for p in self.recent if not same_file(p, v.document.path)]
        save_recent(self.recent)
        self.set_status(f"Tersimpan sebagai {v.document.path}")
        self.on_view_changed(v)

    def undo(self):
        v = self.view
        if v is None or self.worker.busy:
            return
        if v.content.editor:
            v.content.cancel()
            return
        name = v.document.undo_name()
        if v.document.undo():
            v.clear_selection(redraw=False)
            v.refresh(relayout=True)
            self.set_status(f"Diurungkan: {name}.")

    def redo(self):
        v = self.view
        if v is None or self.worker.busy:
            return
        self.commit_edits()
        name = v.document.redo_name()
        if v.document.redo():
            v.clear_selection(redraw=False)
            v.refresh(relayout=True)
            self.set_status(f"Diulangi: {name}.")

    def page_op(self, kind: str, arg=None):
        v = self.view
        if v is None or self.worker.busy:
            return
        self.commit_edits()
        doc = v.doc
        cur = v.current_page
        try:
            if kind == "rot":
                with v.document.op("Putar halaman", need=pymupdf.PDF_PERM_ASSEMBLE):
                    E.rotate_pages(doc, [cur], arg)
                v.refresh(relayout=True, keep_page=cur)
            elif kind == "del":
                with v.document.op("Hapus halaman", need=pymupdf.PDF_PERM_ASSEMBLE):
                    E.delete_pages(doc, [cur])
                v.refresh(relayout=True, keep_page=min(cur, v.doc.page_count - 1))
                self.set_status(f"Halaman {cur + 1} dihapus. Ctrl+Z untuk mengurungkan.")
            elif kind == "move":
                to = cur + arg
                if 0 <= to < doc.page_count:
                    with v.document.op("Pindah halaman", need=pymupdf.PDF_PERM_ASSEMBLE):
                        E.move_page(doc, cur, to)
                    v.refresh(relayout=True, keep_page=to)
                    self.set_status(f"Halaman {cur + 1} dipindah ke posisi {to + 1}.")
                else:
                    self.set_status("Halaman ini sudah di posisi pertama." if to < 0 else
                                    "Halaman ini sudah di posisi terakhir.")
            elif kind == "blank":
                with v.document.op("Halaman kosong", need=pymupdf.PDF_PERM_ASSEMBLE):
                    E.insert_blank(doc, cur + 1, like=cur)
                v.refresh(relayout=True, keep_page=cur + 1)
            elif kind == "insert_pdf":
                path = filedialog.askopenfilename(parent=self.root, title="Pilih PDF yang disisipkan",
                                                  filetypes=PDF_TYPES)
                if not path:
                    return
                pw = None
                try:
                    core.open_pdf(path).close()
                except core.PasswordDiperlukan:
                    pw = ask_password(self.root, path)
                    if pw is None:
                        return
                with v.document.op("Sisipkan halaman", need=pymupdf.PDF_PERM_ASSEMBLE):
                    n = E.insert_pdf(v.doc, path, cur + 1, pw)
                v.refresh(relayout=True, keep_page=cur + 1)
                self.set_status(f"{n} halaman disisipkan setelah halaman {cur + 1}.")
        except ValueError as ex:
            messagebox.showinfo(core.APP_NAME, str(ex), parent=self.root)
        except Exception as ex:  # noqa: BLE001
            self.report_error("Operasi halaman gagal.", ex)

    def _permit(self, v, perm: int) -> bool:
        if v.document.allowed(perm):
            return True
        label = dict(E.PERMISSIONS).get(perm, "tindakan ini")
        messagebox.showinfo(core.APP_NAME, f"Pembuat dokumen tidak mengizinkan {label}. Bila Anda memegang "
                                           "password pemiliknya, pilih Buka izin di tab Lindungi.", parent=self.root)
        return False

    def extract_pages(self):
        v = self.view
        if v is None or not self._permit(v, pymupdf.PDF_PERM_ASSEMBLE):
            return
        cur = v.current_page + 1
        dlg = RangeDialog(self.root, "Ekstrak halaman", v.doc.page_count, str(cur), split=False)
        if not dlg.result:
            return
        out = self._ask_save_path(v, "_ekstrak", "Simpan halaman yang diekstrak")
        if not out:
            return
        try:
            n = E.extract_pages(v.doc, dlg.result[0], out)
        except Exception as ex:  # noqa: BLE001
            self.report_error("Ekstrak halaman gagal.", ex)
            return
        if messagebox.askyesno(core.APP_NAME, f"{n} halaman tersimpan di:\n{out}\n\nBuka berkas itu?",
                               parent=self.root):
            self.open_path(out)

    def split_document(self):
        v = self.view
        if v is None or not self._permit(v, pymupdf.PDF_PERM_ASSEMBLE):
            return
        n = v.doc.page_count
        half = max(1, n // 2)
        dlg = RangeDialog(self.root, "Pisahkan dokumen", n, f"1-{half}, {min(n, half + 1)}-" if n > 1 else "1",
                          split=True)
        if not dlg.result:
            return
        folder = filedialog.askdirectory(parent=self.root, title="Pilih folder untuk berkas hasil pisah",
                                         initialdir=os.path.dirname(v.document.path) if v.document.path else None)
        if not folder:
            return
        base = os.path.splitext(v.document.title)[0]
        width = max(2, len(str(len(dlg.result))))
        try:
            for gi, group in enumerate(dlg.result, start=1):
                first, last = group[0] + 1, group[-1] + 1
                label = f"hal {first}" if first == last else f"hal {first}-{last}"
                E.extract_pages(v.doc, group, os.path.join(folder, f"{base}_{str(gi).zfill(width)} ({label}).pdf"))
        except Exception as ex:  # noqa: BLE001
            self.report_error("Pemisahan gagal.", ex)
            return
        if messagebox.askyesno(core.APP_NAME, f"{len(dlg.result)} berkas dibuat di:\n{folder}\n\nBuka foldernya?",
                               parent=self.root):
            open_in_explorer(folder)

    def _require_saved(self, v: DocView, purpose: str) -> bool:
        if v.document.dirty or not v.document.path:
            if not messagebox.askyesno(core.APP_NAME, f"Dokumen perlu disimpan dulu sebelum {purpose}. Simpan sekarang?",
                                       parent=self.root):
                return False
            return self.save()
        return True

    def open_redaction(self):
        v = self.view
        if v is None or not self._require_saved(v, "diredaksi"):
            return
        win = self.open_tool("redaksi")
        win.panel.load(v.document.path, v.document.password)

    def clean_metadata(self):
        v = self.view
        if v is None:
            return
        with v.document.op("Bersihkan metadata"):
            E.clean_metadata(v.doc)
        self.on_view_changed(v)
        self.set_status("Metadata (penulis, judul, aplikasi pembuat) dihapus. Simpan untuk menerapkannya.")

    def protect_dialog(self):
        v = self.view
        if v is None:
            return
        if v.document.denied():
            messagebox.showinfo(core.APP_NAME, "Dokumen ini sudah dibatasi pembuatnya. Pilih Buka izin dan masukkan "
                                               "password pemilik sebelum mengganti password atau izinnya.",
                                parent=self.root)
            return
        self.commit_edits()
        opt = ProtectDialog(self.root).result
        if not opt:
            return
        out = self._ask_save_path(v, "_terkunci", "Simpan salinan terkunci")
        if not out:
            return
        try:
            v.document.save(out, user_pw=opt["user_pw"], owner_pw=opt["owner_pw"], permissions=opt["permissions"])
            v.after_save()
        except Exception as ex:  # noqa: BLE001
            self.report_error("Gagal menyimpan salinan terkunci.", ex)
            return
        parts = ["password pembuka" if opt["user_pw"] else "", "batasan izin" if opt["owner_pw"] else ""]
        self.set_status(f"Salinan dengan {' dan '.join(p for p in parts if p)} (AES-256) tersimpan: {out}")

    def unlock_permissions(self):
        v = self.view
        if v is None or not v.document.denied():
            return
        pw = simpledialog.askstring(core.APP_NAME, "Password pemilik dokumen:", show="*", parent=self.root)
        if not pw:
            return
        if v.document.unlock(pw):
            self.set_status("Semua izin terbuka untuk sesi ini. Batasan tetap tersimpan di berkas saat disimpan.")
            self._update_state()
        else:
            messagebox.showerror(core.APP_NAME, "Password pemilik salah.", parent=self.root)

    def save_without_password(self):
        v = self.view
        if v is None:
            return
        if v.document.denied():
            messagebox.showinfo(core.APP_NAME, "Pembuat dokumen membatasi izinnya. Pilih Buka izin dan masukkan "
                                               "password pemilik sebelum menyimpan salinan tanpa kunci.",
                                parent=self.root)
            return
        out = self._ask_save_path(v, "_tanpa_password", "Simpan salinan tanpa password")
        if not out:
            return
        try:
            v.document.save(out, remove_password=True)
            v.after_save()
        except Exception as ex:  # noqa: BLE001
            self.report_error("Gagal menyimpan.", ex)
            return
        self.set_status(f"Salinan tanpa password tersimpan: {out}")

    def _busy(self, on: bool, text: str = ""):
        if on:
            # Dialog yang baru ditutup masih menyimpan variabel Tk dalam siklus referensi. Bersihkan di
            # thread utama sekarang, sebab bila terkumpul di thread latar, Tk bisa membuat aplikasi tertutup.
            gc.collect()
            self.progress.pack(side="left", padx=10)
            self.progress.configure(value=0)
            self.set_status(text)
            for b in (self.q_save, self.q_undo, self.q_redo):
                b.state(["disabled"])
        else:
            self.progress.pack_forget()
            self._update_state()

    def _on_progress(self, info):
        done, total, msg = info
        self.progress.configure(maximum=max(total, 1), value=done)
        self.set_status(msg)

    def convert_current(self, kind: str):
        v = self.view
        if v is None or self.worker.busy or not self._permit(v, pymupdf.PDF_PERM_COPY):
            return
        self.commit_edits()
        doc = v.doc
        scans = sum(1 for p in doc if not p.get_text("text").strip())
        dlg = ConvertDialog(self.root, kind, doc.page_count, v.current_page, scans)
        opt = dlg.result
        if not opt:
            return
        kind = opt["kind"]
        stem = os.path.splitext(v.document.title)[0]
        start = os.path.dirname(v.document.path) if v.document.path else None
        if kind == "image":
            target = filedialog.askdirectory(parent=self.root, title="Pilih folder untuk menyimpan gambar",
                                             initialdir=start, mustexist=True)
        else:
            ext, label = (".docx", "Dokumen Word") if kind == "word" else (".xlsx", "Buku kerja Excel")
            target = filedialog.asksaveasfilename(parent=self.root, title=f"Simpan sebagai {label}",
                                                  defaultextension=ext, filetypes=[(label, f"*{ext}")],
                                                  initialdir=start, initialfile=stem + ext)
        if not target:
            return
        # Salinan isi dokumen diambil di sini, supaya proses latar tidak menyentuh dokumen yang sedang tampil.
        data = doc.tobytes(garbage=0, encryption=pymupdf.PDF_ENCRYPT_NONE)
        pages = opt["pages"]
        label = {"word": "Word", "excel": "Excel", "image": "gambar"}[kind]
        self._busy(True, f"Mengonversi ke {label}…")

        def job(progress, cancel):
            import convert
            src = pymupdf.open("pdf", data)
            try:
                if kind == "image":
                    return convert.to_images(src, pages, target, stem, opt["fmt"], opt["dpi"], progress, cancel)
                if kind == "word":
                    return convert.to_word(src, pages, target, progress)
                return convert.to_excel(src, pages, target, opt["combine"], progress, cancel)
            finally:
                src.close()

        def done(r):
            self._busy(False)
            notes = []
            if kind == "excel":
                notes.append(f"{r.tables} tabel ditemukan." if r.tables else "Tidak ada tabel bergaris yang ditemukan.")
                if r.text_pages:
                    notes.append(f"{len(r.text_pages)} halaman tanpa tabel diambil per baris teks.")
            if r.scan_pages and kind != "image":
                notes.append(f"{len(r.scan_pages)} halaman hasil scan tidak berisi teks; jalankan OCR dulu.")
            where = (f"{len(r.files)} gambar disimpan di {target}" if kind == "image"
                     else f"Tersimpan: {os.path.basename(target)}")
            self.set_status(f"Konversi ke {label} selesai. {where}")
            if messagebox.askyesno(core.APP_NAME, "\n".join([f"Konversi ke {label} selesai.", where, *notes, "",
                                                             "Buka hasilnya sekarang?"]), parent=self.root):
                try:
                    open_external(target)
                except OSError as ex:
                    show_error(self.root, "Hasil konversi tidak bisa dibuka.", ex)

        def err(e):
            self._busy(False)
            self.set_status("Konversi gagal.")
            show_error(self.root, f"Konversi ke {label} gagal.", e)

        def cancelled(_):
            self._busy(False)
            self.set_status("Konversi dibatalkan.")

        self.worker.run(job, done, err, self._on_progress, cancelled)

    # Cetak

    def print_current(self):
        v = self.view
        if v is None or self.worker.busy or not self._permit(v, pymupdf.PDF_PERM_PRINT):
            return
        self.commit_edits()
        data = v.doc.tobytes(garbage=0, encryption=pymupdf.PDF_ENCRYPT_NONE)
        title = v.document.title
        if not printing.available():
            messagebox.showinfo(core.APP_NAME, "Cetak langsung hanya tersedia di Windows.", parent=self.root)
            return
        try:
            choice = printing.choose_printer(int(self.root.wm_frame(), 16), v.doc.page_count, v.current_page)
        except Exception as ex:  # noqa: BLE001
            self._print_fallback(data, title, ex)
            return
        if not choice:
            return
        pages = choice["pages"]
        self._busy(True, "Mengirim ke printer…")

        def job(progress, cancel):
            return printing.print_pages(data, choice["hdc"], pages, title, progress, cancel)

        def done(n):
            self._busy(False)
            self.set_status(f"{n} halaman dikirim ke printer.")

        def err(e):
            self._busy(False)
            self._print_fallback(data, title, e[0] if isinstance(e, tuple) else e)

        def cancelled(_):
            self._busy(False)
            self.set_status("Pencetakan dibatalkan.")

        self.worker.run(job, done, err, self._on_progress, cancelled)

    def _print_fallback(self, data: bytes, title: str, ex):
        log_error(f"Cetak gagal: {ex!r}")
        if messagebox.askyesno(core.APP_NAME, f"Cetak langsung gagal: {ex}\n\nBuka salinan dokumen ini di Microsoft "
                               "Edge untuk dicetak dari sana?", parent=self.root):
            try:
                printing.open_in_edge(data, title)
            except Exception as ex2:  # noqa: BLE001
                show_error(self.root, "Microsoft Edge tidak bisa dibuka.", ex2)

    # Buat PDF

    def create_pdf(self, initial: Optional[list] = None):
        if self.worker.busy:
            return
        opt = CreatePdfDialog(self.root, initial).result
        if not opt:
            return
        first = opt["paths"][0]
        temps = opt["temps"]

        def cleanup():
            for p in temps:
                try:
                    os.remove(p)
                except OSError:
                    pass

        stem = os.path.splitext(os.path.basename(first))[0] if len(opt["paths"]) == 1 and not temps else "PDF baru"
        start = None if first in temps else os.path.dirname(first)
        target = filedialog.asksaveasfilename(parent=self.root, title="Simpan PDF baru", defaultextension=".pdf",
                                              filetypes=PDF_TYPES, initialdir=start, initialfile=stem + ".pdf")
        if not target:
            cleanup()
            return
        self._busy(True, "Membuat PDF…")

        def job(progress, cancel):
            import create
            doc = create.build(opt["paths"], opt["size"], opt["margin"], opt["shrink"], progress, cancel)
            try:
                core.save_pdf(doc, target)
                return doc.page_count
            finally:
                doc.close()

        def done(n):
            self._busy(False)
            cleanup()
            self.open_path(target)
            self.set_status(f"PDF baru dibuat: {os.path.basename(target)}, {n} halaman.")

        def err(e):
            self._busy(False)
            cleanup()
            show_error(self.root, "PDF tidak bisa dibuat.", e)

        def cancelled(_):
            self._busy(False)
            cleanup()
            self.set_status("Pembuatan PDF dibatalkan.")

        self.worker.run(job, done, err, self._on_progress, cancelled)

    # Header, footer, watermark, stempel

    # Tanda tangan digital dan perbandingan

    def manage_ids(self):
        IdManager(self.root)

    def _original_bytes(self, v) -> Optional[bytes]:
        """Isi berkas di disk. Tanda tangan hanya bisa diperiksa dan ditambah pada byte aslinya."""
        if not v.document.path or not os.path.exists(v.document.path):
            return None
        with open(v.document.path, "rb") as f:
            return f.read()

    def verify_signatures(self, v, focus: Optional[str] = None):
        if v is None:
            return
        data = self._original_bytes(v)
        if data is None or not v.signed:
            self.set_status("Dokumen ini tidak berisi tanda tangan digital.")
            return
        self.set_status("Memeriksa tanda tangan…")
        self.root.update_idletasks()
        try:
            statuses = signing.verify(data)
        except Exception as ex:  # noqa: BLE001
            self.report_error("Tanda tangan tidak bisa diperiksa.", ex)
            return
        if not statuses:
            self.set_status("Kolom tanda tangan di dokumen ini belum ditandatangani.")
            return
        good = sum(1 for st in statuses if st.level == "sah")
        self.set_status(f"{good} dari {len(statuses)} tanda tangan sah.")
        note = ("Yang diperiksa adalah berkas yang tersimpan; perubahan yang belum disimpan tidak ikut diperiksa."
                if v.document.dirty else "")
        VerifyDialog(self.root, statuses, note, v.go_to, focus)

    def sign_here(self, v, pno: int, rect, field: Optional[str] = None):
        if v is None or self.worker.busy:
            return
        self.commit_edits()
        if v.document.encrypted:
            messagebox.showinfo(core.APP_NAME, "Dokumen berpassword belum bisa ditandatangani. Simpan salinan tanpa "
                                               "password dulu (tab Lindungi, Buka kunci), lalu tandatangani salinan "
                                               "itu.", parent=self.root)
            return
        if v.signed and v.document.dirty:
            messagebox.showinfo(core.APP_NAME, "Dokumen ini sudah ditandatangani dan punya perubahan yang belum "
                                               "disimpan. Urungkan perubahan itu dulu agar tanda tangan yang ada tetap "
                                               "sah, lalu tandatangani lagi.", parent=self.root)
            return
        opt = SignDialog(self.root, has_box=True).result
        if not opt:
            return
        base = os.path.splitext(v.document.title)[0]
        target = filedialog.asksaveasfilename(
            parent=self.root, title="Simpan dokumen bertanda tangan", defaultextension=".pdf", filetypes=PDF_TYPES,
            initialdir=os.path.dirname(v.document.path) if v.document.path else None,
            initialfile=f"{base}_ditandatangani.pdf")
        if not target:
            return
        if v.document.path and same_file(v.document.path, target):
            messagebox.showwarning(core.APP_NAME, "Simpan ke berkas baru agar dokumen aslinya tetap ada.",
                                   parent=self.root)
            return
        original = self._original_bytes(v) if not v.document.dirty else None
        data = original or v.doc.tobytes(garbage=3, deflate=True)
        name = field or signing.next_field_name(v.doc)
        spec = signing.SignSpec(pno=pno, rect=rect if opt["visible"] or field else None, reason=opt["reason"],
                                location=opt["location"], image_path=opt["image"], existing=bool(field))
        self._busy(True, "Menandatangani…")

        def job(progress, cancel):
            signed = signing.sign(data, opt["id"], opt["signer"], spec, name)
            with open(target, "wb") as f:
                f.write(signed)
            return target

        def done(path):
            self._busy(False)
            self.open_path(path)
            self.set_status(f"Ditandatangani sebagai {opt['id'].name}: {os.path.basename(path)}. "
                            "Berkas asli tidak berubah.")

        def err(e):
            self._busy(False)
            show_error(self.root, "Dokumen tidak bisa ditandatangani.", e)

        self.worker.run(job, done, err, self._on_progress, lambda _: self._busy(False))

    def compare_current(self):
        v = self.view
        if v is None or self.worker.busy or not self._permit(v, pymupdf.PDF_PERM_COPY):
            return
        self.commit_edits()
        opt = CompareDialog(self.root, v.document.title).result
        if not opt:
            return
        pw = None
        try:
            core.open_pdf(opt["path"]).close()
        except core.PasswordDiperlukan:
            pw = ask_password(self.root, opt["path"])
            if pw is None:
                return
        except Exception as ex:  # noqa: BLE001
            self.report_error("Berkas pembanding tidak bisa dibuka.", ex)
            return
        mine = v.doc.tobytes(garbage=0, encryption=pymupdf.PDF_ENCRYPT_NONE)
        this_name, other_name = v.document.title, os.path.basename(opt["path"])
        old_is_this = opt["role"] == "lama"
        stem = lambda n: os.path.splitext(n)[0]  # noqa: E731
        a, b = (this_name, other_name) if old_is_this else (other_name, this_name)
        target = filedialog.asksaveasfilename(
            parent=self.root, title="Simpan hasil perbandingan", defaultextension=".pdf", filetypes=PDF_TYPES,
            initialdir=os.path.dirname(v.document.path) if v.document.path else None,
            initialfile=f"Perbandingan {stem(a)} dan {stem(b)}.pdf")
        if not target:
            return
        self._busy(True, "Membandingkan…")

        def job(progress, cancel):
            import compare
            this = pymupdf.open("pdf", mine)
            other = core.open_pdf(opt["path"], pw)
            old, new = (this, other) if old_is_this else (other, this)
            try:
                report, summary = compare.build_report(old, new, a, b, opt["ignore_case"], progress, cancel)
                core.save_pdf(report, target)
                report.close()
                return summary
            finally:
                this.close()
                other.close()

        def done(summary):
            self._busy(False)
            self.open_path(target)
            if summary["changes"]:
                self.set_status(f"{summary['changes']} perubahan: {summary['removed']} kata dihapus, "
                                f"{summary['added']} kata ditambahkan.")
            else:
                self.set_status("Tidak ada perbedaan teks antara kedua dokumen.")

        def err(e):
            self._busy(False)
            show_error(self.root, "Dokumen tidak bisa dibandingkan.", e)

        def cancelled(_):
            self._busy(False)
            self.set_status("Perbandingan dibatalkan.")

        self.worker.run(job, done, err, self._on_progress, cancelled)

    def reset_form(self):
        v = self.view
        if v is None or not F.count_fields(v.doc):
            self.set_status("Dokumen ini tidak punya kolom formulir.")
            return
        self.commit_edits()
        if not messagebox.askyesno(core.APP_NAME, "Kosongkan semua isian formulir di dokumen ini?",
                                   parent=self.root):
            return
        with v.document.op("Kosongkan formulir", need=pymupdf.PDF_PERM_FORM):
            n = F.reset(v.doc)
        v.changed()
        self.set_status(f"{n} kolom dikosongkan. Ctrl+Z untuk mengurungkan.")

    def flatten_form(self):
        v = self.view
        if v is None or not F.count_fields(v.doc):
            self.set_status("Dokumen ini tidak punya kolom formulir.")
            return
        self.commit_edits()
        if not messagebox.askyesno(core.APP_NAME, "Ratakan formulir? Isian menjadi bagian halaman dan kolomnya "
                                                  "hilang, sehingga tidak bisa diisi atau diubah lagi setelah "
                                                  "disimpan.", parent=self.root):
            return
        with v.document.op("Ratakan formulir"):
            F.flatten(v.doc)
        v.changed()
        self.set_status("Formulir diratakan. Ctrl+Z untuk mengurungkan sebelum menyimpan.")

    def auto_links(self):
        v = self.view
        if v is None:
            return
        self.commit_edits()
        with v.document.op("Tautan otomatis", need=pymupdf.PDF_PERM_ANNOTATE):
            n = F.auto_links(v.doc)
        v.changed()
        self.set_status(f"{n} alamat web dan surel dijadikan tautan." if n else
                        "Tidak ada alamat web atau surel baru yang bisa dijadikan tautan.")

    def uncrop(self):
        v = self.view
        if v is None:
            return
        cropped = [i for i, p in enumerate(v.doc) if E.is_cropped(p)]
        if not cropped:
            self.set_status("Tidak ada halaman yang dipotong.")
            return
        cur = v.current_page
        pages = cropped
        if len(cropped) > 1 and cur in cropped:
            ans = messagebox.askyesnocancel(core.APP_NAME, f"{len(cropped)} halaman sedang dipotong. Kembalikan "
                                                           "semuanya?\n\nYa: semua halaman. Tidak: halaman ini saja.",
                                            parent=self.root)
            if ans is None:
                return
            pages = cropped if ans else [cur]
        with v.document.op("Batalkan potongan"):
            n = E.uncrop_pages(v.doc, pages)
        v.refresh(relayout=True, keep_page=cur)
        self.set_status(f"{n} halaman kembali ke ukuran asli.")

    def open_marks(self, mode: str):
        v = self.view
        if v is None or self.worker.busy:
            return
        self.commit_edits()
        PageMarksDialog(self, v, mode)

    def _fill_stamp_menu(self):
        m = self.stamp_menu
        m.delete(0, "end")
        for item in stamps.visible_presets():
            m.add_command(label=stamps.label_of(item), command=lambda i=item: self.choose_stamp(i))
        own = stamps.load_library()
        if own:
            m.add_separator()
            for item in own:
                m.add_command(label=stamps.label_of(item), command=lambda i=item: self.choose_stamp(i))
        m.add_separator()
        m.add_command(label="Buat stempel teks…", command=self.new_text_stamp)
        m.add_command(label="Tambah stempel dari gambar…", command=self.new_image_stamp)
        m.add_command(label="Kelola stempel…", command=self.manage_stamps)

    def manage_stamps(self):
        item = stamps.StampManager(self.root).result
        if item:
            self.choose_stamp(item)

    def choose_stamp(self, item: dict):
        self.stamp_item = item
        self.tool.set("stempel")
        self.set_status(f"Stempel {stamps.name_of(item)}: klik atau tarik kotak di halaman. Geser dengan alat Pilih.")

    def new_text_stamp(self):
        item = stamps.TextStampDialog(self.root).result
        if item:
            stamps.save_library(stamps.load_library() + [item])
            self.choose_stamp(item)

    def new_image_stamp(self):
        try:
            item = stamps.ask_image_stamp(self.root)
        except Exception as ex:  # noqa: BLE001
            show_error(self.root, "Gambar stempel tidak bisa dipakai.", ex)
            return
        if item:
            stamps.save_library(stamps.load_library() + [item])
            self.choose_stamp(item)

    def compress_current(self):
        v = self.view
        if v is None or self.worker.busy or not self._require_saved(v, "dikompres"):
            return
        dlg = ChoiceDialog(self.root)
        if not dlg.result:
            return
        out = self._ask_save_path(v, "_kompres", "Simpan hasil kompres")
        if not out:
            return
        if same_file(out, v.document.path):
            messagebox.showwarning(core.APP_NAME, "Simpan hasil kompres dengan nama lain.", parent=self.root)
            return
        preset, gray = dlg.result
        src, pw = v.document.path, v.document.password
        self._busy(True, "Mengompres…")

        def job(progress, cancel):
            return core.compress_pdf(src, out, preset, gray, pw)

        def done(r):
            self._busy(False)
            if r.out is None:
                self.set_status(f"Dokumen sudah optimal ({core.human_size(r.before)}); berkas baru tidak dibuat.")
                return
            note = " Hasilnya tidak berpassword." if pw else ""
            self.set_status(f"Kompres selesai: {core.human_size(r.before)} → {core.human_size(r.after)}.{note}")
            if messagebox.askyesno(core.APP_NAME, f"Ukuran {core.human_size(r.before)} menjadi "
                                   f"{core.human_size(r.after)}.{note}\n\nBuka hasilnya?", parent=self.root):
                self.open_path(out)

        def err(e):
            self._busy(False)
            show_error(self.root, "Kompres gagal.", e)

        self.worker.run(job, done, err, self._on_progress, lambda _: self._busy(False))

    def ocr_current(self):
        v = self.view
        if v is None or self.worker.busy:
            return
        have = core.available_ocr_languages()
        lang = "+".join(l for l in ("ind", "eng") if l in have)
        if not lang:
            messagebox.showerror(core.APP_NAME, "Data bahasa OCR tidak ditemukan di folder tessdata.", parent=self.root)
            return
        data = v.doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_KEEP)
        pw = v.document.password
        self._busy(True, "Membaca halaman hasil scan…")

        def job(progress, cancel):
            d = pymupdf.open("pdf", data)
            if d.needs_pass and pw:
                d.authenticate(pw)
            try:
                pages, skipped, words = core.ocr_document(d, lang, 300, progress, cancel)
                return (d.tobytes(encryption=pymupdf.PDF_ENCRYPT_KEEP) if pages else None), pages, words
            finally:
                d.close()

        def done(res):
            self._busy(False)
            new, pages, words = res
            if v not in self.views:
                return
            if not new:
                self.set_status("Semua halaman sudah berisi teks; OCR tidak diperlukan.")
                return
            v.document.replace_document(new, "OCR")
            v.refresh(relayout=True)
            self.set_status(f"OCR selesai: {pages} halaman dibaca ({words} kata). Simpan untuk menerapkannya.")

        def err(e):
            self._busy(False)
            show_error(self.root, "OCR gagal.", e)

        self.worker.run(job, done, err, self._on_progress, lambda _: self._busy(False))

    def open_tool(self, key: str) -> ToolWindow:
        win = self.tool_windows.get(key)
        if win is not None and win.winfo_exists():
            win.deiconify()
            win.lift()
            win.focus_set()
            return win
        spec = {
            "gabung": ("Gabungkan dan susun berkas", PagesTab, 1100, 720),
            "kompres": ("Kompres banyak berkas", CompressTab, 1000, 640),
            "ocr": ("OCR banyak berkas", OcrTab, 1000, 640),
            "redaksi": ("Redaksi permanen", RedactTab, 1100, 720),
            "tentang": ("Tentang", AboutTab, 820, 520),
        }[key]
        win = ToolWindow(self, spec[0], spec[1], spec[2], spec[3])
        self.tool_windows[key] = win
        return win

    def run(self):
        self.root.mainloop()


def main():
    try:
        App([a for a in sys.argv[1:] if a.lower().endswith(".pdf")]).run()
    except Exception:  # noqa: BLE001
        tb = traceback.format_exc()
        log_error(tb)
        try:
            messagebox.showerror(core.APP_NAME, f"Terjadi galat tak terduga:\n\n{tb[-1500:]}")
        except Exception:  # noqa: BLE001
            print(tb, file=sys.stderr)


if __name__ == "__main__":
    main()
