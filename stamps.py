"""Stempel: stempel teks bawaan, stempel teks buatan sendiri, dan stempel dari gambar (misalnya
cap kantor hasil scan). Stempel ditempel sebagai anotasi Stamp, jadi bisa dipindah dan dihapus."""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import tkinter as tk
import uuid
from tkinter import filedialog, ttk
from typing import Optional

import pymupdf
from PIL import Image

import core
from panels import PAPER, SUNKEN, UI_FONT, log_dir, place_dialog

PRESETS = [
    {"type": "text", "text": "DISETUJUI", "color": "#1E7B34"},
    {"type": "text", "text": "DITOLAK", "color": "#B00020"},
    {"type": "text", "text": "TELAH DIPERIKSA", "color": "#1F4E99"},
    {"type": "text", "text": "DITERIMA", "color": "#1F4E99", "date": True},
    {"type": "text", "text": "RAHASIA", "color": "#B00020"},
    {"type": "text", "text": "SEGERA", "color": "#B00020"},
    {"type": "text", "text": "SALINAN", "color": "#1F4E99"},
    {"type": "text", "text": "DRAF", "color": "#5F6B5A"},
    {"type": "text", "text": "ARSIP", "color": "#5F6B5A"},
]
STAMP_COLORS = (("Merah", "#B00020"), ("Biru", "#1F4E99"), ("Hijau", "#1E7B34"), ("Hitam", "#1E2A1A"))


def library_dir() -> str:
    path = os.path.join(log_dir(), "stempel")
    os.makedirs(path, exist_ok=True)
    return path


def _library_file() -> str:
    return os.path.join(library_dir(), "stempel.json")


def load_library() -> list:
    try:
        with open(_library_file(), encoding="utf-8") as f:
            items = json.load(f)
        return [i for i in items if isinstance(i, dict) and i.get("type") in ("text", "image")]
    except (OSError, ValueError):
        return []


def save_library(items: list) -> None:
    tmp = _library_file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    os.replace(tmp, _library_file())


def _settings_file() -> str:
    return os.path.join(library_dir(), "pengaturan.json")


def hidden_presets() -> set:
    try:
        with open(_settings_file(), encoding="utf-8") as f:
            return set(json.load(f).get("hidden", []))
    except (OSError, ValueError, AttributeError):
        return set()


def set_preset_hidden(item: dict, hidden: bool) -> None:
    names = hidden_presets()
    (names.add if hidden else names.discard)(item["text"])
    with open(_settings_file(), "w", encoding="utf-8") as f:
        json.dump({"hidden": sorted(names)}, f, ensure_ascii=False)


def is_preset(item: dict) -> bool:
    return any(item == p for p in PRESETS)


def visible_presets() -> list:
    hidden = hidden_presets()
    return [p for p in PRESETS if p["text"] not in hidden]


def replace_in_library(old: dict, new: dict) -> None:
    items = load_library()
    save_library([new if i == old else i for i in items])


def move_in_library(item: dict, step: int) -> None:
    items = load_library()
    if item not in items:
        return
    i = items.index(item)
    j = max(0, min(len(items) - 1, i + step))
    items.insert(j, items.pop(i))
    save_library(items)


def name_of(item: dict) -> str:
    """Nama singkat stempel untuk isi anotasi dan pesan status."""
    if item["type"] == "image":
        return item.get("name") or "Stempel gambar"
    return item["text"]


def label_of(item: dict) -> str:
    if item["type"] == "image":
        return item.get("name") or "Stempel gambar"
    return item["text"] + (" + tanggal" if item.get("date") else "")


def _rgb(hexcolor: str) -> tuple:
    h = hexcolor.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def render(item: dict, date: Optional[str] = None, scale: float = 4.0) -> tuple[bytes, float, float]:
    """Gambar stempel sebagai PNG transparan beserta ukuran wajarnya dalam poin."""
    if item["type"] == "image":
        path = os.path.join(library_dir(), item["file"])
        with open(path, "rb") as f:
            data = f.read()
        with Image.open(io.BytesIO(data)) as im:
            w, h = im.size
        width = 110.0
        return data, width, width * h / w
    text = item["text"].strip().upper() or "STEMPEL"
    color = _rgb(item.get("color", "#B00020"))
    size = 18
    text_w = pymupdf.get_text_length(text, fontname="hebo", fontsize=size)
    date_txt = (date or dt.date.today().strftime("%d/%m/%Y")) if item.get("date") else ""
    w = max(text_w, pymupdf.get_text_length(date_txt, fontname="helv", fontsize=10)) + 28
    h = 34 + (14 if date_txt else 0)
    doc = pymupdf.open()
    page = doc.new_page(width=w, height=h)
    page.draw_rect(pymupdf.Rect(1.5, 1.5, w - 1.5, h - 1.5), color=color, width=2.2, radius=0.18)
    page.draw_rect(pymupdf.Rect(5, 5, w - 5, h - 5), color=color, width=0.8, radius=0.14)
    page.insert_text(((w - text_w) / 2, 24.5), text, fontname="hebo", fontsize=size, color=color)
    if date_txt:
        dw = pymupdf.get_text_length(date_txt, fontname="helv", fontsize=10)
        page.insert_text(((w - dw) / 2, 39), date_txt, fontname="helv", fontsize=10, color=color)
    png = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True).tobytes("png")
    doc.close()
    return png, w, h


def add_image_stamp(path: str, name: str, drop_white: bool) -> dict:
    """Salin gambar ke pustaka stempel. Latar putih hasil scan bisa dibuat transparan."""
    with Image.open(path) as im:
        img = im.convert("RGBA")
    if drop_white:
        px = img.getdata()
        img.putdata([(r, g, b, 0) if r > 225 and g > 225 and b > 225 else (r, g, b, a) for r, g, b, a in px])
    bbox = img.getchannel("A").getbbox()
    if bbox:
        img = img.crop(bbox)
    if max(img.size) > 1200:
        ratio = 1200 / max(img.size)
        img = img.resize((round(img.width * ratio), round(img.height * ratio)), Image.LANCZOS)
    fname = uuid.uuid4().hex[:12] + ".png"
    img.save(os.path.join(library_dir(), fname))
    return {"type": "image", "file": fname, "name": name or os.path.splitext(os.path.basename(path))[0]}


def remove_from_library(item: dict) -> None:
    items = [i for i in load_library() if i != item]
    if item.get("type") == "image":
        try:
            os.remove(os.path.join(library_dir(), item["file"]))
        except OSError:
            pass
    save_library(items)


def place(page: pymupdf.Page, display_rect: pymupdf.Rect, png: bytes, name: str) -> pymupdf.Annot:
    """Tempel stempel. Gambar diputar mengikuti putaran halaman agar tampil tegak."""
    import editing as E
    if page.rotation:
        with Image.open(io.BytesIO(png)) as im:
            buf = io.BytesIO()
            im.rotate(page.rotation, expand=True).save(buf, "PNG")
            png = buf.getvalue()
    annot = page.add_stamp_annot(E.to_page_rect(page, display_rect), stamp=png)
    annot.set_info(content=f"Stempel: {name}", title=core.APP_NAME)
    return annot


def default_rect(center: pymupdf.Point, w: float, h: float) -> pymupdf.Rect:
    return pymupdf.Rect(center.x - w / 2, center.y - h / 2, center.x + w / 2, center.y + h / 2)


class TextStampDialog(tk.Toplevel):
    """Membuat stempel teks sendiri, misalnya 'SUDAH DIBAYAR' atau 'TINDAK LANJUT'."""

    def __init__(self, parent, initial: Optional[dict] = None, title: str = "Stempel teks baru"):
        super().__init__(parent, background=PAPER)
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        self._photo = None
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        init = initial or {}
        self.text = tk.StringVar(value=init.get("text", ""))
        self.color = tk.StringVar(value=init.get("color", "#B00020"))
        self.date = tk.BooleanVar(value=bool(init.get("date")))
        ttk.Label(frm, text="Tulisan stempel").grid(row=0, column=0, sticky="w")
        e = ttk.Entry(frm, textvariable=self.text, width=30)
        e.grid(row=1, column=0, columnspan=4, sticky="we", pady=(2, 8))
        ttk.Label(frm, text="Warna").grid(row=2, column=0, sticky="w")
        for i, (label, c) in enumerate(STAMP_COLORS):
            ttk.Radiobutton(frm, text=label, value=c, variable=self.color, command=self._preview).grid(
                row=3, column=i, sticky="w", padx=(0, 6))
        ttk.Checkbutton(frm, text="Tambahkan tanggal saat stempel ditempel", variable=self.date,
                        command=self._preview).grid(row=4, column=0, columnspan=4, sticky="w", pady=(8, 0))
        self.preview = tk.Label(frm, background=SUNKEN, height=6)
        self.preview.grid(row=5, column=0, columnspan=4, sticky="we", pady=(10, 0))
        self.error = ttk.Label(frm, style="Muted.TLabel", foreground="#8A1F11")
        self.error.grid(row=6, column=0, columnspan=4, sticky="w")
        b = ttk.Frame(frm)
        b.grid(row=7, column=0, columnspan=4, sticky="e", pady=(10, 0))
        ttk.Button(b, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(b, text="Simpan stempel", style="Accent.TButton", command=self._ok).pack(side="right", padx=6)
        self.text.trace_add("write", lambda *a: self._preview())
        self.bind("<Return>", lambda ev: self._ok())
        self.bind("<Escape>", lambda ev: self.destroy())
        self._preview()
        e.focus_set()
        place_dialog(self)
        self.grab_set()
        self.wait_window()

    def _item(self) -> dict:
        return {"type": "text", "text": self.text.get().strip().upper(), "color": self.color.get(),
                "date": bool(self.date.get())}

    def _preview(self):
        import base64
        png, _w, _h = render(self._item() if self.text.get().strip() else {**self._item(), "text": "CONTOH"},
                             scale=1.6)
        self._photo = tk.PhotoImage(data=base64.b64encode(png))
        self.preview.configure(image=self._photo, height=self._photo.height() + 10)

    def _ok(self):
        if not self.text.get().strip():
            self.error.configure(text="Tuliskan teks stempel.")
            return
        if len(self.text.get().strip()) > 40:
            self.error.configure(text="Teks stempel paling banyak 40 huruf.")
            return
        self.result = self._item()
        self.destroy()


def ask_image_stamp(parent) -> Optional[dict]:
    path = filedialog.askopenfilename(parent=parent, title="Pilih gambar stempel (misalnya scan cap kantor)",
                                      filetypes=[("Gambar", "*.png *.jpg *.jpeg *.bmp"), ("Semua berkas", "*.*")])
    if not path:
        return None
    from tkinter import messagebox
    drop = messagebox.askyesno(core.APP_NAME, "Jadikan latar putih pada gambar ini transparan?\n\n"
                               "Pilih Ya untuk hasil scan cap atau tanda tangan di kertas putih.", parent=parent)
    name = os.path.splitext(os.path.basename(path))[0]
    return add_image_stamp(path, name, drop)


class StampManager(tk.Toplevel):
    """Daftar semua stempel dengan pratinjau: buat, ubah, salin, hapus, sembunyikan, dan urutkan."""

    def __init__(self, parent):
        from tkinter import messagebox
        self.messagebox = messagebox
        super().__init__(parent, background=PAPER)
        self.title("Kelola stempel")
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        self._photo = None
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        left = ttk.Frame(frm)
        left.grid(row=0, column=0, sticky="ns")
        ttk.Label(left, text="Stempel").pack(anchor="w")
        self.lst = tk.Listbox(left, height=14, width=30, activestyle="none", exportselection=False,
                              background="#FFFFFF", foreground="#1E2A1A", selectbackground="#BAED91",
                              selectforeground="#1E2A1A", highlightthickness=1, highlightbackground="#7E8A7E",
                              font=(UI_FONT, 10))
        self.lst.pack(fill="y", expand=True, pady=(4, 0))
        self.lst.bind("<<ListboxSelect>>", lambda e: self._show())
        self.lst.bind("<Double-Button-1>", lambda e: self._use())
        self.lst.bind("<Delete>", lambda e: self._remove())
        right = ttk.Frame(frm, padding=(16, 0, 0, 0))
        right.grid(row=0, column=1, sticky="n")
        self.preview = tk.Label(right, background=SUNKEN, width=300, height=120)
        self.preview.pack(fill="x")
        self.info = ttk.Label(right, style="Muted.TLabel", wraplength=300, justify="left")
        self.info.pack(anchor="w", pady=(6, 10))
        self.buttons = {}
        for key, text, cmd in (("use", "Pakai stempel ini", self._use),
                               ("edit", "Ubah…", self._edit),
                               ("copy", "Salin lalu ubah…", self._copy),
                               ("remove", "Hapus", self._remove),
                               ("up", "Naikkan", lambda: self._move(-1)),
                               ("down", "Turunkan", lambda: self._move(1))):
            b = ttk.Button(right, text=text, command=cmd, style="Accent.TButton" if key == "use" else "TButton")
            b.pack(fill="x", pady=2)
            self.buttons[key] = b
        ttk.Separator(right).pack(fill="x", pady=8)
        ttk.Button(right, text="Buat stempel teks…", command=self._new_text).pack(fill="x", pady=2)
        ttk.Button(right, text="Tambah dari gambar…", command=self._new_image).pack(fill="x", pady=2)
        ttk.Label(frm, style="Muted.TLabel", wraplength=560, justify="left",
                  text="Stempel bawaan tidak bisa dihapus, tetapi bisa disembunyikan dari menu dan dimunculkan "
                       "lagi kapan saja. Mengubah atau menghapus stempel di daftar ini tidak mengubah stempel "
                       "yang sudah ditempel di dokumen.").grid(row=1, column=0, columnspan=2, sticky="w",
                                                               pady=(12, 0))
        bar = ttk.Frame(frm)
        bar.grid(row=2, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(bar, text="Tutup", command=self.destroy).pack(side="right")
        self.bind("<Escape>", lambda e: self.destroy())
        self._fill()
        place_dialog(self)
        self.grab_set()
        self.lst.focus_set()
        self.wait_window()

    def _fill(self, select: Optional[dict] = None):
        hidden = hidden_presets()
        self.items = [(p, p["text"] in hidden) for p in PRESETS] + [(i, False) for i in load_library()]
        self.lst.delete(0, "end")
        for item, is_hidden in self.items:
            tag = " (bawaan, disembunyikan)" if is_hidden else (" (bawaan)" if is_preset(item) else "")
            self.lst.insert("end", label_of(item) + tag)
            if is_hidden:
                self.lst.itemconfigure("end", foreground="#5F6B5A")
        idx = next((n for n, (it, _h) in enumerate(self.items) if it == select), 0)
        if self.items:
            self.lst.selection_set(idx)
            self.lst.see(idx)
        self._show()

    def _current(self):
        sel = self.lst.curselection()
        return self.items[sel[0]] if sel else (None, False)

    def _show(self):
        import base64
        item, is_hidden = self._current()
        if item is None:
            return
        try:
            png, w, h = render(item, scale=1.4)
            self._photo = tk.PhotoImage(data=base64.b64encode(png))
            self.preview.configure(image=self._photo, width=300, height=max(120, self._photo.height() + 10))
        except Exception:  # noqa: BLE001  berkas gambar stempel hilang
            self.preview.configure(image="", text="Pratinjau tidak tersedia")
        preset = is_preset(item)
        kind = "Stempel bawaan" if preset else ("Stempel gambar" if item["type"] == "image" else "Stempel teks buatan sendiri")
        self.info.configure(text=kind + (". Disembunyikan dari menu." if is_hidden else "."))
        own = load_library()
        self.buttons["use"].state(["!disabled"])
        self.buttons["edit"].state(["!disabled"] if not preset else ["disabled"])
        self.buttons["copy"].state(["!disabled"] if item["type"] == "text" else ["disabled"])
        self.buttons["remove"].configure(text=("Tampilkan lagi" if is_hidden else "Sembunyikan") if preset else "Hapus")
        pos = own.index(item) if item in own else -1
        self.buttons["up"].state(["!disabled"] if pos > 0 else ["disabled"])
        self.buttons["down"].state(["!disabled"] if 0 <= pos < len(own) - 1 else ["disabled"])

    def _use(self):
        item, _h = self._current()
        if item is not None:
            self.result = item
            self.destroy()

    def _edit(self):
        from tkinter import simpledialog
        item, _h = self._current()
        if item is None or is_preset(item):
            return
        if item["type"] == "text":
            new = TextStampDialog(self, initial=item, title="Ubah stempel").result
        else:
            name = simpledialog.askstring(core.APP_NAME, "Nama stempel gambar:", initialvalue=name_of(item),
                                          parent=self)
            new = {**item, "name": name.strip()} if name and name.strip() else None
        if new and new != item:
            replace_in_library(item, new)
            self._fill(new)

    def _copy(self):
        item, _h = self._current()
        if item is None or item["type"] != "text":
            return
        new = TextStampDialog(self, initial=item, title="Salin lalu ubah stempel").result
        if new:
            save_library(load_library() + [new])
            self._fill(new)

    def _remove(self):
        item, is_hidden = self._current()
        if item is None:
            return
        if is_preset(item):
            set_preset_hidden(item, not is_hidden)
            self._fill(item)
            return
        if self.messagebox.askyesno(core.APP_NAME, f"Hapus stempel '{label_of(item)}' dari daftar?\n\n"
                                    "Stempel yang sudah ditempel di dokumen tidak ikut terhapus.", parent=self):
            remove_from_library(item)
            self._fill()

    def _move(self, step: int):
        item, _h = self._current()
        if item is not None and not is_preset(item):
            move_in_library(item, step)
            self._fill(item)

    def _new_text(self):
        new = TextStampDialog(self).result
        if new:
            save_library(load_library() + [new])
            self._fill(new)

    def _new_image(self):
        new = ask_image_stamp(self)
        if new:
            save_library(load_library() + [new])
            self._fill(new)
