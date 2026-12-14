"""
Penampil dan editor satu dokumen PDF: gulir halaman bersambung, zoom, panel
gambar mini, pencarian, seleksi teks, serta alat edit dan anotasi.
"""

from __future__ import annotations

from typing import Optional

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import filedialog, ttk

import pymupdf
from PIL import Image, ImageTk

import editing as E
import forms as F
import shapes as SH
import signing
import stamps
from bookmarks import BookmarkPanel
from editmode import ContentEditor
from shapeui import SHAPE_TOOLS
from formui import CropDialog, FieldEditor, HotSpots, LinkDialog, draw_hotspots, follow_link
from panels import BRAND, BRAND_DEEP, DANGER, EDGE, INK, PAPER, SUNKEN, SURFACE, UI_FONT, place_dialog, tab_moves_focus

VIEW_BG = "#D7DED1"     # latar di sekitar halaman; halaman putih tetap jelas (garis tepi 3,1:1)
SELECT_FILL = "#3F7A22"
SELECT_RGBA = (63, 122, 34, 72)  # hijau tua tembus pandang; teks di bawahnya tetap terbaca
HIT_COLOR = "#B35C00"

IMAGE_TYPES = [("Gambar", "*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff"), ("Semua berkas", "*.*")]

TOOL_HINTS = {
    "tangan": "Tarik halaman untuk menggeser tampilan. Klik kolom formulir untuk mengisinya, klik tautan untuk membukanya.",
    "teks": "Tarik di atas teks untuk memilihnya. Ctrl+C menyalin; klik kanan untuk stabilo atau coret.",
    "objek": "Klik stabilo, catatan, bentuk, stempel, atau tutup putih untuk memilihnya. Tarik untuk memindah, "
             "Delete untuk menghapus. Teks dan gambar asli halaman disunting lewat Edit.",
    "edit": "Klik teks untuk mengetik, seret untuk memilih teks, seret pegangan di kiri atas blok untuk memindahnya. "
            "Klik gambar untuk memilih; Delete menghapus.",
    "tambah_teks": "Klik di halaman lalu langsung ketik. Format huruf ada di tab Format teks yang muncul.",
    "awan": "Tarik untuk menggambar kotak bertepi awan.",
    "panah_dua": "Tarik untuk menggambar panah dua arah.",
    "poligon": "Klik titik-titik sudutnya, lalu klik ganda atau tekan Enter untuk selesai. Esc membatalkan.",
    "garis_berantai": "Klik titik-titik garisnya, lalu klik ganda atau tekan Enter untuk selesai. Esc membatalkan.",
    "gambar": "Klik atau tarik kotak di halaman, lalu pilih berkas gambar (misalnya tanda tangan).",
    "tutup_putih": "Tarik kotak untuk menutup tampilan area dengan warna putih. Tutupan bisa dipilih lagi untuk "
                   "dipindah atau dihapus. Ini bukan redaksi: isinya tetap ada di berkas.",
    "hapus_area": "Tarik kotak untuk menghapus isi area itu: teks, bagian gambar, dan garis di dalamnya.",
    "stabilo": "Tarik di atas teks untuk memberi stabilo.",
    "garis_bawah": "Tarik di atas teks untuk memberi garis bawah.",
    "coret": "Tarik di atas teks untuk mencoretnya.",
    "kotak": "Tarik untuk menggambar kotak.",
    "elips": "Tarik untuk menggambar elips.",
    "garis": "Tarik untuk menggambar garis.",
    "panah": "Tarik untuk menggambar panah.",
    "pena": "Tarik untuk menulis atau menggambar bebas.",
    "catatan": "Klik di halaman untuk menempel catatan.",
    "stempel": "Klik di halaman untuk menempel stempel, atau tarik kotak untuk mengatur ukurannya.",
    "tautan": "Tarik kotak untuk membuat tautan. Klik tautan yang ada (bergaris biru) untuk mengubah atau menghapusnya.",
    "potong": "Tarik kotak bagian halaman yang ingin dipertahankan.",
    "ttd_digital": "Tarik kotak tempat tanda tangan digital, atau klik untuk ukuran bawaan.",
}

MARKUP_TOOL = {"stabilo": "highlight", "garis_bawah": "underline", "coret": "strikeout"}
TOOL_HINTS_NAMES = {"stabilo": "Stabilo", "garis_bawah": "Garis bawah", "coret": "Coret"}
DRAG_RECT_TOOLS = {"tutup_putih", "kotak", "elips", "awan", "gambar", "hapus_area", "stempel", "tautan", "potong",
                   "ttd_digital"}
LINE_TOOLS = ("garis", "panah", "panah_dua")
POLY_TOOLS = ("poligon", "garis_berantai")
HANDLE = 4  # setengah sisi kotak pegangan, dalam piksel
if sys.platform.startswith("win"):
    RESIZE_CURSORS = {"nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw",
                      "n": "size_ns", "s": "size_ns", "w": "size_we", "e": "size_we"}
else:
    RESIZE_CURSORS = {"nw": "top_left_corner", "se": "bottom_right_corner", "ne": "top_right_corner",
                      "sw": "bottom_left_corner", "n": "sb_v_double_arrow", "s": "sb_v_double_arrow",
                      "w": "sb_h_double_arrow", "e": "sb_h_double_arrow"}
CLICK_TOOLS = ("tangan", "teks")
SELECT_TOOLS = ("objek",) + SHAPE_TOOLS + ("stempel", "tutup_putih")  # alat yang menampilkan pegangan ubah ukuran
DONE_NOTES = {"stabilo": "Stabilo ditambahkan.", "garis_bawah": "Garis bawah ditambahkan.", "coret": "Coretan ditambahkan.",
              "kotak": "Kotak ditambahkan.", "elips": "Elips ditambahkan.", "garis": "Garis ditambahkan.",
              "panah": "Panah ditambahkan.", "pena": "Coretan pena ditambahkan.", "catatan": "Catatan ditempel.",
              "stempel": "Stempel ditempel.", "gambar": "Gambar disisipkan.",
              "tutup_putih": "Area ditutup putih. Tarik pegangannya untuk mengubah ukuran, Delete untuk membukanya lagi. "
                             "Isi di bawahnya tetap ada; untuk NIK, NPWP, dan data rahasia lain pakai Redaksi permanen.",
              "awan": "Awan ditambahkan.", "panah_dua": "Panah dua arah ditambahkan."}  # alat yang mengisi formulir dan membuka tautan saat diklik
ANNOT = pymupdf.PDF_PERM_ANNOTATE


def wheel_steps(e) -> int:
    """Jumlah takik roda mouse; Windows mengirim kelipatan 120, macOS nilai kecil."""
    if abs(e.delta) >= 120:
        return int(-e.delta / 120)
    return -1 if e.delta > 0 else 1


class TextDialog(tk.Toplevel):
    """Dialog teks beberapa baris. Ctrl+Enter menyimpan, Esc membatalkan."""

    def __init__(self, parent, title: str, label: str, initial: str = "", note: str = "",
                 near: Optional[tuple] = None):
        super().__init__(parent, background=PAPER)
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result: Optional[str] = None
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=label).pack(anchor="w")
        self.text = tk.Text(frm, width=52, height=6, wrap="word", background=SURFACE, foreground=INK,
                            insertbackground=INK, relief="flat", highlightthickness=2,
                            highlightbackground=EDGE, highlightcolor=BRAND_DEEP, font=(UI_FONT, 11),
                            padx=6, pady=4)
        self.text.pack(fill="both", pady=(6, 0))
        self.text.insert("1.0", initial)
        tab_moves_focus(self.text)
        if note:
            ttk.Label(frm, text=note, style="Muted.TLabel", wraplength=460).pack(anchor="w", pady=(6, 0))
        btns = ttk.Frame(frm)
        btns.pack(fill="x", pady=(12, 0))
        ttk.Button(btns, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="Simpan (Ctrl+Enter)", style="Accent.TButton", command=self._ok).pack(side="right", padx=6)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Control-Return>", lambda e: self._ok())
        place_dialog(self, near)
        self.grab_set()
        self.text.focus_set()
        self.text.tag_add("sel", "1.0", "end-1c")
        self.wait_window()

    def _ok(self):
        self.result = self.text.get("1.0", "end-1c")
        self.destroy()


class AnnotTextEditor:
    """Mengubah isi kotak teks (anotasi FreeText) langsung di halaman, tanpa jendela terpisah."""

    def __init__(self, view):
        self.v = view
        self.widget: Optional[tk.Text] = None
        self.item = None
        self.target: Optional[tuple[int, int]] = None
        self.original = ""

    @property
    def active(self) -> bool:
        return self.widget is not None

    def open(self, pno: int, xref: int):
        v = self.v
        self.commit()
        page = v.doc[pno]
        annot = page.load_annot(xref)
        if annot is None:
            return
        text = annot.info.get("content", "") or ""
        size = E._freetext_size(annot)
        x0, y0, x1, y1 = v._to_canvas_rect(pno, annot.rect)
        del annot, page
        w = tk.Text(v.canvas, wrap="none", undo=True, background=SURFACE, foreground=INK, insertbackground=INK,
                    relief="flat", highlightthickness=2, highlightbackground=BRAND_DEEP, highlightcolor=BRAND_DEEP,
                    selectbackground=BRAND, selectforeground=INK, padx=2, pady=1,
                    font=("Helvetica", -max(9, round(size * v.zoom))))
        w.insert("1.0", text)
        w.tag_add("sel", "1.0", "end-1c")
        w.bind("<Escape>", lambda e: (self.cancel(), "break")[1])
        w.bind("<Control-Return>", lambda e: (self.commit(), "break")[1])
        w.bind("<KeyRelease>", lambda e: self._autosize())
        w.bind("<FocusOut>", lambda e: v.after(10, self._commit_if_left))
        self.widget, self.target, self.original = w, (pno, xref), text
        self.min_w = max(x1 - x0 + 8, 120)
        self.item = v.canvas.create_window(x0 - 3, y0 - 3, window=w, anchor="nw", width=self.min_w,
                                           height=max(y1 - y0 + 8, 28), tags=("editor",))
        self._autosize()
        w.focus_set()
        v.app.set_status("Mengubah kotak teks. Ctrl+Enter atau klik di luar kotak untuk menyimpan, Esc untuk batal. "
                         "Kosongkan isinya untuk menghapus kotak.")

    def _autosize(self):
        w = self.widget
        if w is None:
            return
        f = tkfont.Font(font=w.cget("font"))
        lines = w.get("1.0", "end-1c").split("\n")
        width = max(f.measure(line or " ") for line in lines) + 16
        height = len(lines) * f.metrics("linespace") + 12
        self.v.canvas.itemconfigure(self.item, width=max(self.min_w, width), height=height)

    def _commit_if_left(self):
        w = self.widget
        if w is None:
            return
        try:
            focus = w.focus_get()
        except (KeyError, tk.TclError):
            focus = None
        if focus is not w:
            self.commit()

    def _close(self) -> str:
        text = self.widget.get("1.0", "end-1c") if self.widget is not None else ""
        if self.item is not None:
            self.v.canvas.delete(self.item)
        if self.widget is not None:
            self.widget.destroy()
        self.widget = self.item = None
        return text

    def cancel(self):
        self._close()
        self.target = None
        self.v.canvas.focus_set()
        self.v.app.set_status("Perubahan kotak teks dibatalkan.")

    def commit(self):
        if self.widget is None or self.target is None:
            return
        text = self._close()
        (pno, xref), self.target = self.target, None
        v = self.v
        if text == self.original:
            v.canvas.focus_set()
            return
        try:
            with v.document.op("Ubah teks" if text.strip() else "Hapus kotak teks", need=ANNOT):
                page = v.doc[pno]
                annot = page.load_annot(xref)
                if text.strip():
                    E.edit_text_box(page, annot, text)
                else:
                    page.delete_annot(annot)
        except Exception as ex:  # noqa: BLE001
            v.app.report_error("Kotak teks tidak bisa diubah.", ex)
            return
        if not text.strip():
            v.sel_annot = None
        v.changed()
        v.canvas.focus_set()


class DocView(ttk.Frame):
    def __init__(self, master, app, document: E.Document):
        super().__init__(master)
        self.app = app
        self.document = document
        s = app.scale
        self.margin = int(18 * s)
        self.gap = int(14 * s)
        self.zoom = 1.0
        self.fit_mode: Optional[str] = "width"
        self.generation = 0
        self.sizes: list[tuple[float, float]] = []
        self.layout: list[list[float]] = []
        self.page_items: dict[int, int] = {}
        self.page_photos: dict[int, tuple] = {}
        self.words_cache: dict[tuple[int, int], list] = {}
        self.sel_pno: Optional[int] = None
        self.sel_words: list = []
        self.sel_annot: Optional[tuple[int, int]] = None
        self.find_hits: list[tuple[int, pymupdf.Rect]] = []
        self.find_index = -1
        self.drag = None
        self.temp_item = None
        self.pen_points: list = []
        self._render_job = None
        self.content = ContentEditor(self)
        self.hot = HotSpots(self)
        self.fields = FieldEditor(self)
        self.annot_editor = AnnotTextEditor(self)
        self.click = None
        self._annot_page = None
        self.signed = signing.signed_count(document.doc)
        self.poly: Optional[dict] = None
        self._build()

    @property
    def doc(self) -> pymupdf.Document:
        return self.document.doc

    def _build(self):
        s = self.app.scale
        self.findbar = ttk.Frame(self, padding=(8, 6))
        ttk.Label(self.findbar, text="Cari:").pack(side="left")
        self.find_var = tk.StringVar()
        self.find_entry = ttk.Entry(self.findbar, textvariable=self.find_var, width=34)
        self.find_entry.pack(side="left", padx=6)
        self.find_entry.bind("<Return>", lambda e: self.find_step(1))
        self.find_entry.bind("<Shift-Return>", lambda e: self.find_step(-1))
        self.find_entry.bind("<Escape>", lambda e: self.close_find())
        ttk.Button(self.findbar, text="Sebelumnya", command=lambda: self.find_step(-1)).pack(side="left")
        ttk.Button(self.findbar, text="Berikutnya", command=lambda: self.find_step(1)).pack(side="left", padx=6)
        self.find_lbl = ttk.Label(self.findbar, text="", style="Muted.TLabel")
        self.find_lbl.pack(side="left", padx=6)
        ttk.Button(self.findbar, text="Tutup pencarian", command=self.close_find).pack(side="right")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.body = body

        side = ttk.Frame(body)
        side.pack(side="left", fill="y")
        self.side_mode = tk.StringVar(value="thumbs")
        seg = ttk.Frame(side, padding=(6, 4))
        seg.pack(fill="x")
        for text, val in (("Halaman", "thumbs"), ("Bookmark", "marks")):
            ttk.Radiobutton(seg, text=text, value=val, variable=self.side_mode, style="Side.Toolbutton",
                            command=self._switch_side).pack(side="left", padx=(0, 2))
        self.thumb_w = int(110 * s)
        self.thumb_box = ttk.Frame(side)
        self.thumb_box.pack(fill="both", expand=True)
        self.thumbs = tk.Canvas(self.thumb_box, width=self.thumb_w + int(28 * s), background=SUNKEN,
                                highlightthickness=0, cursor="hand2", takefocus=0)
        tvs = ttk.Scrollbar(self.thumb_box, orient="vertical", command=self.thumbs.yview)
        self.thumbs.configure(yscrollcommand=lambda a, b: (tvs.set(a, b), self._schedule_render()))
        self.thumbs.pack(side="left", fill="y", expand=True)
        tvs.pack(side="left", fill="y")
        self.thumbs.bind("<Button-1>", self._thumb_click)
        self.thumb_items: dict[int, int] = {}
        self.thumb_photos: dict[int, tuple] = {}
        self.thumb_layout: list[tuple[float, float, float]] = []
        self.bookmarks = BookmarkPanel(side, self)

        main = ttk.Frame(body)
        main.pack(side="left", fill="both", expand=True)
        self.canvas = tk.Canvas(main, background=VIEW_BG, highlightthickness=2, highlightbackground=VIEW_BG,
                                highlightcolor=BRAND_DEEP, takefocus=1)
        vs = ttk.Scrollbar(main, orient="vertical", command=self.canvas.yview)
        hs = ttk.Scrollbar(main, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=lambda a, b: (vs.set(a, b), self._on_scroll()),
                              xscrollcommand=hs.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        main.rowconfigure(0, weight=1)
        main.columnconfigure(0, weight=1)

        c = self.canvas
        c.bind("<Configure>", self._on_configure)
        c.bind("<Button-1>", self._press)
        c.bind("<B1-Motion>", self._motion)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<Double-Button-1>", self._double)
        c.bind("<Button-3>", self._context)
        c.configure(yscrollincrement=int(20 * s), xscrollincrement=int(20 * s))
        self.thumbs.configure(yscrollincrement=int(20 * s))
        c._wheel_handler = self._wheel  # dipanggil penyalur roda mouse di jendela utama
        c.bind("<Button-4>", lambda e: self._scroll_units(-3))
        c.bind("<Button-5>", lambda e: self._scroll_units(3))
        c.bind("<Control-Button-4>", lambda e: self.zoom_by(1.15))
        c.bind("<Control-Button-5>", lambda e: self.zoom_by(1 / 1.15))
        c.bind("<Prior>", lambda e: self.step_page(-1))
        c.bind("<Next>", lambda e: self.step_page(1))
        c.bind("<Up>", lambda e: self._scroll_units(-2))
        c.bind("<Down>", lambda e: self._scroll_units(2))
        c.bind("<Left>", lambda e: self.canvas.xview_scroll(-2, "units"))
        c.bind("<Right>", lambda e: self.canvas.xview_scroll(2, "units"))
        c.bind("<Home>", lambda e: self.go_to(0))
        c.bind("<End>", lambda e: self.go_to(self.doc.page_count - 1))
        c.bind("<Delete>", self._delete_key)
        c.bind("<Control-c>", lambda e: self.copy_selection())
        c.bind("<Escape>", lambda e: self.cancel_poly() if self.poly else self.clear_selection())
        c.bind("<Return>", lambda e: self.finish_poly())
        c.bind("<Enter>", lambda e: self._update_cursor())
        c.bind("<Motion>", self._hover)
        self.refresh(relayout=True)

    def _switch_side(self):
        if self.side_mode.get() == "marks":
            self.thumb_box.pack_forget()
            self.bookmarks.pack(fill="both", expand=True)
            self.bookmarks.refresh()
        else:
            self.bookmarks.pack_forget()
            self.thumb_box.pack(fill="both", expand=True)
            self._schedule_render()

    def show_bookmarks(self):
        self.side_mode.set("marks")
        self._switch_side()

    def page_visible(self, pno: int, disp: pymupdf.Rect) -> bool:
        y, x, _w, _h = self.layout[pno]
        top, bottom = self.canvas.canvasy(0), self.canvas.canvasy(self.canvas.winfo_height())
        return top <= y + disp.y0 * self.zoom and y + disp.y1 * self.zoom <= bottom

    def _square_end(self, sx, sy, ex, ey):
        side = max(abs(ex - sx), abs(ey - sy))
        return sx + (side if ex >= sx else -side), sy + (side if ey >= sy else -side)

    def _hover(self, e):
        if self.content.active:
            self.content.on_hover(e)
            return
        tool = self.app.tool.get()
        if self.poly:
            cx, cy = self._event_xy(e)
            last = self._to_canvas_point(self.poly["pno"], self.poly["pts"][-1])
            self.canvas.delete("rubber")
            self.canvas.create_line(*last, cx, cy, fill=DANGER, width=1, dash=(4, 2), tags=("ov", "rubber"))
            return
        if tool in SELECT_TOOLS and self.sel_annot:
            cx, cy = self._event_xy(e)
            h = self._handle_at(cx, cy)
            if h:
                self.canvas.configure(cursor=RESIZE_CURSORS[h])
                return
            self._update_cursor()
        if tool not in CLICK_TOOLS + ("tautan",):
            return
        cx, cy = self._event_xy(e)
        pno = self._page_at(cx, cy)
        hot = None
        if pno is not None:
            disp = self._to_display(pno, cx, cy)
            hot = self.hot.link_at(pno, disp) if tool == "tautan" else (
                self.hot.field_at(pno, disp) or self.hot.sig_at(pno, disp) or self.hot.link_at(pno, disp))
        if hot is not None:
            self.canvas.configure(cursor="hand2")
        else:
            self._update_cursor()

    def _wheel(self, e):
        if e.state & 0x0004:
            self.zoom_by(1.15 if e.delta > 0 else 1 / 1.15)
        else:
            self._scroll_units(wheel_steps(e) * 3)
        return "break"

    def _scroll_units(self, n):
        self.canvas.yview_scroll(n, "units")

    def _update_cursor(self):
        tool = self.app.tool.get()
        cursor = {"tangan": "fleur", "teks": "xterm", "objek": "hand2", "pena": "pencil",
                  "tambah_teks": "xterm", "edit": "xterm"}.get(tool, "crosshair")
        try:
            self.canvas.configure(cursor=cursor)
        except tk.TclError:
            self.canvas.configure(cursor="crosshair")

    def refresh(self, relayout: bool = False, keep_page: Optional[int] = None):
        """Gambar ulang setelah dokumen berubah. relayout=True bila ukuran atau jumlah halaman berubah."""
        self.fields.commit()
        self.annot_editor.commit()
        self._annot_page = None  # halaman yang masih dipegang membuat PyMuPDF memakai daftar tautan lama
        self.generation += 1
        self.words_cache.clear()
        self.content.reset()
        if self.sel_annot and self.sel_annot[0] >= self.doc.page_count:
            self.sel_annot = None
        if relayout or len(self.sizes) != self.doc.page_count:
            page = self.current_page if keep_page is None else keep_page
            self.sizes = [(p.rect.width, p.rect.height) for p in self.doc]
            self._relayout()
            self._layout_thumbs()
            self.go_to(min(page, self.doc.page_count - 1), select_thumb=False)
        self._schedule_render()
        if self.side_mode.get() == "marks":
            self.bookmarks.refresh()
        self.app.on_view_changed(self)

    def _on_configure(self, _e=None):
        if self.fit_mode:
            self._apply_fit()
        else:
            self._relayout()
        self._schedule_render()

    def _apply_fit(self):
        if not self.sizes:
            return
        cw = max(self.canvas.winfo_width(), 200) - 2 * self.margin
        ch = max(self.canvas.winfo_height(), 200) - 2 * self.margin
        pw = max(w for w, _ in self.sizes)
        if self.fit_mode == "width":
            z = cw / pw
        else:
            w, h = self.sizes[self.current_page]
            z = min(cw / w, ch / h)
        self.set_zoom(z, fit=self.fit_mode)

    def _relayout(self):
        # Kotak edit teks menempel di kanvas; terapkan dulu sebelum kanvas digambar ulang.
        self.content.commit()
        self.fields.commit()
        self.annot_editor.commit()
        page = self.current_page if self.layout else 0
        offset = 0.0
        if self.layout and page < len(self.layout):
            top = self.canvas.canvasy(0)
            offset = (top - self.layout[page][0]) / max(self.layout[page][3], 1)
        c = self.canvas
        c.delete("all")
        self.page_items.clear()
        self.page_photos.clear()
        cw = max(c.winfo_width(), 200)
        y = self.margin
        maxw = 0.0
        self.layout = []
        for w, h in self.sizes:
            pw, ph = w * self.zoom, h * self.zoom
            maxw = max(maxw, pw)
            self.layout.append([y, 0.0, pw, ph])
            y += ph + self.gap
        total_w = max(cw, maxw + 2 * self.margin)
        for pno, row in enumerate(self.layout):
            row[1] = (total_w - row[2]) / 2
            x, top, pw, ph = row[1], row[0], row[2], row[3]
            c.create_rectangle(x, top, x + pw, top + ph, fill=SURFACE, outline="#7E8A7E", tags=("bg",))
        c.configure(scrollregion=(0, 0, total_w, y - self.gap + self.margin))
        if self.layout and page < len(self.layout):
            total_h = y - self.gap + self.margin
            target = self.layout[page][0] + offset * self.layout[page][3]
            c.yview_moveto(max(0.0, target / max(total_h, 1)))
            if total_w > cw:
                c.xview_moveto(max(0.0, (total_w - cw) / 2 / total_w))

    def _on_scroll(self):
        self._schedule_render()
        self.app.on_view_changed(self)

    def _schedule_render(self):
        if self._render_job is None:
            self._render_job = self.after_idle(self._render_visible)

    def _visible_pages(self) -> list[int]:
        top = self.canvas.canvasy(0)
        bottom = self.canvas.canvasy(self.canvas.winfo_height())
        return [i for i, (y, _x, _w, h) in enumerate(self.layout) if y + h >= top - 200 and y <= bottom + 200]

    def _render_visible(self):
        self._render_job = None
        if not self.layout:
            return
        visible = self._visible_pages()
        for pno in visible:
            key = (self.generation, round(self.zoom, 4))
            if self.page_photos.get(pno, (None,))[0] == key:
                continue
            y, x, _w, _h = self.layout[pno]
            pix = self.doc[pno].get_pixmap(matrix=pymupdf.Matrix(self.zoom, self.zoom), alpha=False)
            photo = tk.PhotoImage(data=pix.tobytes("ppm"))
            self.page_photos[pno] = (key, photo)
            if pno in self.page_items:
                self.canvas.itemconfigure(self.page_items[pno], image=photo)
                self.canvas.coords(self.page_items[pno], x, y)
            else:
                self.page_items[pno] = self.canvas.create_image(x, y, image=photo, anchor="nw", tags=("page",))
        for pno in list(self.page_photos):
            if pno not in visible:
                self.page_photos.pop(pno)
                item = self.page_items.pop(pno, None)
                if item:
                    self.canvas.delete(item)
        self._draw_overlays()
        self._render_thumbs()

    def _page_at(self, cx: float, cy: float, clamp: bool = False) -> Optional[int]:
        for pno, (y, x, w, h) in enumerate(self.layout):
            if y <= cy <= y + h and (clamp or x <= cx <= x + w):
                return pno
        if clamp and self.layout:
            return min(range(len(self.layout)), key=lambda i: abs(self.layout[i][0] + self.layout[i][3] / 2 - cy))
        return None

    def _to_display(self, pno: int, cx: float, cy: float) -> pymupdf.Point:
        y, x, w, h = self.layout[pno]
        dx = min(max((cx - x) / self.zoom, 0), w / self.zoom)
        dy = min(max((cy - y) / self.zoom, 0), h / self.zoom)
        return pymupdf.Point(dx, dy)

    def _to_canvas_rect(self, pno: int, page_rect) -> tuple:
        y, x, _w, _h = self.layout[pno]
        d = E.to_display_rect(self.doc[pno], page_rect)
        return (x + d.x0 * self.zoom, y + d.y0 * self.zoom, x + d.x1 * self.zoom, y + d.y1 * self.zoom)

    def _event_xy(self, e) -> tuple[float, float]:
        return self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)

    @property
    def current_page(self) -> int:
        if not self.layout:
            return 0
        mid = self.canvas.canvasy(self.canvas.winfo_height() / 2)
        for pno, (y, _x, _w, h) in enumerate(self.layout):
            if mid <= y + h + self.gap / 2:
                return pno
        return len(self.layout) - 1

    def go_to(self, pno: int, select_thumb: bool = True):
        if not self.layout:
            return
        pno = max(0, min(pno, len(self.layout) - 1))
        region = self.canvas.cget("scrollregion").split()
        total_h = float(region[3]) if len(region) == 4 else 1
        self.canvas.yview_moveto(max(0.0, (self.layout[pno][0] - self.margin / 2) / max(total_h, 1)))
        self._schedule_render()
        self.app.on_view_changed(self)

    def step_page(self, n: int):
        self.go_to(self.current_page + n)
        return "break"

    def set_zoom(self, z: float, fit: Optional[str] = None):
        z = max(0.1, min(z, 6.0))
        self.fit_mode = fit
        if abs(z - self.zoom) < 1e-4 and self.layout:
            return
        self.zoom = z
        self._relayout()
        self._layout_thumbs()
        self._schedule_render()
        self.app.on_view_changed(self)

    def zoom_by(self, factor: float):
        self.set_zoom(self.zoom * factor)

    def fit(self, mode: str):
        self.fit_mode = mode
        self._apply_fit()

    @property
    def zoom_percent(self) -> int:
        return round(self.zoom / (96 / 72 * self.app.scale) * 100)

    def _layout_thumbs(self):
        t = self.thumbs
        t.delete("all")
        self.thumb_items.clear()
        self.thumb_photos.clear()
        self.thumb_layout = []
        s = self.app.scale
        y = int(8 * s)
        x0 = int(10 * s)
        for w, h in self.sizes:
            z = self.thumb_w / w
            th = h * z
            self.thumb_layout.append((y, z, th))
            y += th + int(26 * s)
        for pno, (y, _z, th) in enumerate(self.thumb_layout):
            t.create_rectangle(x0, y, x0 + self.thumb_w, y + th, fill=SURFACE, outline="")
            t.create_rectangle(x0, y, x0 + self.thumb_w, y + th, fill="", outline=EDGE, tags=(f"tb{pno}", "frame"))
            t.create_text(x0 + self.thumb_w / 2, y + th + int(10 * s), text=str(pno + 1), fill=INK,
                          font=(UI_FONT, 9))
        t.configure(scrollregion=(0, 0, self.thumb_w + int(20 * s), y))

    def _render_thumbs(self):
        t = self.thumbs
        if not self.thumb_layout:
            return
        top = t.canvasy(0)
        bottom = t.canvasy(t.winfo_height())
        x0 = int(10 * self.app.scale)
        cur = self.current_page
        for pno, (y, z, th) in enumerate(self.thumb_layout):
            visible = y + th >= top - 100 and y <= bottom + 100
            if visible and self.thumb_photos.get(pno, (None,))[0] != self.generation:
                pix = self.doc[pno].get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
                photo = tk.PhotoImage(data=pix.tobytes("ppm"))
                self.thumb_photos[pno] = (self.generation, photo)
                if pno in self.thumb_items:
                    t.itemconfigure(self.thumb_items[pno], image=photo)
                else:
                    self.thumb_items[pno] = t.create_image(x0, y, image=photo, anchor="nw")
            t.itemconfigure(f"tb{pno}", outline=BRAND_DEEP if pno == cur else EDGE, width=3 if pno == cur else 1)
        t.tag_raise("frame")

    def _thumb_click(self, e):
        y = self.thumbs.canvasy(e.y)
        for pno, (ty, _z, th) in enumerate(self.thumb_layout):
            if ty - 4 <= y <= ty + th + 20:
                self.go_to(pno)
                self.canvas.focus_set()
                return

    def _draw_overlays(self):
        c = self.canvas
        c.delete("ov")
        visible = set(self._visible_pages())
        draw_hotspots(self, visible)
        if self.sel_pno is not None and self.sel_pno in visible:
            self._sel_imgs = []
            for r in self._selection_bands():
                x0, y0, x1, y1 = (round(v) for v in self._to_canvas_rect(self.sel_pno, r))
                img = self._tint(max(1, x1 - x0), max(1, y1 - y0))
                self._sel_imgs.append(img)
                c.create_image(x0, y0, image=img, anchor="nw", tags=("ov",))
        for i, (pno, r) in enumerate(self.find_hits):
            if pno in visible:
                cur = i == self.find_index
                c.create_rectangle(*self._to_canvas_rect(pno, r), outline=HIT_COLOR, width=3 if cur else 1,
                                   tags=("ov",))
        if self.sel_annot and self.sel_annot[0] in visible:
            annot = self._annot(self.sel_annot)
            if annot is not None:
                handles = self._handles()
                if handles:
                    x0, y0, x1, y1 = self._to_canvas_rect(self.sel_annot[0], SH.display_box(annot.parent, annot))
                else:
                    x0, y0, x1, y1 = self._to_canvas_rect(self.sel_annot[0], annot.rect)
                c.create_rectangle(x0 - 3, y0 - 3, x1 + 3, y1 + 3, outline=BRAND_DEEP, width=2, dash=(5, 3),
                                   tags=("ov",))
                for hx, hy in handles.values():
                    c.create_rectangle(hx - HANDLE, hy - HANDLE, hx + HANDLE, hy + HANDLE, fill=SURFACE,
                                       outline=BRAND_DEEP, width=2, tags=("ov",))
        if self.poly and self.poly["pno"] in visible and len(self.poly["pts"]) >= 1:
            pts = []
            for p in self.poly["pts"]:
                pts += self._to_canvas_point(self.poly["pno"], p)
            if len(pts) >= 4:
                c.create_line(*pts, fill=DANGER, width=2, tags=("ov", "poly"))
            for i in range(0, len(pts), 2):
                c.create_oval(pts[i] - 3, pts[i + 1] - 3, pts[i] + 3, pts[i + 1] + 3, fill=DANGER, outline="",
                              tags=("ov", "poly"))
        self.app.shape_bar.refresh(self)
        self.app.update_selection_buttons(self)
        if self.app.tool.get() == "edit":
            self.content.draw(visible)
        c.tag_raise("editor")

    def _to_canvas_point(self, pno: int, p) -> list:
        y, x, _w, _h = self.layout[pno]
        return [x + p.x * self.zoom, y + p.y * self.zoom]

    def _handles(self) -> dict:
        """Pegangan ubah ukuran untuk bentuk atau stempel terpilih (koordinat kanvas)."""
        if not self.sel_annot:
            return {}
        annot = self._annot(self.sel_annot)
        if annot is None or not SH.can_reshape(annot):
            return {}
        x0, y0, x1, y1 = self._to_canvas_rect(self.sel_annot[0], SH.display_box(annot.parent, annot))
        x0, y0, x1, y1 = x0 - 3, y0 - 3, x1 + 3, y1 + 3
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        pts = {"nw": (x0, y0), "ne": (x1, y0), "sw": (x0, y1), "se": (x1, y1)}
        if annot.type[1] != "Stamp":  # stempel hanya dari pojok agar perbandingan sisinya tetap
            pts.update({"n": (mx, y0), "s": (mx, y1), "w": (x0, my), "e": (x1, my)})
        return pts

    def _handle_at(self, cx: float, cy: float) -> Optional[str]:
        for name, (hx, hy) in self._handles().items():
            if abs(cx - hx) <= HANDLE + 3 and abs(cy - hy) <= HANDLE + 3:
                return name
        return None

    def _resized_box(self, box: pymupdf.Rect, handle: str, dx: float, dy: float, keep_ratio: bool) -> pymupdf.Rect:
        r = pymupdf.Rect(box)
        if "w" in handle:
            r.x0 += dx
        if "e" in handle:
            r.x1 += dx
        if "n" in handle:
            r.y0 += dy
        if "s" in handle:
            r.y1 += dy
        r.normalize()
        if keep_ratio and box.width > 0 and box.height > 0:
            scale = max(r.width / box.width, r.height / box.height)
            w, h = box.width * scale, box.height * scale
            ax = box.x1 if "w" in handle else box.x0
            ay = box.y1 if "n" in handle else box.y0
            r = pymupdf.Rect(ax - w if "w" in handle else ax, ay - h if "n" in handle else ay,
                             ax if "w" in handle else ax + w, ay if "n" in handle else ay + h)
        if r.width < 4:
            r.x1 = r.x0 + 4
        if r.height < 4 and box.height >= 4:
            r.y1 = r.y0 + 4
        return r

    def reshape_selected(self, new_box: pymupdf.Rect, label: str):
        """Pindah atau ubah ukuran bentuk terpilih; pilihan mengikuti anotasi hasilnya."""
        if not self.sel_annot:
            return
        pno, xref = self.sel_annot
        with self.document.op(label, need=ANNOT):
            page = self.doc[pno]
            new = SH.reshape(page, page.load_annot(xref), new_box)
            new_xref = new.xref
            del new, page
        self.sel_annot = (pno, new_xref)
        self.changed()
        self.app.set_status(f"{label}. Ctrl+Z untuk mengurungkan.")

    # Poligon dan garis berantai: klik titik demi titik.

    def cancel_poly(self):
        if self.poly:
            self.poly = None
            self._draw_overlays()

    def finish_poly(self):
        poly, self.poly = self.poly, None
        if not poly:
            return
        pts = []
        for p in poly["pts"]:
            if not pts or abs(p.x - pts[-1].x) + abs(p.y - pts[-1].y) > 1:
                pts.append(p)
        closed = poly["tool"] == "poligon"
        if len(pts) < (3 if closed else 2):
            self.app.set_status("Butuh paling sedikit " + ("tiga titik untuk poligon." if closed else
                                                           "dua titik untuk garis berantai."))
            self._draw_overlays()
            return
        try:
            with self.document.op("Gambar " + ("poligon" if closed else "garis berantai"), need=ANNOT):
                annot = SH.add_poly(self.doc[poly["pno"]], pts, closed, self.app.shape_bar.style(poly["tool"]))
                xref = annot.xref
                del annot
            self.sel_annot = (poly["pno"], xref)
        except Exception as ex:  # noqa: BLE001
            self.app.report_error("Bentuk tidak bisa dibuat.", ex)
        self.changed()
        self.app.set_status(("Poligon" if closed else "Garis berantai") + " ditambahkan. Ctrl+Z untuk mengurungkan.")

    def _poly_click(self, pno: int, disp: pymupdf.Point, cx: float, cy: float):
        tool = self.app.tool.get()
        if self.poly and (self.poly["pno"] != pno or self.poly["tool"] != tool):
            self.finish_poly()
        if not self.poly:
            self.poly = {"pno": pno, "tool": tool, "pts": [disp]}
        else:
            first = self._to_canvas_point(pno, self.poly["pts"][0])
            if tool == "poligon" and len(self.poly["pts"]) >= 3 and abs(cx - first[0]) + abs(cy - first[1]) < 10:
                self.finish_poly()  # klik titik pertama menutup poligon
                return
            self.poly["pts"].append(disp)
        self._draw_overlays()

    def _selection_bands(self) -> list:
        """Kata terpilih digabung per baris menjadi satu pita, termasuk spasi di antaranya,
        seperti seleksi di pengolah kata."""
        bands: dict = {}
        order = []
        for w in self.sel_words:
            key = (w[5], w[6])
            r = pymupdf.Rect(w[:4])
            if key in bands:
                bands[key] |= r
            else:
                bands[key] = r
                order.append(key)
        return [bands[k] for k in order]

    def _tint(self, w: int, h: int):
        """Kotak warna seleksi yang tembus pandang (Tk tidak punya isian transparan untuk kotak)."""
        cache = self.__dict__.setdefault("_tint_cache", {})
        if (w, h) not in cache:
            if len(cache) > 300:
                cache.clear()
            cache[(w, h)] = ImageTk.PhotoImage(Image.new("RGBA", (w, h), SELECT_RGBA))
        return cache[(w, h)]

    def _annot(self, ref) -> Optional[pymupdf.Annot]:
        pno, xref = ref
        try:
            # Objek halaman harus tetap hidup selama anotasinya dipakai; bila halaman
            # sudah dibuang, mengakses anotasinya membuat PyMuPDF crash.
            page = self._annot_page
            # Pakai objek halaman yang sama selama masih halaman ini: memuat ulang halaman membuat
            # anotasi yang sudah diambil sebelumnya kehilangan induknya.
            if page is None or page.parent is not self.doc or page.number != pno:
                page = self._annot_page = self.doc[pno]
            return page.load_annot(xref)
        except Exception:  # noqa: BLE001
            return None

    def _words(self, pno: int) -> list:
        key = (self.generation, pno)
        if key not in self.words_cache:
            self.words_cache[key] = E.page_words(self.doc[pno])
        return self.words_cache[key]

    def _press(self, e):
        tool = self.app.tool.get()
        if tool == "edit":
            self.content.press(e)
            return
        if tool == "tambah_teks":
            # Klik pertama di luar kotak yang sedang diketik hanya menempatkan teksnya.
            if self.content.editor or self.annot_editor.active:
                self.content.commit()
                self.annot_editor.commit()
                return "break"
            cx, cy = self._event_xy(e)
            pno = self._page_at(cx, cy)
            if pno is not None:
                if not self.document.allowed(pymupdf.PDF_PERM_MODIFY):
                    self.app.set_status("Pembuat dokumen tidak mengizinkan mengubah isi halaman.")
                    return "break"
                self.content.open_new(pno, self._to_display(pno, cx, cy))
            return "break"
        self.content.commit()
        self.annot_editor.commit()
        self.fields.commit()
        self.canvas.focus_set()
        cx, cy = self._event_xy(e)
        self.click = None
        if tool in CLICK_TOOLS:
            pno = self._page_at(cx, cy)
            if pno is not None:
                disp = self._to_display(pno, cx, cy)
                field = self.hot.field_at(pno, disp)
                if field is not None:
                    self.fields.activate(pno, field, e)
                    return "break"
                sig = self.hot.sig_at(pno, disp)
                if sig is not None:
                    name, rect, signed = sig
                    if signed:
                        self.after_idle(lambda: self.app.verify_signatures(self, focus=name))
                    else:
                        self.after_idle(lambda: self.app.sign_here(self, pno, rect, field=name))
                    return "break"
                link = self.hot.link_at(pno, disp)
                if link is not None:
                    self.click = (e.x, e.y, link)
        if tool == "tangan":
            self.canvas.scan_mark(e.x, e.y)
            return
        pno = self._page_at(cx, cy)
        if pno is None:
            if tool in ("teks", "objek"):
                self.clear_selection()
            return
        disp = self._to_display(pno, cx, cy)
        handle = self._handle_at(cx, cy) if tool in SELECT_TOOLS else None
        if handle:
            annot = self._annot(self.sel_annot)
            self.drag = {"pno": self.sel_annot[0], "start": disp, "cstart": (cx, cy), "moved": False,
                         "resize": handle, "box": SH.display_box(annot.parent, annot),
                         "ratio": annot.type[1] == "Stamp"}
            return
        if tool in POLY_TOOLS:
            self._poly_click(pno, disp, cx, cy)
            return
        self.drag = {"pno": pno, "start": disp, "cstart": (cx, cy), "moved": False}
        if tool in ("teks",) or tool in MARKUP_TOOL:
            self.sel_pno, self.sel_words = pno, []
            self.sel_annot = None
            self._draw_overlays()
        elif tool == "objek":
            page = self.doc[pno]
            annot = E.annot_at(page, E.to_page_point(page, disp))
            xref, label = (annot.xref, E.annot_label(annot)) if annot is not None else (None, None)
            del annot, page
            if xref is None:
                lifted = self._lift_old_whiteout(pno, disp)
                if lifted is not None:
                    xref, label = lifted.xref, E.annot_label(lifted)
            self.sel_annot = (pno, xref) if xref is not None else None
            self.sel_pno, self.sel_words = None, []
            if xref is not None:
                self.app.set_status(f"{label.capitalize()} dipilih. Tarik untuk memindah, Delete untuk menghapus.")
            elif self.content._hit(pno, disp) is not None:
                self.app.set_status("Ini teks atau gambar asli halaman, bukan anotasi. Klik ganda untuk "
                                    "menyuntingnya dengan Edit.")
            else:
                self.app.set_status("Tidak ada anotasi di sini. Klik stabilo, catatan, bentuk, stempel, "
                                    "atau tutup putih untuk memilihnya.")
            self._draw_overlays()
            self.app.on_view_changed(self)
        elif tool == "pena":
            self.pen_points = [disp]

    def _motion(self, e):
        tool = self.app.tool.get()
        if tool == "edit":
            self.content.motion(e)
            return
        if tool == "tangan":
            self.canvas.scan_dragto(e.x, e.y, gain=1)
            self._schedule_render()
            return
        if not self.drag:
            return
        cx, cy = self._event_xy(e)
        self.drag["moved"] = True
        pno = self.drag["pno"]
        disp = self._to_display(pno, cx, cy)
        sx, sy = self.drag["cstart"]
        y, x, _w, _h = self.layout[pno]
        if self.temp_item:
            self.canvas.delete(self.temp_item)
            self.temp_item = None
        if self.drag.get("resize"):
            d = self.drag
            box = self._resized_box(d["box"], d["resize"], (cx - sx) / self.zoom, (cy - sy) / self.zoom, d["ratio"])
            self.temp_item = self.canvas.create_rectangle(*self._to_canvas_rect(pno, box), outline=BRAND_DEEP,
                                                          width=2, dash=(5, 3))
            return
        if tool == "teks" or tool in MARKUP_TOOL:
            page = self.doc[pno]
            p1 = E.to_page_point(page, self.drag["start"])
            p2 = E.to_page_point(page, disp)
            self.sel_words = E.words_between(page, p1, p2, self._words(pno))
            self._draw_overlays()
        elif tool in DRAG_RECT_TOOLS:
            ex, ey = x + disp.x * self.zoom, y + disp.y * self.zoom
            fn = self.canvas.create_oval if tool == "elips" else self.canvas.create_rectangle
            if tool in ("kotak", "elips", "awan"):
                ex, ey = (ex, ey) if not (e.state & 0x0001) else self._square_end(sx, sy, ex, ey)
            self.temp_item = fn(sx, sy, ex, ey, outline=INK if tool in ("tutup_putih", "hapus_area") else DANGER,
                                width=2, dash=(4, 2))
        elif tool in LINE_TOOLS:
            ex, ey = x + disp.x * self.zoom, y + disp.y * self.zoom
            arrow = {"panah": "last", "panah_dua": "both"}.get(tool, "none")
            self.temp_item = self.canvas.create_line(sx, sy, ex, ey, fill=DANGER, width=2, arrow=arrow)
        elif tool == "pena":
            self.pen_points.append(disp)
            pts = []
            for p in self.pen_points:
                pts += [x + p.x * self.zoom, y + p.y * self.zoom]
            if len(pts) >= 4:
                self.temp_item = self.canvas.create_line(*pts, fill=self.app.color.get(), width=2, smooth=True)
        elif tool == "objek" and self.sel_annot:
            annot = self._annot(self.sel_annot)
            if annot is not None and E.can_move(annot):
                x0, y0, x1, y1 = self._to_canvas_rect(pno, annot.rect)
                dx, dy = cx - sx, cy - sy
                self.temp_item = self.canvas.create_rectangle(x0 + dx, y0 + dy, x1 + dx, y1 + dy,
                                                              outline=BRAND_DEEP, width=2, dash=(5, 3))

    def _release(self, e):
        tool = self.app.tool.get()
        if tool == "edit":
            self.content.release(e)
            return
        click, self.click = self.click, None
        if click and abs(e.x - click[0]) + abs(e.y - click[1]) < 5:
            # Klik tanpa menggeser di atas tautan: ikuti tautannya.
            if self.temp_item:
                self.canvas.delete(self.temp_item)
                self.temp_item = None
            self.drag = None
            self.clear_selection()
            follow_link(self, click[2])
            return
        if self.temp_item:
            self.canvas.delete(self.temp_item)
            self.temp_item = None
        if not self.drag:
            return
        drag, self.drag = self.drag, None
        pno = drag["pno"]
        cx, cy = self._event_xy(e)
        end = self._to_display(pno, cx, cy)
        start = drag["start"]
        rect = pymupdf.Rect(min(start.x, end.x), min(start.y, end.y), max(start.x, end.x), max(start.y, end.y))
        big_enough = rect.width * self.zoom > 6 and rect.height * self.zoom > 6
        page = self.doc[pno]
        undo_before = (self.document.undo_name(), len(self.document._undo))
        if drag.get("resize"):
            del page
            if drag["moved"]:
                box = self._resized_box(drag["box"], drag["resize"], end.x - start.x, end.y - start.y, drag["ratio"])
                try:
                    self.reshape_selected(box, "Ubah ukuran")
                except Exception as ex:  # noqa: BLE001
                    self.app.report_error("Ukuran tidak bisa diubah.", ex)
            return
        try:
            if tool in MARKUP_TOOL:
                if self.sel_words:
                    words = [w[:4] for w in self.sel_words]
                    with self.document.op(TOOL_HINTS_NAMES.get(tool, tool), need=ANNOT):
                        E.add_markup(self.doc[pno], MARKUP_TOOL[tool], words, self._markup_color(MARKUP_TOOL[tool]))
                    self.clear_selection(redraw=False)
                    self.changed()
            elif tool == "teks":
                self.app.on_view_changed(self)
            elif tool == "objek" and drag["moved"] and self.sel_annot and self._handles():
                annot = self._annot(self.sel_annot)
                box = SH.display_box(annot.parent, annot)
                del annot
                self.reshape_selected(box + (end.x - start.x, end.y - start.y, end.x - start.x, end.y - start.y),
                                      "Pindah " + SH.label(self._annot(self.sel_annot)))
            elif tool == "objek" and drag["moved"] and self.sel_annot:
                annot = self._annot(self.sel_annot)
                if annot is not None and E.can_move(annot):
                    dx, dy = (end.x - start.x), (end.y - start.y)
                    with self.document.op("Pindah anotasi", need=ANNOT):
                        E.move_annot(self.doc[pno], self._annot(self.sel_annot), dx, dy)
                    self.changed()
                elif annot is not None:
                    self.app.set_status("Jenis anotasi ini tidak bisa dipindah. Hapus lalu buat ulang bila perlu.")
            elif tool == "catatan":
                text = TextDialog(self, "Catatan", "Isi catatan:", near=(e.x_root, e.y_root)).result
                if text and text.strip():
                    with self.document.op("Tambah catatan", need=ANNOT):
                        E.add_note(self.doc[pno], start, text)
                    self.changed()
            elif tool == "gambar":
                path = filedialog.askopenfilename(parent=self, title="Pilih gambar", filetypes=IMAGE_TYPES)
                if path:
                    target = rect if big_enough else E.default_image_rect(page, start, path)
                    with self.document.op("Sisipkan gambar"):
                        E.add_image(self.doc[pno], target, path)
                    self.changed()
            elif tool == "stempel" and self.app.stamp_item:
                item = self.app.stamp_item
                png, w, h = stamps.render(item)
                if big_enough:
                    # Ukuran mengikuti kotak yang ditarik, tetapi perbandingan sisi stempel tetap.
                    k = min(rect.width / w, rect.height / h)
                    target = stamps.default_rect(pymupdf.Point((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2),
                                                 w * k, h * k)
                else:
                    target = stamps.default_rect(start, w, h)
                with self.document.op("Stempel", need=ANNOT):
                    placed = stamps.place(self.doc[pno], target, png, stamps.name_of(item))
                    self.sel_annot = (pno, placed.xref)  # langsung terpilih: pegangan ukuran tampil
                    del placed
                self.changed()
            elif tool == "tautan":
                if big_enough:
                    self.new_link(pno, rect)
                else:
                    link = self.hot.link_at(pno, start)
                    if link is not None:
                        self._link_menu(pno, link, e)
            elif tool == "ttd_digital":
                if not big_enough:
                    w, h = min(230, page.rect.width * 0.45), 78
                    rect = pymupdf.Rect(start.x - w / 2, start.y - h / 2, start.x + w / 2, start.y + h / 2)
                    rect = rect + (max(0, -rect.x0), max(0, -rect.y0), max(0, -rect.x0), max(0, -rect.y0))
                    rect = rect - (max(0, rect.x1 - page.rect.x1), max(0, rect.y1 - page.rect.y1),
                                   max(0, rect.x1 - page.rect.x1), max(0, rect.y1 - page.rect.y1))
                del page
                self.after_idle(lambda: self.app.sign_here(self, pno, rect))
            elif tool == "potong" and big_enough:
                if rect.width < E.MIN_CROP or rect.height < E.MIN_CROP:
                    self.app.set_status("Kotak terlalu kecil. Sisakan paling sedikit 1,3 cm di setiap sisi.")
                else:
                    self.crop(pno, rect)
            elif tool == "tutup_putih" and big_enough:
                with self.document.op("Tutup putih", need=ANNOT):
                    annot = E.whiteout(self.doc[pno], rect)
                    self.sel_annot = (pno, annot.xref)
                    del annot
                self.changed()
            elif tool == "hapus_area" and big_enough:
                with self.document.op("Hapus isi area"):
                    E.clear_area(self.doc[pno], rect)
                self.changed()
                self.app.set_status("Isi area dihapus. Ctrl+Z untuk mengurungkan.")
            elif tool in ("kotak", "elips", "awan") and big_enough:
                if e.state & 0x0001:  # Shift: persegi atau lingkaran
                    side = max(rect.width, rect.height)
                    rect = pymupdf.Rect(start.x if end.x >= start.x else start.x - side,
                                        start.y if end.y >= start.y else start.y - side,
                                        (start.x if end.x >= start.x else start.x - side) + side,
                                        (start.y if end.y >= start.y else start.y - side) + side)
                with self.document.op({"kotak": "Gambar kotak", "elips": "Gambar elips", "awan": "Gambar awan"}[tool],
                                      need=ANNOT):
                    annot = SH.add_box(self.doc[pno], "elips" if tool == "elips" else "kotak", rect,
                                       self.app.shape_bar.style(tool))
                    self.sel_annot = (pno, annot.xref)
                    del annot
                self.changed()
            elif tool in LINE_TOOLS and drag["moved"] and (abs(end.x - start.x) + abs(end.y - start.y)) * self.zoom > 6:
                with self.document.op("Gambar " + tool.replace("_dua", " dua arah"), need=ANNOT):
                    annot = SH.add_line(self.doc[pno], start, end, self.app.shape_bar.style(tool))
                    self.sel_annot = (pno, annot.xref)
                    del annot
                self.changed()
            elif tool == "pena" and len(self.pen_points) > 1:
                with self.document.op("Coretan pena", need=ANNOT):
                    st = self.app.shape_bar.style(tool)
                    annot = E.add_ink(self.doc[pno], self.pen_points, st.stroke, st.width)
                    SH.apply_style(annot, st)
                    self.sel_annot = (pno, annot.xref)
                    del annot
                self.changed()
        except Exception as ex:  # noqa: BLE001
            self.app.report_error("Perubahan tidak bisa diterapkan.", ex)
        else:
            if (self.document.undo_name(), len(self.document._undo)) != undo_before and tool in DONE_NOTES:
                self.app.set_status(f"{DONE_NOTES[tool]} Ctrl+Z untuk mengurungkan.")
        finally:
            self.pen_points = []

    def _delete_key(self, _e=None):
        if self.app.tool.get() == "edit":
            self.content.delete_selected()
        else:
            self.delete_selected_annot()
        return "break"

    def _double(self, e):
        if self.poly:
            self.finish_poly()
            return "break"
        if self.app.tool.get() != "objek":
            return
        cx, cy = self._event_xy(e)
        pno = self._page_at(cx, cy)
        if pno is None:
            return
        page = self.doc[pno]
        disp = self._to_display(pno, cx, cy)
        annot = E.annot_at(page, E.to_page_point(page, disp))
        if annot is not None:
            self.sel_annot = (pno, annot.xref)
            if annot.type[1] in ("FreeText", "Text"):
                self.edit_selected_annot()
            return
        if self.content._hit(pno, disp) is not None:
            # Teks dan gambar asli halaman bukan anotasi: buka di mode Edit, tepat di titik yang diklik.
            self.app.tool.set("edit")
            self.after_idle(lambda: (self.content.press(e), self.content.release(e)))

    def _lift_old_whiteout(self, pno: int, disp):
        """Tutup putih dari versi 0.5.0 ke bawah tergambar di isi halaman. Bila diklik, jadikan objek."""
        try:
            page = self.doc[pno]
            ppt = E.to_page_point(page, disp)
            if not any(ppt in h[3] for h in E.old_whiteouts(page)):
                return None
            del page
            with self.document.op("Angkat tutup putih lama", need=ANNOT):
                annot = E.lift_old_whiteout(self.doc[pno], disp)
                if annot is None:
                    raise LookupError
                xref = annot.xref
        except LookupError:
            return None
        except Exception as ex:  # noqa: BLE001
            self.app.report_error("Tutup putih lama tidak bisa diangkat.", ex)
            return None
        self.changed()
        return self._annot((pno, xref))

    def edit_selected_annot(self):
        annot = self._annot(self.sel_annot) if self.sel_annot else None
        if annot is None:
            self.app.set_status("Pilih dulu catatan atau kotak teks dengan alat Pilih, lalu klik Ubah.")
            return
        kind = annot.type[1]
        if kind not in ("FreeText", "Text"):
            self.app.set_status(f"Isi {E.annot_label(annot)} tidak berupa teks.")
            return
        if kind == "FreeText":
            self.annot_editor.open(*self.sel_annot)
            return
        x0, y0, x1, y1 = self._to_canvas_rect(self.sel_annot[0], annot.rect)
        near = (int(self.canvas.winfo_rootx() + x1 - self.canvas.canvasx(0)),
                int(self.canvas.winfo_rooty() + y0 - self.canvas.canvasy(0)))
        new = TextDialog(self, "Ubah catatan", "Isi catatan:", annot.info.get("content", ""), near=near).result
        if new is None:
            return
        pno, xref = self.sel_annot
        with self.document.op("Ubah teks", need=ANNOT):
            page = self.doc[pno]
            a = page.load_annot(xref)
            if kind == "FreeText":
                E.edit_text_box(page, a, new)
            else:
                a.set_info(content=new)
                a.update()
        self.changed()

    def delete_selected_annot(self):
        if not self.sel_annot:
            self.app.set_status("Belum ada yang terpilih. Klik objeknya dengan alat Pilih, lalu tekan Hapus atau Delete.")
            return
        pno, xref = self.sel_annot
        annot = self._annot(self.sel_annot)
        if annot is None:
            return
        label = E.annot_label(annot)
        with self.document.op(f"Hapus {label}", need=ANNOT):
            page = self.doc[pno]
            page.delete_annot(page.load_annot(xref))
        self.sel_annot = None
        self.changed()
        self.app.set_status(f"{label.capitalize()} dihapus. Ctrl+Z untuk mengurungkan.")

    def _context(self, e):
        if self.app.tool.get() == "edit":
            self.content.context(e)
            return
        cx, cy = self._event_xy(e)
        menu = tk.Menu(self, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                       activeforeground=INK, font=(UI_FONT, 10))
        if self.sel_words:
            menu.add_command(label="Salin teks (Ctrl+C)", command=self.copy_selection)
            menu.add_separator()
            menu.add_command(label="Stabilo", command=lambda: self.markup_selection("highlight"))
            menu.add_command(label="Garis bawah", command=lambda: self.markup_selection("underline"))
            menu.add_command(label="Coret", command=lambda: self.markup_selection("strikeout"))
        else:
            pno = self._page_at(cx, cy)
            link = self.hot.link_at(pno, self._to_display(pno, cx, cy)) if pno is not None else None
            if link is not None:
                self._link_menu(pno, link, e)
                return
            if pno is not None:
                page = self.doc[pno]
                annot = E.annot_at(page, E.to_page_point(page, self._to_display(pno, cx, cy)))
                if annot is not None:
                    self.sel_annot = (pno, annot.xref)
                    self._draw_overlays()
                    kind = annot.type[1]
                    if kind in ("FreeText", "Text"):
                        menu.add_command(label="Ubah teks" if kind == "FreeText" else "Ubah catatan…",
                                         command=self.edit_selected_annot)
                    palette = self.app.color_palette(kind)
                    if palette:
                        sub = tk.Menu(menu, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                                      activeforeground=INK, font=(UI_FONT, 10))
                        for label, hexcolor in palette:
                            sub.add_command(label=label, image=self.app._swatch(hexcolor), compound="left",
                                            command=lambda c=hexcolor: self.recolor_selected(c))
                        sub.add_separator()
                        sub.add_command(label="Warna lain…", command=self._recolor_custom)
                        menu.add_cascade(label="Warna", menu=sub)
                    menu.add_command(label=f"Hapus {E.annot_label(annot)} (Delete)",
                                     command=self.delete_selected_annot)
        if menu.index("end") is None:
            return
        menu.tk_popup(e.x_root, e.y_root)

    def clear_selection(self, redraw: bool = True):
        self.sel_pno, self.sel_words = None, []
        self.sel_annot = None
        if redraw:
            self._draw_overlays()
            self.app.on_view_changed(self)

    def selected_text(self) -> str:
        return E.words_text(self.sel_words) if self.sel_words else ""

    def copy_selection(self):
        text = self.selected_text()
        if text and not self.document.allowed(pymupdf.PDF_PERM_COPY):
            self.app.set_status("Pembuat dokumen tidak mengizinkan menyalin teks.")
            return "break"
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.app.set_status(f"{len(text)} karakter disalin.")
        return "break"

    def markup_selection(self, kind: str):
        if not self.sel_words or self.sel_pno is None:
            self.app.set_status("Pilih teks dulu dengan alat \"Pilih teks\".")
            return
        with self.document.op({"highlight": "Stabilo", "underline": "Garis bawah", "strikeout": "Coret"}[kind],
                              need=ANNOT):
            E.add_markup(self.doc[self.sel_pno], kind, [w[:4] for w in self.sel_words], self._markup_color(kind))
        self.clear_selection(redraw=False)
        self.changed()

    def _markup_color(self, kind: str) -> str:
        return self.app.mark_color.get() if kind == "highlight" else self.app.color.get()

    def recolor_selected(self, color: str, kinds: Optional[tuple] = None) -> bool:
        """Ganti warna anotasi terpilih. kinds membatasi jenis yang diubah oleh tombol warna tertentu."""
        annot = self._annot(self.sel_annot) if self.sel_annot else None
        if annot is None or (kinds and annot.type[1] not in kinds):
            return False
        if kinds and E.is_whiteout(annot) and "Whiteout" not in kinds:
            return False
        pno, xref = self.sel_annot
        label = E.annot_label(annot)
        del annot
        with self.document.op("Ganti warna", need=ANNOT):
            page = self.doc[pno]
            done = E.set_annot_color(page, page.load_annot(xref), color)
        if not done:
            self.app.set_status(f"Warna {label} tidak bisa diganti.")
            return False
        self.changed()
        self.app.set_status(f"Warna {label} diganti. Ctrl+Z untuk mengurungkan.")
        return True

    def _recolor_custom(self):
        from tkinter import colorchooser
        _rgb, c = colorchooser.askcolor(parent=self.winfo_toplevel(), title="Warna anotasi")
        if c:
            self.recolor_selected(c.lower())

    def changed(self, relayout: bool = False):
        self.refresh(relayout=relayout)

    def after_save(self):
        """Menyimpan dengan pembersihan menomori ulang objek PDF di memori, jadi rujukan lama dibuang."""
        self.clear_selection(redraw=False)
        self.refresh()

    def _link_menu(self, pno: int, link: dict, e):
        menu = tk.Menu(self, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                       activeforeground=INK, font=(UI_FONT, 10))
        menu.add_command(label=F.describe(link)[:70], state="disabled")
        menu.add_separator()
        menu.add_command(label="Buka tautan", command=lambda: follow_link(self, link))
        menu.add_command(label="Ubah tautan…", command=lambda: self.edit_link(pno, link))
        menu.add_command(label="Hapus tautan", command=lambda: self.delete_link(pno, link))
        menu.tk_popup(e.x_root, e.y_root)

    def new_link(self, pno: int, rect: pymupdf.Rect):
        target = LinkDialog(self, self.doc.page_count, pno).result
        if not target:
            return
        with self.document.op("Tambah tautan", need=ANNOT):
            F.add_link(self.doc[pno], rect, target)
        self.changed()
        self.app.set_status("Tautan ditambahkan. Klik dengan alat Tangan untuk mencobanya.")

    def edit_link(self, pno: int, link: dict):
        target = LinkDialog(self, self.doc.page_count, pno, link).result
        if not target:
            return
        with self.document.op("Ubah tautan", need=ANNOT):
            F.update_link(self.doc[pno], link, target)
        self.changed()

    def delete_link(self, pno: int, link: dict):
        with self.document.op("Hapus tautan", need=ANNOT):
            F.delete_link(self.doc[pno], link)
        self.changed()
        self.app.set_status("Tautan dihapus. Ctrl+Z untuk mengurungkan.")

    def crop(self, pno: int, rect: pymupdf.Rect):
        res = CropDialog(self, rect, pno, self.doc.page_count).result
        if not res:
            return
        with self.document.op("Potong halaman"):
            n = E.crop_pages(self.doc, res["pages"], rect)
        self.refresh(relayout=True, keep_page=pno)
        skipped = len(res["pages"]) - n
        extra = f" {skipped} halaman dilewati karena kotaknya di luar halaman itu." if skipped else ""
        self.app.set_status(f"{n} halaman dipotong. Batalkan potongan di tab Halaman bila perlu.{extra}")

    def open_find(self):
        if not self.findbar.winfo_ismapped():
            self.findbar.pack(fill="x", before=self.body)
        self.find_entry.focus_set()
        self.find_entry.select_range(0, "end")

    def close_find(self):
        self.findbar.pack_forget()
        self.find_hits, self.find_index = [], -1
        self.find_lbl.configure(text="")
        self._draw_overlays()
        self.canvas.focus_set()

    def find_step(self, step: int):
        needle = self.find_var.get().strip()
        if not needle:
            return "break"
        if getattr(self, "_last_needle", None) != (needle, self.generation):
            self._last_needle = (needle, self.generation)
            self.find_hits = E.search(self.doc, needle)
            self.find_index = -1
            if not self.find_hits:
                self.find_lbl.configure(text="Tidak ditemukan. Halaman hasil scan perlu OCR dulu.")
                self._draw_overlays()
                return "break"
        self.find_index = (self.find_index + step) % len(self.find_hits)
        pno, rect = self.find_hits[self.find_index]
        self.find_lbl.configure(text=f"{self.find_index + 1} dari {len(self.find_hits)}")
        y, _x, _w, _h = self.layout[pno]
        d = E.to_display_rect(self.doc[pno], rect)
        region = self.canvas.cget("scrollregion").split()
        total_h = float(region[3])
        target = y + d.y0 * self.zoom - self.canvas.winfo_height() / 3
        self.canvas.yview_moveto(max(0.0, target / total_h))
        self._schedule_render()
        self.app.on_view_changed(self)
        return "break"
