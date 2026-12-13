"""Baris tab dokumen ala Nitro: tombol tutup di tiap tab, judul yang memendek mengikuti
lebar jendela, serta Tutup lainnya dan Tutup semua di sisi kanan."""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from icons import Tooltip, icon, ttk_image
from panels import BRAND, BRAND_DEEP, INK, PAPER, SUNKEN, SURFACE, UI_FONT

HOVER = "#DCEFCB"


class DocTabBar(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, background=PAPER)
        self.app = app
        self.items: list[dict] = []
        self.hover_close = None
        s = app.scale
        self.f_normal = tkfont.Font(family=UI_FONT, size=10)
        self.f_bold = tkfont.Font(family=UI_FONT, size=10, weight="bold")
        self.close_img = icon("dismiss", 14 * s)
        self.close_img_hot = icon("dismiss", 14 * s, "#8A1F11")

        self.strip = tk.Frame(self, background=PAPER)
        self.strip.pack(side="left", fill="x", expand=True, padx=(6, 0), pady=(4, 0))
        self.actions = tk.Frame(self, background=PAPER)
        self.actions.pack(side="right", padx=(4, 6), pady=(4, 2))
        self.btn_others = ttk.Button(self.actions, text="Tutup lainnya", style="TabAction.TButton",
                                     command=lambda: app.close_others(app.view))
        self.btn_all = ttk.Button(self.actions, text="Tutup semua", image=ttk_image("close_all", 16 * s),
                                  compound="left", style="TabAction.TButton", command=app.close_all)
        self.btn_others.pack(side="left", padx=(0, 2))
        self.btn_all.pack(side="left")
        Tooltip(self.btn_others, "Tutup semua dokumen kecuali yang sedang dibuka")
        Tooltip(self.btn_all, "Tutup semua dokumen")
        tk.Frame(self, background=BRAND_DEEP, height=2).place(relx=0, rely=1, relwidth=1, anchor="sw")
        self.bind("<Configure>", lambda e: self.after_idle(self.refresh))

        self.menu = tk.Menu(self, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                            activeforeground=INK, font=(UI_FONT, 10))

    # Susunan tab

    def rebuild(self):
        for w in self.strip.winfo_children():
            w.destroy()
        self.items = []
        for view in self.app.views:
            tab = tk.Frame(self.strip, background=SUNKEN, cursor="hand2")
            title = tk.Label(tab, background=SUNKEN, foreground=INK, anchor="w", padx=10, pady=5)
            close = tk.Label(tab, image=self.close_img, background=SUNKEN, padx=6, cursor="hand2")
            title.pack(side="left", fill="y")
            close.pack(side="left", fill="y")
            tab.pack(side="left", padx=(0, 3))
            item = {"view": view, "frame": tab, "title": title, "close": close, "tip": None}
            for w in (tab, title):
                w.bind("<Button-1>", lambda e, v=view: self.app.select_view(v))
                w.bind("<Button-2>", lambda e, v=view: self.app.close_view(v))
            for w in (tab, title, close):
                w.bind("<Button-3>", lambda e, v=view: self._context(e, v))
                w.bind("<Enter>", lambda e, it=item: self._paint(it, hover=True))
                w.bind("<Leave>", lambda e, it=item: self._paint(it, hover=False))
            close.bind("<Button-1>", lambda e, v=view: self.app.close_view(v))
            close.bind("<Enter>", lambda e, c=close: c.configure(image=self.close_img_hot), add="+")
            close.bind("<Leave>", lambda e, c=close: c.configure(image=self.close_img), add="+")
            Tooltip(close, "Tutup dokumen ini (Ctrl+W)")
            item["tip"] = Tooltip(title, view.document.title)
            self.items.append(item)
        self.refresh()

    def refresh(self):
        """Perbarui judul, tanda belum disimpan, tab aktif, dan panjang judul."""
        if not self.items:
            return
        active = self.app.view
        avail = max(200, self.winfo_width() - self.actions.winfo_reqwidth() - 30)
        per_tab = min(int(280 * self.app.scale), avail // len(self.items))
        room = per_tab - 20 - (self.close_img.width() if self.close_img else 12) - 12 - 3
        for it in self.items:
            v = it["view"]
            sel = v is active
            f = self.f_bold if sel else self.f_normal
            text = ("* " if v.document.dirty else "") + v.document.title
            it["title"].configure(text=self._fit(text, f, room), font=f)
            it["tip"].text = v.document.path or v.document.title
            self._paint(it, hover=False)
        many = len(self.items) > 1
        self.btn_others.state(["!disabled"] if many else ["disabled"])

    def _fit(self, text: str, f: tkfont.Font, room: int) -> str:
        if f.measure(text) <= room:
            return text
        while len(text) > 4 and f.measure(text + "…") > room:
            text = text[:-1]
        return text.rstrip() + "…"

    def _paint(self, it: dict, hover: bool):
        sel = it["view"] is self.app.view
        bg = BRAND if sel else HOVER if hover else SUNKEN
        for w in (it["frame"], it["title"], it["close"]):
            w.configure(background=bg)

    # Menu klik kanan

    def _context(self, e, view):
        self.menu.delete(0, "end")
        idx = self.app.views.index(view)
        self.menu.add_command(label="Tutup", accelerator="Ctrl+W", command=lambda: self.app.close_view(view))
        self.menu.add_command(label="Tutup lainnya", command=lambda: self.app.close_others(view),
                              state="normal" if len(self.app.views) > 1 else "disabled")
        self.menu.add_command(label="Tutup yang di sebelah kanan", command=lambda: self.app.close_right(view),
                              state="normal" if idx < len(self.app.views) - 1 else "disabled")
        self.menu.add_separator()
        self.menu.add_command(label="Tutup semua", command=self.app.close_all)
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()
