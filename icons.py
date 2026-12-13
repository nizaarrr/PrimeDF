"""Ikon menu (Fluent UI System Icons, lisensi MIT) dan tooltip.

Ikon disimpan sebagai topeng alfa hitam di folder icons, lalu diwarnai saat dimuat
supaya satu berkas bisa dipakai untuk keadaan normal dan nonaktif."""
from __future__ import annotations

import base64
import io
import os
import tkinter as tk
from typing import Optional

from PIL import Image

import core
from panels import INK, SURFACE, UI_FONT

SIZES = (16, 20, 24, 32, 40)
DISABLED = "#9AA596"
_cache: dict = {}


def _size_for(px: int) -> int:
    return min(SIZES, key=lambda s: (abs(s - px), -s))


def _load(name: str, size: int, color: str) -> Optional[tk.PhotoImage]:
    key = (name, size, color)
    if key in _cache:
        return _cache[key]
    path = os.path.join(core.app_dir(), "icons", f"{name}_{size}.png")
    try:
        alpha = Image.open(path).getchannel("A")
    except (OSError, ValueError):
        _cache[key] = None
        return None
    img = Image.new("RGBA", alpha.size, color)
    img.putalpha(alpha)
    # Tk 8.6 membaca PNG sendiri, jadi ImageTk (yang sering hilang di build .exe) tidak diperlukan.
    buf = io.BytesIO()
    img.save(buf, "PNG")
    _cache[key] = tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
    return _cache[key]


def icon(name: str, px: int = 20, color: str = INK):
    """PhotoImage ikon pada ukuran terdekat, atau None bila berkas ikon tidak ada."""
    return _load(name, _size_for(px), color)


def icon_bar(name: str, px: int, bar: Optional[str]):
    """Ikon dengan balok warna di bawahnya, seperti tombol warna huruf dan stabilo di Word."""
    size = _size_for(px)
    key = (name, size, "bar", bar)
    if key in _cache:
        return _cache[key]
    path = os.path.join(core.app_dir(), "icons", f"{name}_{size}.png")
    try:
        alpha = Image.open(path).getchannel("A")
    except (OSError, ValueError):
        return None
    img = Image.new("RGBA", alpha.size, INK)
    img.putalpha(alpha)
    h = max(3, size // 6)
    if bar:
        block = Image.new("RGBA", (size - 2, h), bar)
        img.paste(block, (1, size - h))
    else:
        # Tanpa warna: kotak bergaris tepi tipis.
        frame = Image.new("RGBA", (size - 2, h), (0, 0, 0, 0))
        for x in range(size - 2):
            frame.putpixel((x, 0), (126, 138, 126, 255))
            frame.putpixel((x, h - 1), (126, 138, 126, 255))
        img.paste(frame, (1, size - h))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    _cache[key] = tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
    return _cache[key]


def ttk_image(name: str, px: int = 20):
    """Nilai opsi image untuk widget ttk: warna tinta, dan abu-abu saat nonaktif."""
    normal = icon(name, px)
    if normal is None:
        return ""
    return (normal, "disabled", icon(name, px, DISABLED))


class Tooltip:
    """Keterangan singkat yang muncul saat penunjuk berhenti di atas widget atau widget difokus
    dengan Tab. Wajib untuk tombol yang hanya berisi ikon."""

    def __init__(self, widget: tk.Widget, text: str, delay: int = 450):
        self.widget, self.text, self.delay = widget, text, delay
        self.tip: Optional[tk.Toplevel] = None
        self.job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<FocusIn>", self._schedule, add="+")
        widget.bind("<FocusOut>", self._hide, add="+")

    def _schedule(self, _e=None):
        self._cancel()
        self.job = self.widget.after(self.delay, self._show)

    def _cancel(self):
        if self.job is not None:
            self.widget.after_cancel(self.job)
            self.job = None

    def _show(self):
        self.job = None
        if self.tip is not None or not self.widget.winfo_viewable():
            return
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tk.Label(tw, text=self.text, background=SURFACE, foreground=INK, relief="solid", borderwidth=1,
                 font=(UI_FONT, 9), padx=6, pady=2).pack()
        tw.update_idletasks()
        # Jaga agar tetap di dalam layar.
        x = min(x, self.widget.winfo_screenwidth() - tw.winfo_reqwidth() - 4)
        tw.wm_geometry(f"+{max(0, x)}+{y}")

    def _hide(self, _e=None):
        self._cancel()
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None
