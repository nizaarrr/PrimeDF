"""Dialog konversi PDF ke Word, Excel, atau gambar."""
from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk

import core
from panels import PAPER, place_dialog

KINDS = {
    "word": ("Word (.docx)", "Paragraf, tabel, gambar, dan tautan disusun ulang agar bisa disunting."),
    "excel": ("Excel (.xlsx)", "Tabel diambil ke lembar kerja. Nominal dan tanggal menjadi angka, "
                               "NIK dan NPWP tetap teks utuh."),
    "image": ("Gambar (PNG atau JPG)", "Setiap halaman menjadi satu berkas gambar."),
}
DPI = (("96 dpi, untuk layar dan pesan", 96), ("150 dpi, standar", 150), ("300 dpi, untuk cetak", 300))


class ConvertDialog(tk.Toplevel):
    def __init__(self, parent, kind: str, n_pages: int, current: int, scan_pages: int):
        super().__init__(parent, background=PAPER)
        self.title("Konversi PDF")
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        self.n = n_pages
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)

        ttk.Label(frm, text="Ubah menjadi", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.kind = tk.StringVar(value=kind)
        for i, (key, (label, _)) in enumerate(KINDS.items()):
            ttk.Radiobutton(frm, text=label, value=key, variable=self.kind,
                            command=self._refresh).grid(row=1 + i, column=0, columnspan=3, sticky="w", pady=1)
        self.note = ttk.Label(frm, style="Muted.TLabel", wraplength=380, justify="left")
        self.note.grid(row=4, column=0, columnspan=3, sticky="w", pady=(4, 0))

        ttk.Label(frm, text="Halaman", style="Section.TLabel").grid(row=5, column=0, sticky="w", pady=(14, 0))
        self.scope = tk.StringVar(value="all")
        self.ranges = tk.StringVar(value=f"{current + 1}")
        self.current = current
        ttk.Radiobutton(frm, text=f"Semua halaman ({n_pages})", value="all",
                        variable=self.scope).grid(row=6, column=0, columnspan=3, sticky="w", pady=1)
        ttk.Radiobutton(frm, text=f"Halaman ini saja ({current + 1})", value="current",
                        variable=self.scope).grid(row=7, column=0, columnspan=3, sticky="w", pady=1)
        ttk.Radiobutton(frm, text="Rentang:", value="ranges", variable=self.scope).grid(row=8, column=0, sticky="w")
        entry = ttk.Entry(frm, textvariable=self.ranges, width=18)
        entry.grid(row=8, column=1, sticky="w")
        entry.bind("<FocusIn>", lambda e: self.scope.set("ranges"))
        ttk.Label(frm, text="contoh 1-3, 7", style="Muted.TLabel").grid(row=8, column=2, sticky="w", padx=6)

        self.options = ttk.Frame(frm)
        self.options.grid(row=9, column=0, columnspan=3, sticky="we", pady=(14, 0))
        self.fmt = tk.StringVar(value="png")
        self.dpi = tk.IntVar(value=150)
        self.combine = tk.BooleanVar(value=True)

        self.scan_note = None
        if scan_pages:
            self.scan_note = ttk.Label(frm, style="Muted.TLabel", wraplength=380, justify="left",
                                       text=f"{scan_pages} halaman tidak berisi teks (hasil scan). Untuk Word dan "
                                            "Excel, jalankan OCR dulu di tab Alat agar tulisannya ikut terbaca.")
            self.scan_note.grid(row=10, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.error = ttk.Label(frm, style="Muted.TLabel", foreground="#8A1F11")
        self.error.grid(row=11, column=0, columnspan=3, sticky="w")

        btns = ttk.Frame(frm)
        btns.grid(row=12, column=0, columnspan=3, sticky="e", pady=(14, 0))
        ttk.Button(btns, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="Lanjut, pilih lokasi simpan…", style="Accent.TButton",
                   command=self._ok).pack(side="right", padx=6)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._ok())
        self._refresh()
        place_dialog(self)
        self.grab_set()
        self.focus_set()
        self.wait_window()

    def _refresh(self):
        kind = self.kind.get()
        self.note.configure(text=KINDS[kind][1])
        for w in self.options.winfo_children():
            w.destroy()
        if kind == "image":
            ttk.Label(self.options, text="Format").grid(row=0, column=0, sticky="w")
            ttk.Radiobutton(self.options, text="PNG (tajam, untuk dokumen)", value="png",
                            variable=self.fmt).grid(row=0, column=1, sticky="w")
            ttk.Radiobutton(self.options, text="JPG (lebih kecil, untuk foto)", value="jpg",
                            variable=self.fmt).grid(row=1, column=1, sticky="w")
            ttk.Label(self.options, text="Resolusi").grid(row=2, column=0, sticky="w", pady=(6, 0))
            for i, (label, val) in enumerate(DPI):
                ttk.Radiobutton(self.options, text=label, value=val, variable=self.dpi).grid(
                    row=2 + i, column=1, sticky="w", pady=(6 if i == 0 else 0, 0))
            self.options.columnconfigure(0, minsize=80)
        elif kind == "excel":
            ttk.Checkbutton(self.options, text="Gabungkan semua tabel dalam satu lembar kerja",
                            variable=self.combine).grid(row=0, column=0, sticky="w")
            ttk.Label(self.options, style="Muted.TLabel", wraplength=380, justify="left",
                      text="Tabel yang bersambung ke halaman berikutnya disatukan tanpa judul kolom ganda. "
                           "Bila tidak dicentang, setiap halaman menjadi lembar kerja sendiri.").grid(
                row=1, column=0, sticky="w", pady=(2, 0))

    def _ok(self):
        scope = self.scope.get()
        if scope == "all":
            pages = list(range(self.n))
        elif scope == "current":
            pages = [self.current]
        else:
            try:
                pages = [p for group in core.parse_ranges(self.ranges.get(), self.n) for p in group]
            except ValueError as ex:
                self.error.configure(text=str(ex))
                return
        if not pages:
            self.error.configure(text="Pilih paling sedikit satu halaman.")
            return
        self.result = {"kind": self.kind.get(), "pages": sorted(dict.fromkeys(pages)), "fmt": self.fmt.get(),
                       "dpi": int(self.dpi.get()), "combine": bool(self.combine.get())}
        self.destroy()


def open_external(path: str) -> None:
    """Buka berkas atau folder dengan aplikasi bawaan komputer (Word, Excel, penampil foto, Explorer)."""
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
