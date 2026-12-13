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
from panels import PAPER, SUNKEN, log_dir, place_dialog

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

    def __init__(self, parent):
        super().__init__(parent, background=PAPER)
        self.title("Stempel teks baru")
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        self.result = None
        self._photo = None
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        self.text = tk.StringVar(value="")
        self.color = tk.StringVar(value="#B00020")
        self.date = tk.BooleanVar(value=False)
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
