"""Jendela tanda tangan digital (ID digital, menandatangani, memeriksa) dan perbandingan dokumen."""
from __future__ import annotations

import json
import os
from typing import Optional

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import core
import signing as S
from panels import EDGE, HEADING, INK, PAPER, PDF_TYPES, SURFACE, UI_FONT, log_dir, place_dialog

OK_FG = HEADING        # 7,2:1 di atas latar
WARN_FG = "#8A4600"    # 6,7:1
BAD_FG = "#A3281C"     # 6,9:1
ERR_FG = "#8A1F11"
IMAGE_TYPES = [("Gambar", "*.png *.jpg *.jpeg *.bmp"), ("Semua berkas", "*.*")]
CERT_TYPES = [("Sertifikat", "*.cer"), ("Semua berkas", "*.*")]
PFX_TYPES = [("ID digital", "*.pfx *.p12"), ("Semua berkas", "*.*")]
SETTINGS = "tanda_tangan.json"


def load_prefs() -> dict:
    try:
        with open(os.path.join(log_dir(), SETTINGS), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(prefs: dict) -> None:
    try:
        with open(os.path.join(log_dir(), SETTINGS), "w", encoding="utf-8") as f:
            json.dump(prefs, f, ensure_ascii=False)
    except OSError:
        pass


class _Dialog(tk.Toplevel):
    def __init__(self, parent, title: str):
        super().__init__(parent, background=PAPER)
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        self.frm = ttk.Frame(self, padding=16)
        self.frm.pack(fill="both", expand=True)
        self.error = None
        self.bind("<Escape>", lambda e: self.destroy())

    def _error_label(self, row: int, span: int = 3):
        self.error = ttk.Label(self.frm, style="Muted.TLabel", foreground=ERR_FG, wraplength=460, justify="left")
        self.error.grid(row=row, column=0, columnspan=span, sticky="w", pady=(6, 0))

    def fail(self, text: str):
        self.error.configure(text=text)

    def _buttons(self, row: int, ok_text: str, span: int = 3):
        b = ttk.Frame(self.frm)
        b.grid(row=row, column=0, columnspan=span, sticky="e", pady=(12, 0))
        ttk.Button(b, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(b, text=ok_text, style="Accent.TButton", command=self._ok).pack(side="right", padx=6)

    def run(self, focus=None):
        place_dialog(self)
        self.grab_set()
        (focus or self).focus_set()
        self.wait_window()
        return self.result

    def _ok(self):
        raise NotImplementedError


class NewIdDialog(_Dialog):
    def __init__(self, parent):
        super().__init__(parent, "Buat ID digital")
        f = self.frm
        self.vars = {k: tk.StringVar() for k in ("name", "email", "org", "pw", "pw2")}
        ttk.Label(f, text="Data ini tertulis di sertifikat dan terlihat oleh penerima dokumen.",
                  style="Muted.TLabel").grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        rows = (("name", "Nama lengkap", ""), ("email", "Surel (opsional)", ""), ("org", "Instansi (opsional)", ""),
                ("pw", "Password ID", "*"), ("pw2", "Ketik ulang password", "*"))
        first = None
        for i, (key, label, show) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=1 + i, column=0, sticky="w", pady=3)
            e = ttk.Entry(f, textvariable=self.vars[key], width=34, show=show)
            e.grid(row=1 + i, column=1, sticky="w", padx=(10, 0), pady=3)
            first = first or e
        ttk.Label(f, style="Muted.TLabel", wraplength=460, justify="left",
                  text="Password melindungi kunci tanda tangan Anda. PrimeDF tidak menyimpannya dan tidak bisa "
                       "memulihkannya bila lupa. ID ini berlaku lima tahun dan dibuat sendiri, sehingga penerima "
                       "perlu memercayainya lebih dulu, misalnya dengan menerima berkas sertifikat dari Anda.").grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self._error_label(8, 2)
        self._buttons(9, "Buat ID", 2)
        self.bind("<Return>", lambda e: self._ok())
        self.run(first)

    def _ok(self):
        v = {k: x.get() for k, x in self.vars.items()}
        if not v["name"].strip():
            return self.fail("Nama wajib diisi.")
        if v["email"].strip() and ("@" not in v["email"] or " " in v["email"].strip()):
            return self.fail("Alamat surel belum benar.")
        if len(v["pw"]) < 6:
            return self.fail("Password minimal 6 karakter.")
        if v["pw"] != v["pw2"]:
            return self.fail("Kedua password tidak sama.")
        try:
            self.result = S.create_id(v["name"], v["email"], v["org"], v["pw"])
        except Exception as ex:  # noqa: BLE001
            return self.fail(f"ID digital tidak bisa dibuat: {ex}")
        self.destroy()


def import_id(parent) -> Optional[S.DigitalId]:
    from tkinter import simpledialog
    path = filedialog.askopenfilename(parent=parent, title="Pilih berkas ID digital (PFX/P12)", filetypes=PFX_TYPES)
    if not path:
        return None
    pw = simpledialog.askstring(core.APP_NAME, "Password berkas ID digital:", show="*", parent=parent)
    if pw is None:
        return None
    try:
        return S.import_id(path, pw)
    except Exception as ex:  # noqa: BLE001
        messagebox.showerror(core.APP_NAME, str(ex), parent=parent)
        return None


class IdManager(_Dialog):
    """Daftar ID digital: buat, impor, bagikan sertifikat, dan keluarkan dari daftar."""

    def __init__(self, parent):
        super().__init__(parent, "ID digital")
        self.resizable(True, False)
        f = self.frm
        ttk.Label(f, text="ID digital yang bisa dipakai untuk menandatangani:").grid(row=0, column=0, columnspan=2,
                                                                                    sticky="w")
        self.lst = tk.Listbox(f, height=6, width=62, activestyle="none", background=SURFACE, foreground=INK,
                              highlightthickness=1, highlightbackground=EDGE, font=(UI_FONT, 10),
                              selectbackground="#BAED91", selectforeground=INK, exportselection=False)
        self.lst.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        self.lst.bind("<<ListboxSelect>>", lambda e: self._show())
        side = ttk.Frame(f)
        side.grid(row=1, column=1, sticky="n", padx=(10, 0), pady=(6, 0))
        for text, cmd in (("Buat ID baru…", self._new), ("Impor PFX/P12…", self._import),
                          ("Simpan sertifikat…", self._export), ("Keluarkan dari daftar", self._forget)):
            ttk.Button(side, text=text, command=cmd).pack(fill="x", pady=2)
        self.info = ttk.Label(f, style="Muted.TLabel", wraplength=520, justify="left")
        self.info.grid(row=2, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(f, style="Muted.TLabel", wraplength=520, justify="left",
                  text="ID buatan PrimeDF cocok untuk penandatanganan di lingkungan sendiri. Untuk tanda tangan "
                       "elektronik tersertifikasi, gunakan sertifikat dari Penyelenggara Sertifikasi Elektronik "
                       "(PSrE) bila PSrE Anda menyediakannya dalam bentuk berkas PFX/P12. \"Simpan sertifikat\" "
                       "membuat berkas .cer berisi bagian publik ID, tanpa kunci, untuk dibagikan kepada penerima "
                       "agar mereka bisa memercayai tanda tangan Anda.").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        b = ttk.Frame(f)
        b.grid(row=4, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(b, text="Tutup", command=self.destroy).pack(side="right")
        self._fill()
        self.run(self.lst)

    def _fill(self, select: int = 0):
        self.ids = S.list_ids()
        self.lst.delete(0, "end")
        for d in self.ids:
            self.lst.insert("end", d.label)
        if not self.ids:
            self.info.configure(text="Belum ada ID digital. Buat ID baru atau impor berkas PFX/P12.")
            return
        self.lst.selection_set(min(select, len(self.ids) - 1))
        self._show()

    def _current(self) -> Optional[S.DigitalId]:
        sel = self.lst.curselection()
        return self.ids[sel[0]] if sel else None

    def _show(self):
        d = self._current()
        if d is None:
            return
        kind = "dibuat sendiri" if d.self_signed else f"diterbitkan oleh {d.issuer}"
        self.info.configure(text=f"{d.name}{', ' + d.org if d.org else ''}. Sertifikat {kind}, berlaku sampai "
                                 f"{d.not_after}. Berkas: {d.path}")

    def _new(self):
        if NewIdDialog(self).result:
            self._fill()

    def _import(self):
        if import_id(self):
            self._fill()

    def _export(self):
        d = self._current()
        if d is None:
            return
        path = filedialog.asksaveasfilename(parent=self, title="Simpan sertifikat", defaultextension=".cer",
                                            filetypes=CERT_TYPES, initialfile=f"{S._safe_name(d.name)}.cer")
        if path:
            S.export_certificate(d.cert_pem, path)
            self.info.configure(text=f"Sertifikat tersimpan: {path}")

    def _forget(self):
        d = self._current()
        if d is None:
            return
        what = ("ID ini dan kuncinya akan dihapus dari komputer ini. Dokumen yang sudah ditandatangani tetap sah, "
                "tetapi Anda tidak bisa menandatangani lagi dengan ID ini.") if d.made_here else \
            "ID ini hanya dikeluarkan dari daftar. Berkas PFX/P12 Anda tidak dihapus."
        if messagebox.askyesno(core.APP_NAME, f"Keluarkan {d.name}?\n\n{what}", parent=self):
            S.forget_id(d)
            self._fill()


class SignDialog(_Dialog):
    def __init__(self, parent, has_box: bool):
        super().__init__(parent, "Tanda tangan digital")
        f = self.frm
        prefs = load_prefs()
        self.id_var = tk.StringVar()
        self.pw = tk.StringVar()
        self.reason = tk.StringVar(value=prefs.get("reason", S.REASONS[0]))
        self.location = tk.StringVar(value=prefs.get("location", ""))
        self.image = tk.StringVar(value=prefs.get("image", "") if os.path.exists(prefs.get("image", "")) else "")
        self.visible = tk.BooleanVar(value=True)
        self.last_id = prefs.get("id", "")

        ttk.Label(f, text="ID digital").grid(row=0, column=0, sticky="w", pady=3)
        self.id_box = ttk.Combobox(f, textvariable=self.id_var, state="readonly", width=44)
        self.id_box.grid(row=0, column=1, sticky="w", padx=(10, 0))
        side = ttk.Frame(f)
        side.grid(row=1, column=1, sticky="w", padx=(10, 0))
        ttk.Button(side, text="Buat ID baru…", command=self._new).pack(side="left")
        ttk.Button(side, text="Impor PFX/P12…", command=self._import).pack(side="left", padx=6)
        ttk.Label(f, text="Password ID").grid(row=2, column=0, sticky="w", pady=3)
        self.pw_entry = ttk.Entry(f, textvariable=self.pw, show="*", width=30)
        self.pw_entry.grid(row=2, column=1, sticky="w", padx=(10, 0))
        ttk.Label(f, text="Alasan").grid(row=3, column=0, sticky="w", pady=3)
        ttk.Combobox(f, textvariable=self.reason, values=S.REASONS, width=44).grid(row=3, column=1, sticky="w",
                                                                                    padx=(10, 0))
        ttk.Label(f, text="Lokasi (opsional)").grid(row=4, column=0, sticky="w", pady=3)
        ttk.Entry(f, textvariable=self.location, width=30).grid(row=4, column=1, sticky="w", padx=(10, 0))
        ttk.Checkbutton(f, text="Tampilkan tanda tangan di halaman" + ("" if has_box else " (pojok kanan bawah)"),
                        variable=self.visible, command=self._sync).grid(row=5, column=0, columnspan=2, sticky="w",
                                                                         pady=(8, 2))
        ttk.Label(f, text="Gambar tanda tangan").grid(row=6, column=0, sticky="w", pady=3)
        img = ttk.Frame(f)
        img.grid(row=6, column=1, sticky="w", padx=(10, 0))
        self.img_entry = ttk.Entry(img, textvariable=self.image, width=30)
        self.img_entry.pack(side="left")
        self.img_btn = ttk.Button(img, text="Pilih…", command=self._pick_image)
        self.img_btn.pack(side="left", padx=6)
        ttk.Label(f, style="Muted.TLabel", wraplength=470, justify="left",
                  text="Gambar bersifat opsional, misalnya hasil scan tanda tangan basah. Hasilnya disimpan sebagai "
                       "berkas baru; berkas asli tidak berubah. Sesudah ditandatangani, perubahan apa pun pada isi "
                       "dokumen membuat tanda tangan ini tidak sah. Waktu tanda tangan diambil dari jam komputer ini, "
                       "bukan dari server stempel waktu, karena PrimeDF bekerja tanpa internet.").grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(10, 0))
        self._error_label(8, 2)
        self._buttons(9, "Tandatangani…", 2)
        self.bind("<Return>", lambda e: self._ok())
        self._fill()
        self._sync()
        self.run(self.pw_entry if self.ids else self.id_box)

    def _fill(self, prefer: Optional[str] = None):
        self.ids = S.list_ids()
        labels = [d.label for d in self.ids]
        self.id_box.configure(values=labels)
        want = prefer or self.last_id
        pick = next((d for d in self.ids if d.path == want), self.ids[0] if self.ids else None)
        self.id_var.set(pick.label if pick else "")
        if not self.ids:
            self.fail("Belum ada ID digital. Buat ID baru atau impor berkas PFX/P12 dari PSrE.")

    def _sync(self):
        state = ["!disabled"] if self.visible.get() else ["disabled"]
        self.img_entry.state(state)
        self.img_btn.state(state)

    def _new(self):
        d = NewIdDialog(self).result
        if d:
            self.error.configure(text="")
            self._fill(d.path)
            self.pw_entry.focus_set()

    def _import(self):
        d = import_id(self)
        if d:
            self.error.configure(text="")
            self._fill(d.path)
            self.pw_entry.focus_set()

    def _pick_image(self):
        path = filedialog.askopenfilename(parent=self, title="Pilih gambar tanda tangan", filetypes=IMAGE_TYPES)
        if path:
            self.image.set(path)

    def _ok(self):
        d = next((x for x in self.ids if x.label == self.id_var.get()), None)
        if d is None:
            return self.fail("Pilih ID digital dulu.")
        image = self.image.get().strip() if self.visible.get() else ""
        if image and not os.path.exists(image):
            return self.fail("Berkas gambar tanda tangan tidak ditemukan.")
        try:
            signer = S.load_signer(d, self.pw.get())
        except Exception as ex:  # noqa: BLE001
            return self.fail(str(ex))
        save_prefs({"id": d.path, "reason": self.reason.get().strip(), "location": self.location.get().strip(),
                    "image": self.image.get().strip()})
        self.result = {"id": d, "signer": signer, "reason": self.reason.get().strip(),
                       "location": self.location.get().strip(), "image": image, "visible": self.visible.get()}
        self.destroy()


class VerifyDialog(_Dialog):
    """Daftar tanda tangan di kiri, rincian tanda tangan terpilih di kanan."""

    def __init__(self, parent, statuses: list, note: str, go_to, focus: Optional[str] = None):
        super().__init__(parent, "Tanda tangan digital")
        self.statuses, self.go_to = statuses, go_to
        f = self.frm
        if note:
            ttk.Label(f, text=note, style="Muted.TLabel", wraplength=640, justify="left").grid(
                row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.lst = tk.Listbox(f, height=10, width=30, activestyle="none", background=SURFACE, foreground=INK,
                              highlightthickness=1, highlightbackground=EDGE, font=(UI_FONT, 10),
                              selectbackground="#BAED91", selectforeground=INK, exportselection=False)
        self.lst.grid(row=1, column=0, sticky="ns")
        for st in statuses:
            self.lst.insert("end", f"{st.signer or st.field}  ·  {st.headline}")
        self.lst.bind("<<ListboxSelect>>", lambda e: self._show())
        right = ttk.Frame(f, padding=(14, 0, 0, 0))
        right.grid(row=1, column=1, sticky="nw")
        self.head = ttk.Label(right, font=(UI_FONT, 12, "bold"))
        self.head.pack(anchor="w")
        self.body = ttk.Label(right, wraplength=420, justify="left")
        self.body.pack(anchor="w", pady=(4, 0))
        btns = ttk.Frame(right)
        btns.pack(anchor="w", pady=(10, 0))
        self.go_btn = ttk.Button(btns, text="Lihat di halaman", command=self._go)
        self.go_btn.pack(side="left")
        self.trust_btn = ttk.Button(btns, text="Percayai sertifikat ini…", command=self._trust)
        self.trust_btn.pack(side="left", padx=6)
        self.save_btn = ttk.Button(btns, text="Simpan sertifikat…", command=self._save_cert)
        self.save_btn.pack(side="left")
        b = ttk.Frame(f)
        b.grid(row=2, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(b, text="Tutup", command=self.destroy).pack(side="right")
        idx = next((i for i, st in enumerate(statuses) if st.field == focus), 0)
        if statuses:
            self.lst.selection_set(idx)
            self._show()
        self.run(self.lst)

    def _current(self):
        sel = self.lst.curselection()
        return self.statuses[sel[0]] if sel else None

    def _show(self):
        st = self._current()
        if st is None:
            return
        color = {"sah": OK_FG, "belum_dipercaya": WARN_FG, "rusak": BAD_FG}[st.level]
        self.head.configure(text=st.headline, foreground=color)
        lines = []
        if st.error and not st.signer:
            lines.append(f"Tanda tangan ini tidak bisa dibaca: {st.error}")
        else:
            who = st.signer + (f" <{st.email}>" if st.email else "") + (f", {st.org}" if st.org else "")
            lines.append(f"Penanda tangan: {who}")
            if st.issuer:
                lines.append("Penerbit sertifikat: " + ("dibuat sendiri oleh penanda tangan"
                                                        if st.issuer == st.signer else st.issuer))
            if st.when:
                local = st.when.astimezone()
                lines.append(f"Waktu menurut komputer penanda tangan: {local:%d-%m-%Y %H:%M} {S.zone_label(local)}")
            if st.reason:
                lines.append(f"Alasan: {st.reason}")
            if st.location:
                lines.append(f"Lokasi: {st.location}")
            lines.append("")
            lines.append(S.describe_changes(st))
            lines.append(S.describe_trust(st))
            if st.expired:
                lines.append("Sertifikat sudah kedaluwarsa pada waktu penandatanganan.")
            lines.append("Status pencabutan sertifikat tidak diperiksa karena PrimeDF bekerja tanpa internet.")
        self.body.configure(text="\n".join(lines))
        self.go_btn.state(["!disabled"] if st.pno >= 0 else ["disabled"])
        self.trust_btn.state(["!disabled"] if st.cert is not None and not st.trusted else ["disabled"])
        self.save_btn.state(["!disabled"] if st.cert_pem else ["disabled"])

    def _go(self):
        st = self._current()
        if st and st.pno >= 0:
            self.go_to(st.pno)

    def _trust(self):
        st = self._current()
        if st is None or st.cert is None:
            return
        sha = st.cert.sha256.hex().upper()
        finger = " ".join(sha[i:i + 4] for i in range(0, 32, 4))
        if not messagebox.askyesno(core.APP_NAME,
                                   f"Percayai sertifikat milik {st.signer}?\n\nSidik jari (SHA-256, awal): {finger}\n\n"
                                   "Cocokkan sidik jari ini langsung dengan penanda tangan, misalnya lewat telepon. "
                                   "Sesudah dipercaya, semua tanda tangan dengan sertifikat ini dianggap sah di "
                                   "komputer ini.", parent=self):
            return
        S.trust_certificate(st.cert)
        st.trusted = st.own = True
        self.lst.delete(0, "end")
        for x in self.statuses:
            if x.cert is not None and x.cert.sha256 == st.cert.sha256:
                x.trusted = x.own = True
            self.lst.insert("end", f"{x.signer or x.field}  ·  {x.headline}")
        self.lst.selection_set(self.statuses.index(st))
        self._show()

    def _save_cert(self):
        st = self._current()
        if st is None or not st.cert_pem:
            return
        path = filedialog.asksaveasfilename(parent=self, title="Simpan sertifikat", defaultextension=".cer",
                                            filetypes=CERT_TYPES, initialfile=f"{S._safe_name(st.signer)}.cer")
        if path:
            S.export_certificate(st.cert_pem, path)


class CompareDialog(_Dialog):
    def __init__(self, parent, title: str):
        super().__init__(parent, "Bandingkan dokumen")
        f = self.frm
        self.other = tk.StringVar()
        self.role = tk.StringVar(value="lama")
        self.ignore_case = tk.BooleanVar(value=False)
        ttk.Label(f, text=f"Dokumen ini: {title}").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text="Dokumen ini adalah versi").grid(row=1, column=0, sticky="w", pady=(8, 2))
        ttk.Radiobutton(f, text="lama", value="lama", variable=self.role).grid(row=1, column=1, sticky="w",
                                                                              pady=(8, 2))
        ttk.Radiobutton(f, text="baru", value="baru", variable=self.role).grid(row=1, column=2, sticky="w",
                                                                              pady=(8, 2))
        ttk.Label(f, text="Bandingkan dengan").grid(row=2, column=0, sticky="w", pady=3)
        e = ttk.Entry(f, textvariable=self.other, width=40)
        e.grid(row=2, column=1, columnspan=2, sticky="w")
        ttk.Button(f, text="Pilih…", command=self._pick).grid(row=2, column=3, sticky="w", padx=6)
        ttk.Checkbutton(f, text="Abaikan perbedaan huruf besar dan kecil", variable=self.ignore_case).grid(
            row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(f, style="Muted.TLabel", wraplength=470, justify="left",
                  text="Teks kedua dokumen dibandingkan kata demi kata. Hasilnya berupa PDF baru: halaman ringkasan, "
                       "lalu setiap pasangan halaman berdampingan dengan stabilo merah untuk teks yang dihapus dan "
                       "hijau untuk teks yang ditambahkan. Perbedaan gambar dan tata letak tidak diperiksa.").grid(
            row=4, column=0, columnspan=4, sticky="w", pady=(10, 0))
        self._error_label(5, 4)
        self._buttons(6, "Bandingkan…", 4)
        self.bind("<Return>", lambda e: self._ok())
        self.run(e)

    def _pick(self):
        path = filedialog.askopenfilename(parent=self, title="Pilih PDF pembanding", filetypes=PDF_TYPES)
        if path:
            self.other.set(path)

    def _ok(self):
        path = self.other.get().strip().strip('"')
        if not path or not os.path.isfile(path):
            return self.fail("Pilih berkas PDF pembanding.")
        self.result = {"path": path, "role": self.role.get(), "ignore_case": self.ignore_case.get()}
        self.destroy()
