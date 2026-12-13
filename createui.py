"""Dialog Buat PDF: susun gambar, dokumen Office, dan PDF menjadi satu berkas."""
from __future__ import annotations

import os
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, ttk

import create as C
from panels import INK, PAPER, SURFACE, UI_FONT, place_dialog

FILE_TYPES = [("Semua yang didukung", "*.pdf *.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp *.doc *.docx *.rtf "
                                      "*.odt *.xls *.xlsx *.xlsm *.ods *.csv *.ppt *.pptx *.odp"),
              ("Gambar", "*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp"),
              ("Word, Excel, PowerPoint", "*.doc *.docx *.rtf *.odt *.xls *.xlsx *.xlsm *.ods *.csv *.ppt *.pptx *.odp"),
              ("PDF", "*.pdf")]
KIND_LABEL = {"image": "gambar", "pdf": "PDF", "office": "Office", "other": "?"}
SIZES = (("A4", "a4"), ("F4 (folio)", "f4"), ("Sesuai ukuran gambar", "fit"))


class CreatePdfDialog(tk.Toplevel):
    def __init__(self, parent, initial: list | None = None):
        super().__init__(parent, background=PAPER)
        self.title("Buat PDF dari berkas")
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        self.paths: list[str] = []
        self._temps: list[str] = []
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text="Berkas yang digabung, sesuai urutan", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w")
        self.box = tk.Listbox(frm, width=62, height=11, activestyle="none", background=SURFACE, foreground=INK,
                              selectbackground="#BAED91", selectforeground=INK, font=(UI_FONT, 10),
                              exportselection=False, highlightthickness=1)
        self.box.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        side = ttk.Frame(frm, padding=(10, 4, 0, 0))
        side.grid(row=1, column=1, sticky="n")
        ttk.Button(side, text="Tambah berkas…", command=self._add).pack(fill="x")
        paste = ttk.Button(side, text="Tempel gambar", command=self._paste)
        paste.pack(fill="x", pady=(4, 12))
        if not sys.platform.startswith(("win", "darwin")):
            paste.state(["disabled"])
        ttk.Button(side, text="Naikkan", command=lambda: self._move(-1)).pack(fill="x")
        ttk.Button(side, text="Turunkan", command=lambda: self._move(1)).pack(fill="x", pady=4)
        ttk.Button(side, text="Keluarkan", command=self._remove).pack(fill="x")
        self.box.bind("<Delete>", lambda e: self._remove())

        opt = ttk.Frame(frm)
        opt.grid(row=2, column=0, columnspan=2, sticky="w", pady=(12, 0))
        ttk.Label(opt, text="Ukuran halaman untuk gambar").grid(row=0, column=0, sticky="w")
        self.size = tk.StringVar(value="a4")
        for i, (label, key) in enumerate(SIZES):
            ttk.Radiobutton(opt, text=label, value=key, variable=self.size).grid(row=0, column=1 + i, sticky="w",
                                                                                padx=(8, 0))
        self.margin = tk.BooleanVar(value=True)
        self.shrink = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="Beri tepi 1 cm di sekeliling gambar", variable=self.margin).grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Checkbutton(opt, text="Kecilkan foto yang sangat besar agar berkas tidak membengkak",
                        variable=self.shrink).grid(row=2, column=0, columnspan=4, sticky="w")
        ttk.Label(frm, style="Muted.TLabel", wraplength=520, justify="left",
                  text="Dokumen Word, Excel, dan PowerPoint diubah memakai Microsoft Office yang terpasang di "
                       "komputer ini, atau LibreOffice bila Office tidak ada. Foto dari ponsel diputar otomatis "
                       "sesuai orientasinya.").grid(row=3, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.error = ttk.Label(frm, style="Muted.TLabel", foreground="#8A1F11")
        self.error.grid(row=4, column=0, columnspan=2, sticky="w")
        b = ttk.Frame(frm)
        b.grid(row=5, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(b, text="Batal", command=self._cancel).pack(side="right")
        ttk.Button(b, text="Buat PDF…", style="Accent.TButton", command=self._ok).pack(side="right", padx=6)
        self.bind("<Escape>", lambda e: self._cancel())
        for p in initial or []:
            self._append(p)
        place_dialog(self)
        self.grab_set()
        self.focus_set()
        self.wait_window()

    def _append(self, path: str):
        kind = C.kind_of(path)
        if kind == "other":
            self.error.configure(text=f"Jenis berkas tidak didukung: {os.path.basename(path)}")
            return
        self.paths.append(path)
        self.box.insert("end", f"{os.path.basename(path)}    ({KIND_LABEL[kind]})")

    def _add(self):
        for p in filedialog.askopenfilenames(parent=self, title="Pilih berkas", filetypes=FILE_TYPES):
            self._append(p)

    def _paste(self):
        try:
            from PIL import ImageGrab
            img = ImageGrab.grabclipboard()
        except Exception:  # noqa: BLE001
            img = None
        if isinstance(img, list):
            for p in img:
                self._append(p)
            return
        if img is None:
            self.error.configure(text="Clipboard tidak berisi gambar. Salin gambar atau tangkapan layar dulu.")
            return
        fd, path = tempfile.mkstemp(prefix="primedf_tempel_", suffix=".png")
        os.close(fd)
        img.save(path)
        self._temps.append(path)
        self._append(path)
        self.box.delete("end")
        self.box.insert("end", f"Gambar dari clipboard {len(self._temps)}    (gambar)")

    def _move(self, step: int):
        sel = self.box.curselection()
        if not sel:
            return
        i = sel[0]
        j = i + step
        if not 0 <= j < len(self.paths):
            return
        self.paths[i], self.paths[j] = self.paths[j], self.paths[i]
        a, b = self.box.get(i), self.box.get(j)
        self.box.delete(i)
        self.box.insert(i, b)
        self.box.delete(j)
        self.box.insert(j, a)
        self.box.selection_clear(0, "end")
        self.box.selection_set(j)

    def _remove(self):
        sel = self.box.curselection()
        if sel:
            i = sel[0]
            self.box.delete(i)
            del self.paths[i]

    def _ok(self):
        if not self.paths:
            self.error.configure(text="Tambahkan paling sedikit satu berkas.")
            return
        self.result = {"paths": list(self.paths), "size": self.size.get(), "margin": 10 if self.margin.get() else 0,
                       "shrink": bool(self.shrink.get()), "temps": list(self._temps)}
        self.destroy()

    def _cancel(self):
        for p in self._temps:
            try:
                os.remove(p)
            except OSError:
                pass
        self.destroy()
