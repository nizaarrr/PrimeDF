"""Bagian antarmuka untuk formulir, tautan, dan potong halaman di penampil dokumen."""
from __future__ import annotations

import webbrowser
from typing import Optional

import tkinter as tk
from tkinter import messagebox, ttk

import pymupdf

import core
import editing as E
import forms as F
from panels import BRAND, BRAND_DEEP, EDGE, INK, PAPER, SURFACE, UI_FONT, place_dialog

FIELD_LINE = "#3F7A22"
LINK_LINE = "#1F5FA8"


class HotSpots:
    """Kolom formulir dan tautan per halaman, disimpan sampai dokumen berubah."""

    def __init__(self, view):
        self.view = view
        self.cache: dict[tuple[int, int], tuple[list, list]] = {}

    def get(self, pno: int) -> tuple[list, list]:
        key = (self.view.generation, pno)
        if key not in self.cache:
            if len(self.cache) > 60:
                self.cache.clear()
            page = self.view.doc[pno]
            try:
                fields = F.fields(page)
            except Exception:  # noqa: BLE001  kolom rusak tidak boleh menghentikan tampilan
                fields = []
            try:
                links = F.links(page)
            except Exception:  # noqa: BLE001
                links = []
            del page
            self.cache[key] = (fields, links)
        return self.cache[key]

    def sig_at(self, pno: int, disp: pymupdf.Point) -> Optional[tuple]:
        key = (self.view.generation, pno, "sig")
        if key not in self.cache:
            page = self.view.doc[pno]
            try:
                self.cache[key] = F.signature_fields(page)
            except Exception:  # noqa: BLE001
                self.cache[key] = []
            del page
        for item in self.cache[key]:
            if item[1].contains(disp):
                return item
        return None

    def field_at(self, pno: int, disp: pymupdf.Point) -> Optional[F.Field]:
        for f in self.get(pno)[0]:
            if f.rect.contains(disp):
                return f
        return None

    def link_at(self, pno: int, disp: pymupdf.Point) -> Optional[dict]:
        for link in self.get(pno)[1]:
            if link["display"].contains(disp):
                return link
        return None


class FieldEditor:
    """Mengisi kolom formulir langsung di halaman. Kolom teks mendapat kotak ketik di atas kolomnya;
    kotak centang, tombol pilihan, dan daftar pilihan langsung diubah saat diklik."""

    def __init__(self, view):
        self.view = view
        self.widget = None
        self.item = None
        self.target: Optional[tuple[int, F.Field]] = None

    @property
    def active(self) -> bool:
        return self.widget is not None

    def activate(self, pno: int, field: F.Field, e=None) -> None:
        v = self.view
        if field.read_only:
            v.app.set_status(f"Kolom '{field.name}' hanya bisa dibaca.")
            return
        if not v.document.allowed(pymupdf.PDF_PERM_FORM):
            v.app.set_status("Pembuat dokumen tidak mengizinkan pengisian formulir.")
            return
        self.commit()
        if field.kind == F.T_TEXT:
            self._start_text(pno, field)
        elif field.kind == F.T_CHECK:
            self._apply("Isi formulir", lambda page: F.toggle_check(page, field.xref), pno)
        elif field.kind == F.T_RADIO:
            self._apply("Isi formulir", lambda page: F.choose_radio(page, field.xref), pno)
        elif field.kind in (F.T_COMBO, F.T_LIST):
            self._choices(pno, field, e)

    def _apply(self, label: str, fn, pno: int):
        v = self.view
        with v.document.op(label, need=pymupdf.PDF_PERM_FORM):
            page = v.doc[pno]
            fn(page)
            del page
        v.changed()

    def _choices(self, pno: int, field: F.Field, e):
        v = self.view
        menu = tk.Menu(v, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                       activeforeground=INK, font=(UI_FONT, 10))
        current = field.value if isinstance(field.value, str) else ""
        for choice in field.choices:
            value, label = (choice[0], choice[1]) if isinstance(choice, (list, tuple)) else (choice, choice)
            mark = "✓  " if value == current else "    "
            menu.add_command(label=mark + str(label),
                             command=lambda val=value: self._apply(
                                 "Isi formulir", lambda page: F.set_choice(page, field.xref, val), pno))
        if not field.choices:
            menu.add_command(label="Kolom ini tidak punya pilihan.", state="disabled")
        x0, y0, _x1, y1 = self._canvas_rect(pno, field.rect)
        c = v.canvas
        x = int(c.winfo_rootx() + x0 - c.canvasx(0)) if e is None else e.x_root
        y = int(c.winfo_rooty() + y1 - c.canvasy(0)) if e is None else e.y_root
        menu.tk_popup(x, y)

    def _canvas_rect(self, pno: int, disp: pymupdf.Rect) -> tuple:
        v = self.view
        y, x, _w, _h = v.layout[pno]
        return (x + disp.x0 * v.zoom, y + disp.y0 * v.zoom, x + disp.x1 * v.zoom, y + disp.y1 * v.zoom)

    def _start_text(self, pno: int, field: F.Field):
        v = self.view
        x0, y0, x1, y1 = self._canvas_rect(pno, field.rect)
        size = field.fontsize or min(12.0, max(field.rect.height * 0.62, 7.0))
        font = (UI_FONT, -max(int(size * v.zoom), 9))
        text = field.value if isinstance(field.value, str) else ""
        common = dict(background=SURFACE, foreground=INK, insertbackground=INK, relief="flat",
                      highlightthickness=2, highlightbackground=BRAND_DEEP, highlightcolor=BRAND_DEEP, font=font)
        if field.multiline:
            w = tk.Text(v.canvas, wrap="word", undo=True, padx=2, pady=1, **common)
            w.insert("1.0", text)
            w.bind("<Control-Return>", lambda e: (self.commit(), "break")[1])
        else:
            w = tk.Entry(v.canvas, show="•" if field.password else "", **common)
            w.insert(0, text)
            w.select_range(0, "end")
            w.bind("<Return>", lambda e: (self.commit(), "break")[1])
        w.bind("<Escape>", lambda e: (self.cancel(), "break")[1])
        w.bind("<Tab>", lambda e: (self.next_field(1), "break")[1])
        w.bind("<Shift-Tab>", lambda e: (self.next_field(-1), "break")[1])
        w.bind("<FocusOut>", lambda e: self._focus_out())
        self.widget, self.target = w, (pno, field)
        self.original = text
        self.item = v.canvas.create_window(x0 - 2, y0 - 2, window=w, anchor="nw", width=max(x1 - x0 + 4, 40),
                                           height=max(y1 - y0 + 4, 20), tags=("editor", "fieldedit"))
        w.focus_set()
        hint = "Ctrl+Enter menyimpan" if field.multiline else "Enter menyimpan"
        limit = f", maksimal {field.max_len} karakter" if field.max_len else ""
        v.app.set_status(f"Mengisi '{field.name or 'kolom teks'}'{limit}. {hint}, Tab ke kolom berikutnya, Esc batal.")

    def _focus_out(self):
        # Fokus pindah ke menu atau dialog milik kotak ini sendiri tidak dihitung sebagai selesai.
        if self.widget is not None:
            self.view.after(10, self._commit_if_left)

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

    def _value(self) -> str:
        w = self.widget
        return w.get("1.0", "end-1c") if isinstance(w, tk.Text) else w.get()

    def _close(self):
        if self.item is not None:
            self.view.canvas.delete(self.item)
        if self.widget is not None:
            self.widget.destroy()
        self.widget = self.item = None

    def cancel(self):
        self._close()
        self.target = None
        self.view.canvas.focus_set()
        self.view.app.set_status("Pengisian kolom dibatalkan.")

    def commit(self) -> bool:
        """Simpan isi kotak ketik ke kolomnya. True bila dokumen berubah."""
        if self.widget is None or self.target is None:
            return False
        value = self._value()
        pno, field = self.target
        self._close()
        self.target = None
        if value == self.original:
            return False
        v = self.view
        try:
            with v.document.op("Isi formulir", need=pymupdf.PDF_PERM_FORM):
                page = v.doc[pno]
                F.set_text(page, field.xref, value)
                del page
        except E.Dibatasi as ex:
            v.app.set_status(str(ex))
            return False
        v.changed()
        return True

    def next_field(self, step: int):
        """Simpan kolom ini lalu pindah ke kolom teks berikutnya (Tab) atau sebelumnya (Shift+Tab)."""
        if self.target is None:
            return
        pno, field = self.target
        self.commit()
        v = self.view
        order = []
        for p in range(v.doc.page_count):
            for f in v.hot.get(p)[0]:
                if f.kind == F.T_TEXT and not f.read_only:
                    order.append((p, f))
        if not order:
            return
        keys = [(p, f.xref) for p, f in order]
        i = keys.index((pno, field.xref)) if (pno, field.xref) in keys else -1
        p, f = order[(i + step) % len(order)]
        if not v.page_visible(p, f.rect):
            v.go_to(p)
            v.update_idletasks()
        self._start_text(p, f)


def draw_hotspots(view, visible: set) -> None:
    """Garis tipis di sekitar kolom formulir, serta kotak tautan saat alat Tautan aktif."""
    c = view.canvas
    show_fields = view.app.form_highlight.get()
    show_links = view.app.tool.get() == "tautan"
    if not (show_fields or show_links):
        return
    for pno in visible:
        fields, links = view.hot.get(pno)
        y, x, _w, _h = view.layout[pno]
        z = view.zoom
        if show_fields:
            for f in fields:
                r = f.rect
                c.create_rectangle(x + r.x0 * z, y + r.y0 * z, x + r.x1 * z, y + r.y1 * z,
                                   outline=EDGE if f.read_only else FIELD_LINE, width=1, tags=("ov",))
        if show_links:
            for link in links:
                r = link["display"]
                c.create_rectangle(x + r.x0 * z, y + r.y0 * z, x + r.x1 * z, y + r.y1 * z, outline=LINK_LINE,
                                   width=2, dash=(4, 2), tags=("ov",))


def follow_link(view, link: dict) -> None:
    kind = link.get("kind")
    target = link.get("page", -1)
    if kind in (pymupdf.LINK_GOTO, pymupdf.LINK_NAMED) and isinstance(target, int) and target >= 0:
        view.go_to(target)
        view.app.set_status(f"Pindah ke halaman {target + 1} lewat tautan.")
        return
    uri = link.get("uri") or ""
    if kind == pymupdf.LINK_URI and uri.lower().startswith(F.SAFE_SCHEMES):
        what = "aplikasi surel" if uri.lower().startswith("mailto:") else "peramban"
        if messagebox.askyesno(core.APP_NAME, f"Buka tautan ini di {what}?\n\n{uri}\n\n"
                                              "PrimeDF tidak mengirim isi dokumen. Alamat ini dibuka oleh "
                                              f"{what} Anda dan bisa memerlukan internet.",
                               parent=view.winfo_toplevel()):
            webbrowser.open(uri)
        return
    view.app.set_status("Tautan ini menjalankan berkas, program, atau skrip lain. Demi keamanan, PrimeDF "
                        "tidak membukanya.")


class LinkDialog(tk.Toplevel):
    def __init__(self, parent, page_count: int, current: int, link: Optional[dict] = None):
        super().__init__(parent, background=PAPER)
        self.title("Ubah tautan" if link else "Tautan baru")
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        self.page_count = page_count
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        self.kind = tk.StringVar(value="page")
        self.page = tk.StringVar(value=str(current + 1))
        self.url = tk.StringVar()
        self.mail = tk.StringVar()
        if link:
            uri = link.get("uri") or ""
            if uri.lower().startswith("mailto:"):
                self.kind.set("mail")
                self.mail.set(uri[7:])
            elif uri:
                self.kind.set("url")
                self.url.set(uri)
            elif isinstance(link.get("page"), int) and link["page"] >= 0:
                self.page.set(str(link["page"] + 1))
        ttk.Label(frm, text="Saat diklik, tautan ini membuka:").grid(row=0, column=0, columnspan=2, sticky="w")
        rows = (("page", "Halaman di dokumen ini"), ("url", "Alamat web"), ("mail", "Surel ke alamat"))
        self.inputs = {}
        for i, (key, label) in enumerate(rows):
            ttk.Radiobutton(frm, text=label, value=key, variable=self.kind, command=self._sync).grid(
                row=1 + i, column=0, sticky="w", pady=3)
        self.inputs["page"] = ttk.Spinbox(frm, from_=1, to=page_count, textvariable=self.page, width=8)
        self.inputs["url"] = ttk.Entry(frm, textvariable=self.url, width=34)
        self.inputs["mail"] = ttk.Entry(frm, textvariable=self.mail, width=34)
        for i, key in enumerate(("page", "url", "mail")):
            self.inputs[key].grid(row=1 + i, column=1, sticky="w", padx=(10, 0))
        self.error = ttk.Label(frm, style="Muted.TLabel", foreground="#8A1F11")
        self.error.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        b = ttk.Frame(frm)
        b.grid(row=5, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(b, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(b, text="Simpan tautan", style="Accent.TButton", command=self._ok).pack(side="right", padx=6)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._ok())
        self._sync()
        place_dialog(self)
        self.grab_set()
        self.inputs[self.kind.get()].focus_set()
        self.wait_window()

    def _sync(self):
        for key, w in self.inputs.items():
            w.state(["!disabled"] if key == self.kind.get() else ["disabled"])

    def _ok(self):
        kind = self.kind.get()
        if kind == "page":
            try:
                n = int(self.page.get())
            except ValueError:
                n = 0
            if not 1 <= n <= self.page_count:
                self.error.configure(text=f"Nomor halaman harus antara 1 dan {self.page_count}.")
                return
            self.result = {"kind": "page", "page": n - 1}
        elif kind == "url":
            url = self.url.get().strip()
            if not url or " " in url or "." not in url:
                self.error.configure(text="Tulis alamat web lengkap, misalnya https://pajak.go.id.")
                return
            if "://" not in url:
                url = "https://" + url
            if not url.lower().startswith(("http://", "https://")):
                self.error.configure(text="Hanya alamat http atau https yang bisa dipakai.")
                return
            self.result = {"kind": "uri", "uri": url}
        else:
            mail = self.mail.get().strip()
            if "@" not in mail or " " in mail:
                self.error.configure(text="Alamat surel belum benar.")
                return
            self.result = {"kind": "uri", "uri": "mailto:" + mail}
        self.destroy()


class CropDialog(tk.Toplevel):
    """Pilih halaman yang dipotong dengan kotak yang sama."""

    def __init__(self, parent, rect: pymupdf.Rect, current: int, page_count: int):
        super().__init__(parent, background=PAPER)
        self.title("Potong halaman")
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        self.page_count, self.current = page_count, current
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        mm = 25.4 / 72
        ttk.Label(frm, text=f"Ukuran hasil: {rect.width * mm:.0f} × {rect.height * mm:.0f} mm, "
                            f"bergeser {rect.x0 * mm:.0f} mm dari kiri dan {rect.y0 * mm:.0f} mm dari atas.").pack(
            anchor="w")
        self.scope = tk.StringVar(value="this")
        self.ranges = tk.StringVar(value=f"{current + 1}-{page_count}")
        ttk.Radiobutton(frm, text=f"Halaman ini saja (halaman {current + 1})", value="this", variable=self.scope,
                        command=self._sync).pack(anchor="w", pady=(10, 2))
        ttk.Radiobutton(frm, text=f"Semua halaman ({page_count})", value="all", variable=self.scope,
                        command=self._sync).pack(anchor="w", pady=2)
        row = ttk.Frame(frm)
        row.pack(anchor="w", pady=2)
        ttk.Radiobutton(row, text="Halaman", value="range", variable=self.scope, command=self._sync).pack(side="left")
        self.range_entry = ttk.Entry(row, textvariable=self.ranges, width=18)
        self.range_entry.pack(side="left", padx=6)
        ttk.Label(frm, style="Muted.TLabel", wraplength=420, justify="left",
                  text="Bagian di luar kotak hanya disembunyikan, tidak dihapus. Untuk menghapus data sensitif "
                       "secara permanen, gunakan Redaksi di tab Lindungi. Halaman yang lebih kecil dari kotak "
                       "ikut dipangkas ke batasnya sendiri.").pack(anchor="w", pady=(10, 0))
        self.error = ttk.Label(frm, style="Muted.TLabel", foreground="#8A1F11")
        self.error.pack(anchor="w")
        b = ttk.Frame(frm)
        b.pack(fill="x", pady=(10, 0))
        ttk.Button(b, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(b, text="Potong", style="Accent.TButton", command=self._ok).pack(side="right", padx=6)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._ok())
        self._sync()
        place_dialog(self)
        self.grab_set()
        self.focus_set()
        self.wait_window()

    def _sync(self):
        self.range_entry.state(["!disabled"] if self.scope.get() == "range" else ["disabled"])

    def _ok(self):
        scope = self.scope.get()
        if scope == "this":
            pages = [self.current]
        elif scope == "all":
            pages = list(range(self.page_count))
        else:
            try:
                pages = sorted({p for group in core.parse_ranges(self.ranges.get(), self.page_count) for p in group})
            except ValueError as ex:
                self.error.configure(text=str(ex))
                return
        self.result = {"pages": pages}
        self.destroy()
