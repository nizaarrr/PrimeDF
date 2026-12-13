"""Dialog Header & footer dan Watermark, dengan pratinjau halaman."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk
from typing import Optional

import core
import pagemarks as M
from icons import Tooltip
from panels import PAPER, SUNKEN, place_dialog

IMAGE_TYPES = [("Gambar", "*.png *.jpg *.jpeg *.bmp"), ("Semua berkas", "*.*")]


class PageMarksDialog(tk.Toplevel):
    def __init__(self, app, view, mode: str = "hf"):
        super().__init__(app.root, background=PAPER)
        self.app, self.view = app, view
        self.title("Header, footer, dan watermark")
        self.transient(app.root)
        self.resizable(False, False)
        self._job = None
        self._photo = None
        self._last_entry = None
        n = view.doc.page_count
        self.n = n

        outer = ttk.Frame(self, padding=14)
        outer.pack(fill="both", expand=True)
        left = ttk.Frame(outer)
        left.grid(row=0, column=0, sticky="nsew")
        right = ttk.Frame(outer, padding=(14, 0, 0, 0))
        right.grid(row=0, column=1, sticky="n")
        self.tabs = ttk.Notebook(left)
        self.tabs.pack(fill="both", expand=True)
        self.tab_hf = ttk.Frame(self.tabs, padding=12)
        self.tab_wm = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(self.tab_hf, text="Header & footer")
        self.tabs.add(self.tab_wm, text="Watermark")
        self._build_hf(mode)
        self._build_wm()
        self.tabs.select(self.tab_wm if mode == "wm" else self.tab_hf)
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self._schedule())

        ttk.Label(right, text="Pratinjau", style="Section.TLabel").pack(anchor="w")
        self.preview = tk.Label(right, background=SUNKEN, width=300, height=380)
        self.preview.pack(pady=(4, 6))
        nav = ttk.Frame(right)
        nav.pack(anchor="w")
        ttk.Label(nav, text="Halaman").pack(side="left")
        self.preview_page = tk.IntVar(value=view.current_page + 1)
        sp = ttk.Spinbox(nav, from_=1, to=n, width=5, textvariable=self.preview_page, command=self._schedule)
        sp.pack(side="left", padx=6)
        sp.bind("<KeyRelease>", lambda e: self._schedule())
        ttk.Label(nav, text=f"dari {n}", style="Muted.TLabel").pack(side="left")

        self.error = ttk.Label(outer, style="Muted.TLabel", foreground="#8A1F11")
        self.error.grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        btns = ttk.Frame(outer)
        btns.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        self.remove_btn = ttk.Button(btns, text="Hapus yang sudah ada", command=self._remove)
        self.remove_btn.pack(side="left")
        Tooltip(self.remove_btn, "Hapus header/footer atau watermark yang dulu dipasang dengan PrimeDF")
        ttk.Button(btns, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="Terapkan", style="Accent.TButton", command=self._apply).pack(side="right", padx=6)
        self.bind("<Escape>", lambda e: self.destroy())
        self._schedule()
        place_dialog(self)
        self.grab_set()
        self.focus_set()

    # Isian

    def _pages_row(self, parent, row: int, prefix: str):
        scope = tk.StringVar(value="all")
        ranges = tk.StringVar(value="")
        frm = ttk.Frame(parent)
        frm.grid(row=row, column=0, columnspan=4, sticky="w", pady=(10, 0))
        ttk.Label(frm, text="Halaman").pack(side="left", padx=(0, 8))
        ttk.Radiobutton(frm, text="Semua", value="all", variable=scope, command=self._schedule).pack(side="left")
        ttk.Radiobutton(frm, text="Rentang", value="range", variable=scope, command=self._schedule).pack(side="left",
                                                                                                         padx=(8, 4))
        e = ttk.Entry(frm, textvariable=ranges, width=14)
        e.pack(side="left")
        e.bind("<FocusIn>", lambda ev: scope.set("range"))
        ttk.Label(frm, text="contoh 2-5, 8", style="Muted.TLabel").pack(side="left", padx=6)
        ranges.trace_add("write", lambda *a: self._schedule())
        setattr(self, prefix + "_scope", scope)
        setattr(self, prefix + "_ranges", ranges)

    def _pages(self, prefix: str) -> Optional[list]:
        if getattr(self, prefix + "_scope").get() == "all":
            return None
        text = getattr(self, prefix + "_ranges").get()
        pages = sorted({p for g in core.parse_ranges(text, self.n) for p in g})
        if not pages:
            raise ValueError("Tuliskan rentang halaman, misalnya 2-5.")
        return pages

    def _color_button(self, parent, var: tk.StringVar):
        swatch = tk.Label(parent, width=3, background=var.get(), relief="solid", borderwidth=1)

        def pick():
            _rgb, hexcolor = colorchooser.askcolor(var.get(), parent=self, title="Pilih warna")
            if hexcolor:
                var.set(hexcolor)
                swatch.configure(background=hexcolor)
                self._schedule()
        b = ttk.Button(parent, text="Warna…", command=pick)
        return swatch, b

    def _build_hf(self, mode: str):
        t = self.tab_hf
        presets = {"hf": {}, "number": {"bc": "Halaman {halaman} dari {jumlah}"}, "bates": {"br": "{bates}"}}
        self.slot_vars = {s: tk.StringVar(value=presets.get(mode, {}).get(s, "")) for s in M.SLOTS}
        for c, label in enumerate(("Kiri", "Tengah", "Kanan")):
            ttk.Label(t, text=label, style="Muted.TLabel").grid(row=0, column=c + 1, sticky="w")
        for r, (label, keys) in enumerate((("Atas", ("tl", "tc", "tr")), ("Bawah", ("bl", "bc", "br")))):
            ttk.Label(t, text=label).grid(row=r + 1, column=0, sticky="w", padx=(0, 8))
            for c, key in enumerate(keys):
                e = ttk.Entry(t, textvariable=self.slot_vars[key], width=22)
                e.grid(row=r + 1, column=c + 1, sticky="w", padx=(0, 6), pady=2)
                e.bind("<FocusIn>", lambda ev, w=e: setattr(self, "_last_entry", w))
                self.slot_vars[key].trace_add("write", lambda *a: self._schedule())
        tokens = ttk.Menubutton(t, text="Sisipkan kode")
        menu = tk.Menu(tokens, tearoff=0)
        for label, code in M.TOKENS:
            menu.add_command(label=f"{label}  {code}", command=lambda c=code: self._insert_token(c))
        tokens.configure(menu=menu)
        tokens.grid(row=3, column=1, sticky="w", pady=(6, 0))
        Tooltip(tokens, "Menyisipkan kode ke kotak yang terakhir diklik")
        ttk.Label(t, text="Kode diganti otomatis di setiap halaman.", style="Muted.TLabel").grid(
            row=3, column=2, columnspan=2, sticky="w", pady=(6, 0))

        style = ttk.Frame(t)
        style.grid(row=4, column=0, columnspan=4, sticky="w", pady=(12, 0))
        self.hf_font = tk.StringVar(value="Helvetica")
        self.hf_size = tk.StringVar(value="9")
        self.hf_color = tk.StringVar(value="#000000")
        ttk.Label(style, text="Huruf").pack(side="left")
        ttk.Combobox(style, textvariable=self.hf_font, values=list(M.FONTS), width=16, state="readonly").pack(
            side="left", padx=6)
        ttk.Label(style, text="Ukuran").pack(side="left", padx=(6, 0))
        ttk.Spinbox(style, from_=5, to=48, textvariable=self.hf_size, width=4, command=self._schedule).pack(
            side="left", padx=6)
        sw, b = self._color_button(style, self.hf_color)
        sw.pack(side="left", padx=(6, 4))
        b.pack(side="left")

        marg = ttk.Frame(t)
        marg.grid(row=5, column=0, columnspan=4, sticky="w", pady=(10, 0))
        self.m_top, self.m_bottom, self.m_side = tk.StringVar(value="12"), tk.StringVar(value="10"), tk.StringVar(value="15")
        for label, var in (("Jarak atas", self.m_top), ("bawah", self.m_bottom), ("samping", self.m_side)):
            ttk.Label(marg, text=label).pack(side="left", padx=(0, 4))
            ttk.Spinbox(marg, from_=0, to=80, textvariable=var, width=4, command=self._schedule).pack(side="left")
            ttk.Label(marg, text="mm", style="Muted.TLabel").pack(side="left", padx=(2, 10))

        num = ttk.Frame(t)
        num.grid(row=6, column=0, columnspan=4, sticky="w", pady=(10, 0))
        self.start = tk.StringVar(value="1")
        ttk.Label(num, text="Nomor halaman mulai dari").pack(side="left")
        ttk.Spinbox(num, from_=0, to=99999, textvariable=self.start, width=6, command=self._schedule).pack(
            side="left", padx=6)

        bates = ttk.Frame(t)
        bates.grid(row=7, column=0, columnspan=4, sticky="w", pady=(10, 0))
        self.b_prefix, self.b_start, self.b_digits = tk.StringVar(value="KPP-"), tk.StringVar(value="1"), tk.StringVar(value="6")
        ttk.Label(bates, text="Nomor Bates: awalan").pack(side="left")
        ttk.Entry(bates, textvariable=self.b_prefix, width=10).pack(side="left", padx=6)
        ttk.Label(bates, text="mulai").pack(side="left")
        ttk.Spinbox(bates, from_=0, to=9999999, textvariable=self.b_start, width=8, command=self._schedule).pack(
            side="left", padx=6)
        ttk.Label(bates, text="digit").pack(side="left")
        ttk.Spinbox(bates, from_=1, to=12, textvariable=self.b_digits, width=4, command=self._schedule).pack(
            side="left", padx=6)
        for var in (self.hf_font, self.hf_size, self.m_top, self.m_bottom, self.m_side, self.start, self.b_prefix,
                    self.b_start, self.b_digits):
            var.trace_add("write", lambda *a: self._schedule())
        self._pages_row(t, 8, "hf")

    def _build_wm(self):
        t = self.tab_wm
        self.wm_kind = tk.StringVar(value="text")
        self.wm_text = tk.StringVar(value="RAHASIA")
        self.wm_font = tk.StringVar(value="Helvetica tebal")
        self.wm_auto = tk.BooleanVar(value=True)
        self.wm_size = tk.StringVar(value="72")
        self.wm_color = tk.StringVar(value="#C00000")
        self.wm_opacity = tk.IntVar(value=25)
        self.wm_angle = tk.StringVar(value="45")
        self.wm_behind = tk.BooleanVar(value=False)
        self.wm_image = tk.StringVar(value="")
        self.wm_scale = tk.StringVar(value="50")
        row = ttk.Frame(t)
        row.grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(row, text="Teks", value="text", variable=self.wm_kind, command=self._schedule).pack(side="left")
        ttk.Entry(row, textvariable=self.wm_text, width=26).pack(side="left", padx=(6, 16))
        ttk.Radiobutton(row, text="Gambar", value="image", variable=self.wm_kind, command=self._schedule).pack(
            side="left")
        ttk.Button(row, text="Pilih gambar…", command=self._pick_image).pack(side="left", padx=6)
        self.wm_image_lbl = ttk.Label(t, text="", style="Muted.TLabel")
        self.wm_image_lbl.grid(row=1, column=0, sticky="w")

        st = ttk.Frame(t)
        st.grid(row=2, column=0, sticky="w", pady=(10, 0))
        ttk.Label(st, text="Huruf").pack(side="left")
        ttk.Combobox(st, textvariable=self.wm_font, values=list(M.FONTS), width=16, state="readonly").pack(
            side="left", padx=6)
        ttk.Checkbutton(st, text="Ukuran otomatis", variable=self.wm_auto, command=self._schedule).pack(
            side="left", padx=(6, 4))
        ttk.Spinbox(st, from_=8, to=300, textvariable=self.wm_size, width=5, command=self._schedule).pack(side="left")
        sw, b = self._color_button(st, self.wm_color)
        sw.pack(side="left", padx=(10, 4))
        b.pack(side="left")

        op = ttk.Frame(t)
        op.grid(row=3, column=0, sticky="w", pady=(10, 0))
        ttk.Label(op, text="Kepekatan").pack(side="left")
        ttk.Scale(op, from_=5, to=100, variable=self.wm_opacity, length=180,
                  command=lambda v: (self.op_lbl.configure(text=f"{float(v):.0f}%"), self._schedule())).pack(
            side="left", padx=6)
        self.op_lbl = ttk.Label(op, text="25%", width=5)
        self.op_lbl.pack(side="left")
        ttk.Label(op, text="Sudut").pack(side="left", padx=(12, 4))
        for a in ("0", "45", "90"):
            ttk.Radiobutton(op, text=f"{a}°", value=a, variable=self.wm_angle, command=self._schedule).pack(side="left")
        lay = ttk.Frame(t)
        lay.grid(row=4, column=0, sticky="w", pady=(10, 0))
        ttk.Radiobutton(lay, text="Di atas isi halaman", value=False, variable=self.wm_behind,
                        command=self._schedule).pack(side="left")
        ttk.Radiobutton(lay, text="Di belakang isi (tidak terlihat pada halaman scan)", value=True,
                        variable=self.wm_behind, command=self._schedule).pack(side="left", padx=(10, 0))
        sc = ttk.Frame(t)
        sc.grid(row=5, column=0, sticky="w", pady=(10, 0))
        ttk.Label(sc, text="Lebar gambar").pack(side="left")
        ttk.Spinbox(sc, from_=5, to=100, textvariable=self.wm_scale, width=4, command=self._schedule).pack(
            side="left", padx=6)
        ttk.Label(sc, text="% lebar halaman", style="Muted.TLabel").pack(side="left")
        for var in (self.wm_text, self.wm_font, self.wm_size, self.wm_scale):
            var.trace_add("write", lambda *a: self._schedule())
        self._pages_row(t, 6, "wm")

    def _insert_token(self, code: str):
        e = self._last_entry
        if e is None:
            self.slot_vars["bc"].set(self.slot_vars["bc"].get() + code)
            return
        e.insert("insert", code)
        e.focus_set()

    def _pick_image(self):
        path = filedialog.askopenfilename(parent=self, title="Gambar watermark", filetypes=IMAGE_TYPES)
        if path:
            self.wm_image.set(path)
            self.wm_kind.set("image")
            self.wm_image_lbl.configure(text=os.path.basename(path))
            self._schedule()

    # Spesifikasi

    def _num(self, var, lo, hi, name) -> float:
        try:
            v = float(var.get().replace(",", "."))
        except ValueError:
            raise ValueError(f"{name} harus berupa angka.") from None
        if not lo <= v <= hi:
            raise ValueError(f"{name} harus antara {lo:g} dan {hi:g}.")
        return v

    def _hf_spec(self) -> M.HFSpec:
        return M.HFSpec(texts={k: v.get() for k, v in self.slot_vars.items()}, font=M.FONTS[self.hf_font.get()],
                        size=self._num(self.hf_size, 5, 48, "Ukuran huruf"), color=self.hf_color.get(),
                        margin_top_mm=self._num(self.m_top, 0, 80, "Jarak atas"),
                        margin_bottom_mm=self._num(self.m_bottom, 0, 80, "Jarak bawah"),
                        margin_side_mm=self._num(self.m_side, 0, 80, "Jarak samping"),
                        start=int(self._num(self.start, 0, 99999, "Nomor mulai")),
                        bates_prefix=self.b_prefix.get(), bates_start=int(self._num(self.b_start, 0, 9999999, "Bates mulai")),
                        bates_digits=int(self._num(self.b_digits, 1, 12, "Digit Bates")), pages=self._pages("hf"))

    def _wm_spec(self) -> M.WMSpec:
        image = self.wm_image.get() if self.wm_kind.get() == "image" else None
        if self.wm_kind.get() == "image" and not image:
            raise ValueError("Pilih berkas gambar untuk watermark.")
        if self.wm_kind.get() == "text" and not self.wm_text.get().strip():
            raise ValueError("Tuliskan teks watermark.")
        return M.WMSpec(text=self.wm_text.get(), font=M.FONTS[self.wm_font.get()],
                        size=0 if self.wm_auto.get() else self._num(self.wm_size, 8, 300, "Ukuran"),
                        color=self.wm_color.get(), opacity=self.wm_opacity.get() / 100, angle=float(self.wm_angle.get()),
                        behind=bool(self.wm_behind.get()), image_path=image,
                        image_scale=self._num(self.wm_scale, 5, 100, "Lebar gambar") / 100, pages=self._pages("wm"))

    def _is_hf(self) -> bool:
        return str(self.tabs.select()) == str(self.tab_hf)

    # Pratinjau

    def _schedule(self, *_):
        if self._job is not None:
            self.after_cancel(self._job)
        self._job = self.after(250, self._render)

    def _render(self):
        self._job = None
        try:
            pno = min(max(1, int(self.preview_page.get())), self.n) - 1
        except (ValueError, tk.TclError):
            return
        try:
            hf = self._hf_spec() if self._is_hf() else None
            wm = None if self._is_hf() else self._wm_spec()
            self.error.configure(text="")
        except ValueError as ex:
            self.error.configure(text=str(ex))
            return
        b64 = M.preview_png(self.view.doc, pno, hf, wm, self.view.document.title, max_px=380)
        self._photo = tk.PhotoImage(data=b64)
        self.preview.configure(image=self._photo, width=self._photo.width(), height=self._photo.height())

    # Tindakan

    def _apply(self):
        try:
            spec = self._hf_spec() if self._is_hf() else self._wm_spec()
        except ValueError as ex:
            self.error.configure(text=str(ex))
            return
        doc = self.view.doc
        kinds = ("Header", "Footer") if self._is_hf() else ("Watermark",)
        replace_old = False
        if M.has_marks(doc, kinds):
            label = "header dan footer" if self._is_hf() else "watermark"
            ans = messagebox.askyesnocancel(core.APP_NAME, f"Dokumen ini sudah punya {label} dari PrimeDF.\n\n"
                                            f"Ya: ganti yang lama.\nTidak: tambahkan di atasnya.", parent=self)
            if ans is None:
                return
            replace_old = ans
        try:
            with self.view.document.op("Header & footer" if self._is_hf() else "Watermark"):
                if replace_old:
                    M.remove_marks(doc, kinds)
                if self._is_hf():
                    if not any(t.strip() for t in spec.texts.values()):
                        raise ValueError("Isi paling sedikit satu kotak header atau footer.")
                    n = M.apply_header_footer(doc, spec, self.view.document.title)
                else:
                    n = M.apply_watermark(doc, spec)
        except ValueError as ex:
            self.error.configure(text=str(ex))
            return
        except Exception as ex:  # noqa: BLE001
            self.app.report_error("Header, footer, atau watermark tidak bisa dipasang.", ex)
            return
        self.view.changed()
        self.app.set_status(("Header dan footer" if self._is_hf() else "Watermark") + f" dipasang di {n} halaman. "
                            "Bisa dihapus lagi lewat dialog yang sama.")
        self.destroy()

    def _remove(self):
        kinds = ("Header", "Footer") if self._is_hf() else ("Watermark",)
        label = "header dan footer" if self._is_hf() else "watermark"
        if not M.has_marks(self.view.doc, kinds):
            self.error.configure(text=f"Tidak ada {label} buatan PrimeDF di dokumen ini. "
                                      "Tanda dari aplikasi lain tidak bisa dihapus di sini.")
            return
        with self.view.document.op(f"Hapus {label}"):
            n = M.remove_marks(self.view.doc, kinds)
        self.view.changed()
        self.app.set_status(f"{n} {label} dihapus.")
        self._schedule()
