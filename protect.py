"""Dialog Password & izin: password untuk membuka berkas, password pemilik, dan izin
mencetak, menyalin, mengubah, berkomentar, mengisi formulir, serta menyusun halaman."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import pymupdf

from panels import PAPER, place_dialog

CHOICES = (
    ("print", pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_PRINT_HQ, "Mencetak"),
    ("copy", pymupdf.PDF_PERM_COPY, "Menyalin teks dan gambar"),
    ("modify", pymupdf.PDF_PERM_MODIFY, "Mengubah isi halaman"),
    ("annotate", pymupdf.PDF_PERM_ANNOTATE, "Menambah komentar, stabilo, dan stempel"),
    ("form", pymupdf.PDF_PERM_FORM, "Mengisi formulir"),
    ("assemble", pymupdf.PDF_PERM_ASSEMBLE, "Menyusun, menyisipkan, dan menghapus halaman"),
)


def permission_bits(allowed: dict) -> int:
    bits = pymupdf.PDF_PERM_ACCESSIBILITY  # pembaca layar untuk tunanetra selalu diizinkan
    for key, bit, _label in CHOICES:
        if allowed.get(key):
            bits |= bit
    return bits


class ProtectDialog(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent, background=PAPER)
        self.title("Password & izin")
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        self.open_pw, self.open_pw2 = tk.StringVar(), tk.StringVar()
        self.owner_pw, self.owner_pw2 = tk.StringVar(), tk.StringVar()
        self.allow = {key: tk.BooleanVar(value=True) for key, _b, _l in CHOICES}

        ttk.Label(frm, text="Password untuk membuka berkas", style="Section.TLabel").grid(row=0, column=0,
                                                                                         columnspan=2, sticky="w")
        ttk.Label(frm, text="Kosongkan bila berkas boleh dibuka siapa saja tetapi izinnya dibatasi.",
                  style="Muted.TLabel").grid(row=1, column=0, columnspan=2, sticky="w")
        for r, (label, var) in enumerate((("Password", self.open_pw), ("Ketik ulang", self.open_pw2))):
            ttk.Label(frm, text=label).grid(row=2 + r, column=0, sticky="w", pady=2)
            ttk.Entry(frm, textvariable=var, show="*", width=28).grid(row=2 + r, column=1, sticky="w", pady=2)

        ttk.Label(frm, text="Izin", style="Section.TLabel").grid(row=4, column=0, columnspan=2, sticky="w",
                                                                 pady=(14, 0))
        ttk.Label(frm, text="Hilangkan centang untuk melarang. Larangan butuh password pemilik.",
                  style="Muted.TLabel").grid(row=5, column=0, columnspan=2, sticky="w")
        for i, (key, _bit, label) in enumerate(CHOICES):
            ttk.Checkbutton(frm, text=label, variable=self.allow[key], command=self._sync).grid(
                row=6 + i, column=0, columnspan=2, sticky="w")
        base = 6 + len(CHOICES)
        ttk.Label(frm, text="Password pemilik", style="Section.TLabel").grid(row=base, column=0, columnspan=2,
                                                                            sticky="w", pady=(14, 0))
        ttk.Label(frm, text="Dipakai untuk mengubah izin nanti. Harus berbeda dari password pembuka.",
                  style="Muted.TLabel").grid(row=base + 1, column=0, columnspan=2, sticky="w")
        self.owner_entries = []
        for r, (label, var) in enumerate((("Password", self.owner_pw), ("Ketik ulang", self.owner_pw2))):
            ttk.Label(frm, text=label).grid(row=base + 2 + r, column=0, sticky="w", pady=2)
            e = ttk.Entry(frm, textvariable=var, show="*", width=28)
            e.grid(row=base + 2 + r, column=1, sticky="w", pady=2)
            self.owner_entries.append(e)
        ttk.Label(frm, style="Muted.TLabel", wraplength=420, justify="left",
                  text="Berkas dienkripsi AES-256. Izin dipatuhi oleh aplikasi PDF yang mengikuti standar, "
                       "termasuk PrimeDF, Adobe Acrobat, dan Nitro. Izin bukan pengaman mutlak, jadi data yang "
                       "benar-benar rahasia tetap perlu password pembuka.").grid(
            row=base + 4, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self.error = ttk.Label(frm, style="Muted.TLabel", foreground="#8A1F11", wraplength=420)
        self.error.grid(row=base + 5, column=0, columnspan=2, sticky="w")
        b = ttk.Frame(frm)
        b.grid(row=base + 6, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(b, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(b, text="Simpan salinan terkunci…", style="Accent.TButton", command=self._ok).pack(
            side="right", padx=6)
        self.bind("<Escape>", lambda e: self.destroy())
        self._sync()
        place_dialog(self)
        self.grab_set()
        self.focus_set()
        self.wait_window()

    def _restricted(self) -> bool:
        return not all(v.get() for v in self.allow.values())

    def _sync(self):
        for e in self.owner_entries:
            e.state(["!disabled"] if self._restricted() else ["disabled"])

    def _ok(self):
        user, owner = self.open_pw.get(), self.owner_pw.get()
        if user != self.open_pw2.get():
            self.error.configure(text="Kedua password pembuka tidak sama.")
            return
        if self._restricted():
            if not owner:
                self.error.configure(text="Larangan izin membutuhkan password pemilik.")
                return
            if owner != self.owner_pw2.get():
                self.error.configure(text="Kedua password pemilik tidak sama.")
                return
            if owner == user:
                self.error.configure(text="Password pemilik harus berbeda dari password pembuka. Bila sama, "
                                          "siapa pun yang bisa membuka berkas juga bisa mencabut larangan.")
                return
        elif not user:
            self.error.configure(text="Isi password pembuka, atau larang paling sedikit satu izin.")
            return
        self.result = {"user_pw": user or None, "owner_pw": (owner if self._restricted() else None) or None,
                       "permissions": permission_bits({k: v.get() for k, v in self.allow.items()})}
        self.destroy()
