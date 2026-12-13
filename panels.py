"""
Tema, utilitas antarmuka, dan panel alat PrimeDF.

Panel di sini (gabung dan susun berkas, kompres dan OCR banyak berkas, redaksi)
dibuka sebagai jendela terpisah dari menu Alat dan Lindungi di jendela utama.
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import traceback
from dataclasses import replace
from typing import Optional

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import pymupdf
from PIL import Image, ImageTk

import core

PDF_TYPES = [("Berkas PDF", "*.pdf"), ("Semua berkas", "*.*")]
IS_WIN = sys.platform.startswith("win")

# Palet: hijau muda #BAED91 sebagai identitas, hijau tua untuk garis dan fokus,
# netral bernuansa hijau untuk latar. Semua pasangan teks lulus WCAG AA.
BRAND = "#BAED91"         # isian tombol utama, tab aktif, baris terpilih (teks INK 11,1:1)
BRAND_HOVER = "#A8E27A"
BRAND_PRESS = "#96D865"
BRAND_TINT = "#E6F7D6"    # latar halaman terpilih
BRAND_DEEP = "#3F7A22"    # garis tepi aktif, cincin fokus, progres (4,9:1 di atas PAPER)
HEADING = "#2F5E18"       # judul bagian bernomor (7,2:1 di atas PAPER)
PAPER = "#F6F9F1"         # latar jendela
SUNKEN = "#E9EFE3"        # latar area kerja agar halaman putih tampak menonjol
SURFACE = "#FFFFFF"
INK = "#1E2A1A"           # teks utama (14,1:1 di atas PAPER)
MUTED = "#4F5B4A"         # teks keterangan (6,7:1 di atas PAPER)
EDGE = "#7E8A7E"          # batas kontrol (minimal 3:1 di atas PAPER, SUNKEN, dan putih)
DISABLED_BG = "#E4E9DF"
DISABLED_FG = "#6B7766"
DANGER = "#C0392B"        # area redaksi manual (5,4:1 di atas putih)
FOUND = "#B35C00"         # garis temuan otomatis di penampil halaman

UI_FONT = "Segoe UI" if IS_WIN else "TkDefaultFont"


def log_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "PrimeDF")
    os.makedirs(path, exist_ok=True)
    return path


def log_error(text: str) -> None:
    try:
        with open(os.path.join(log_dir(), "galat.log"), "a", encoding="utf-8") as f:
            f.write(text + "\n" + "-" * 60 + "\n")
    except OSError:
        pass


def open_in_explorer(path: str) -> None:
    try:
        if IS_WIN:
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:  # noqa: BLE001
        messagebox.showerror(core.APP_NAME, f"Tidak bisa membuka:\n{path}\n\n{e}")


def ask_password(parent, path: str) -> Optional[str]:
    """Minta password sampai benar, maksimal tiga kali. None bila dibatalkan."""
    name = os.path.basename(path)
    for attempt in range(3):
        prompt = f"Berkas '{name}' dilindungi password.\nMasukkan password untuk membukanya:"
        if attempt:
            prompt = "Password salah. Coba lagi.\n" + prompt
        pw = simpledialog.askstring(core.APP_NAME, prompt, show="*", parent=parent)
        if pw is None:
            return None
        try:
            core.open_pdf(path, pw).close()
            return pw
        except core.PasswordDiperlukan:
            continue
    messagebox.showerror(core.APP_NAME, f"Password untuk '{name}' salah tiga kali.", parent=parent)
    return None


def check_open(parent, path: str) -> tuple[bool, Optional[str]]:
    """Pastikan berkas bisa dibuka. Mengembalikan (berhasil, password)."""
    try:
        core.open_pdf(path).close()
        return True, None
    except core.PasswordDiperlukan:
        pw = ask_password(parent, path)
        return (pw is not None), pw
    except Exception as e:  # noqa: BLE001
        messagebox.showerror(core.APP_NAME, f"Berkas tidak bisa dibuka:\n{path}\n\n{e}", parent=parent)
        return False, None


def same_file(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def show_error(parent, title: str, err) -> None:
    e = err[0] if isinstance(err, tuple) else err
    msg = str(e) or e.__class__.__name__
    messagebox.showerror(core.APP_NAME, f"{title}\n\n{msg}\n\nRincian teknis dicatat di:\n"
                         f"{os.path.join(log_dir(), 'galat.log')}", parent=parent)


def place_dialog(win: tk.Toplevel, near: Optional[tuple] = None, size: Optional[tuple] = None) -> None:
    """Tampilkan jendela di dekat titik near (koordinat layar) atau di tengah jendela utama.
    Tanpa ini Windows menaruh setiap jendela baru di pojok kiri atas layar."""
    try:
        win.withdraw()
        win.update_idletasks()
        w, h = size or (win.winfo_reqwidth(), win.winfo_reqheight())
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        if near is not None:
            x, y = int(near[0]) + 12, int(near[1]) + 12
        else:
            parent = win.master.winfo_toplevel() if win.master is not None else win
            x = parent.winfo_rootx() + (parent.winfo_width() - w) // 2
            y = parent.winfo_rooty() + max(40, (parent.winfo_height() - h) // 3)
        x = min(max(0, x), max(0, sw - w - 8))
        y = min(max(0, y), max(0, sh - h - 48))
        win.geometry(f"{w}x{h}+{x}+{y}" if size else f"+{x}+{y}")
        win.deiconify()
    except tk.TclError:
        pass


def tab_moves_focus(text_widget: tk.Text) -> None:
    """Tab di kotak teks berpindah ke kontrol berikutnya, bukan mengetik karakter tab."""
    def nxt(e):
        e.widget.tk_focusNext().focus_set()
        return "break"

    def prev(e):
        e.widget.tk_focusPrev().focus_set()
        return "break"
    text_widget.bind("<Tab>", nxt)
    text_widget.bind("<Shift-Tab>", prev)
    if not IS_WIN:
        text_widget.bind("<ISO_Left_Tab>", prev)


class Worker:
    """Menjalankan pekerjaan berat di thread terpisah agar jendela tetap responsif."""

    def __init__(self, root: tk.Misc):
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.busy = False
        self.root.after(80, self._poll)

    def run(self, fn, on_done, on_error=None, on_progress=None, on_cancel=None) -> threading.Event:
        cancel = threading.Event()
        self.busy = True

        def progress(done, total, msg):
            self.q.put((on_progress, (done, total, msg)))

        def target():
            try:
                result = fn(progress, cancel)
                self.q.put((self._finish(on_done), result))
            except core.Dibatalkan:
                self.q.put((self._finish(on_cancel), None))
            except Exception as e:  # noqa: BLE001
                tb = traceback.format_exc()
                log_error(tb)
                self.q.put((self._finish(on_error), (e, tb)))

        threading.Thread(target=target, daemon=True).start()
        return cancel

    def _finish(self, cb):
        def wrapped(arg):
            self.busy = False
            if cb:
                cb(arg)
        return wrapped

    def _poll(self):
        try:
            while True:
                cb, arg = self.q.get_nowait()
                if cb:
                    cb(arg)
        except queue.Empty:
            pass
        self.root.after(80, self._poll)


def section_title(parent, number: str, text: str) -> ttk.Label:
    """Judul bagian bernomor: penanda identitas yang dipakai di semua tab."""
    return ttk.Label(parent, text=f"{number}  {text}" if number else text, style="Section.TLabel")


class PagesTab(ttk.Frame):
    def __init__(self, master, app: "App"):
        super().__init__(master, padding=(12, 10))
        self.app = app
        s = app.scale
        self.tile_w = int(150 * s)
        self.tile_h = int(215 * s)
        self.img_w = int(128 * s)
        self.img_h = int(165 * s)
        self.pad = int(10 * s)

        self.pages: list[core.PageRef] = []
        self.selected: set[int] = set()
        self.anchor: Optional[int] = None
        self.cursor = 0
        self.docs: dict[str, pymupdf.Document] = {}
        self.base_imgs: dict[tuple[str, int], Image.Image] = {}
        self.photos: dict[tuple[str, int, int], ImageTk.PhotoImage] = {}
        self.render_queue: list[tuple[str, int]] = []
        self.image_items: dict[int, int] = {}
        self.drag_start = None
        self.dragging = False
        self.insert_marker = None
        self.cols = 1
        self._build()

    def _build(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x")
        ttk.Button(bar, text="Tambah PDF…", style="Accent.TButton", command=self.add_files).pack(side="left")
        ttk.Button(bar, text="Kosongkan ruang kerja", command=self.clear).pack(side="left", padx=(6, 18))
        ttk.Button(bar, text="Putar kiri", command=lambda: self.rotate(-90)).pack(side="left")
        ttk.Button(bar, text="Putar kanan", command=lambda: self.rotate(90)).pack(side="left", padx=6)
        ttk.Button(bar, text="Hapus halaman", command=self.delete_selected).pack(side="left", padx=(0, 18))
        ttk.Button(bar, text="« Geser", command=lambda: self.shift(-1)).pack(side="left")
        ttk.Button(bar, text="Geser »", command=lambda: self.shift(1)).pack(side="left", padx=6)

        bar2 = ttk.Frame(self)
        bar2.pack(fill="x", pady=(8, 8))
        ttk.Label(bar2, text="Simpan hasil:", style="Muted.TLabel").pack(side="left", padx=(0, 8))
        ttk.Button(bar2, text="Gabung semua halaman jadi satu PDF…", command=self.save_all).pack(side="left")
        ttk.Button(bar2, text="Ekstrak halaman terpilih…", command=self.save_selected).pack(side="left", padx=6)
        ttk.Button(bar2, text="Pisahkan jadi beberapa berkas…", command=self.split_dialog).pack(side="left")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body, background=SUNKEN, highlightthickness=2,
                                highlightbackground=SUNKEN, highlightcolor=BRAND_DEEP,
                                takefocus=1, cursor="hand2")
        vs = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=vs.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")

        foot = ttk.Frame(self)
        foot.pack(fill="x", pady=(6, 0))
        self.status = ttk.Label(foot, text="", style="Muted.TLabel")
        self.status.pack(side="left")
        ttk.Label(foot, style="Muted.TLabel",
                  text="Papan ketik: panah untuk berpindah, Shift+panah memilih, Ctrl+panah menggeser, "
                       "Delete menghapus, Ctrl+A memilih semua").pack(side="right")
        self.progress = ttk.Progressbar(self, mode="determinate")

        c = self.canvas
        c.bind("<Configure>", lambda e: self.redraw())
        c.bind("<Button-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_motion)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Delete>", lambda e: self.delete_selected())
        c.bind("<Control-a>", self.select_all)
        c.bind("<Control-A>", self.select_all)
        for key, step in (("Left", -1), ("Right", 1)):
            c.bind(f"<{key}>", lambda e, s=step: self.move_cursor(s, False))
            c.bind(f"<Shift-{key}>", lambda e, s=step: self.move_cursor(s, True))
            c.bind(f"<Control-{key}>", lambda e, s=step: self.shift(s))
        c.bind("<Up>", lambda e: self.move_cursor(-self.cols, False))
        c.bind("<Down>", lambda e: self.move_cursor(self.cols, False))
        c.bind("<Shift-Up>", lambda e: self.move_cursor(-self.cols, True))
        c.bind("<Shift-Down>", lambda e: self.move_cursor(self.cols, True))
        c.bind("<Home>", lambda e: self.move_cursor(-len(self.pages), False))
        c.bind("<End>", lambda e: self.move_cursor(len(self.pages), False))
        c.bind("<space>", self.toggle_cursor)
        c.bind("<FocusIn>", lambda e: self.redraw())
        c.bind("<FocusOut>", lambda e: self.redraw())
        # Roda mouse (MouseWheel) ditangani penyalur global di jendela utama.
        c.bind("<Button-4>", lambda e: self.canvas.yview_scroll(-3, "units"))
        c.bind("<Button-5>", lambda e: self.canvas.yview_scroll(3, "units"))
        self.redraw()

    def add_files(self):
        if self.app.worker.busy:
            return
        paths = filedialog.askopenfilenames(title="Pilih PDF", filetypes=PDF_TYPES, parent=self)
        added = 0
        for path in paths:
            ok, pw = check_open(self, path)
            if not ok:
                continue
            key = os.path.abspath(path)
            if key not in self.docs:
                self.docs[key] = core.open_pdf(key, pw)
            doc = self.docs[key]
            for i in range(doc.page_count):
                self.pages.append(core.PageRef(key, i, 0, pw))
                if (key, i) not in self.base_imgs:
                    self.render_queue.append((key, i))
            added += 1
        if added:
            self.redraw()
            self._pump_render()
            self.canvas.focus_set()

    def clear(self):
        if self.app.worker.busy or not self.pages:
            return
        if not messagebox.askyesno(core.APP_NAME, "Kosongkan ruang kerja? Berkas asli tidak terpengaruh.",
                                   parent=self):
            return
        self.pages.clear()
        self.selected.clear()
        self.cursor = 0
        self.render_queue.clear()
        self.base_imgs.clear()
        self.photos.clear()
        for d in self.docs.values():
            d.close()
        self.docs.clear()
        self.redraw()

    def _pump_render(self):
        n = 0
        while self.render_queue and n < 3:
            key = self.render_queue.pop(0)
            if key in self.base_imgs or key[0] not in self.docs:
                continue
            page = self.docs[key[0]][key[1]]
            zoom = min(self.img_w / page.rect.width, self.img_h / page.rect.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            self.base_imgs[key] = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            for idx, ref in enumerate(self.pages):
                if (ref.src, ref.index) == key and idx in self.image_items:
                    self._place_image(idx)
            n += 1
        if self.render_queue:
            self.after(15, self._pump_render)

    def _photo(self, ref: core.PageRef) -> Optional[ImageTk.PhotoImage]:
        key = (ref.src, ref.index, ref.rotate % 360)
        if key in self.photos:
            return self.photos[key]
        base = self.base_imgs.get((ref.src, ref.index))
        if base is None:
            return None
        img = base.rotate(-(ref.rotate % 360), expand=True) if ref.rotate % 360 else base
        if img.width > self.img_w or img.height > self.img_h:
            img = img.copy()
            img.thumbnail((self.img_w, self.img_h))
        photo = ImageTk.PhotoImage(img)
        self.photos[key] = photo
        return photo

    def _place_image(self, idx: int):
        photo = self._photo(self.pages[idx])
        if photo is not None and idx in self.image_items:
            self.canvas.itemconfigure(self.image_items[idx], image=photo)

    def _tile_origin(self, idx: int) -> tuple[int, int]:
        r, c = divmod(idx, self.cols)
        return self.pad + c * self.tile_w, self.pad + r * self.tile_h

    def redraw(self):
        c = self.canvas
        c.delete("all")
        self.image_items.clear()
        width = max(c.winfo_width(), self.tile_w + 2 * self.pad)
        self.cols = max(1, (width - 2 * self.pad) // self.tile_w)
        s = self.app.scale
        if not self.pages:
            c.create_text(width // 2, int(110 * s), text="Ruang kerja masih kosong",
                          font=(UI_FONT, 13, "bold"), fill=INK)
            c.create_text(width // 2, int(160 * s), fill=MUTED, justify="center", font=(UI_FONT, 10),
                          text="Klik \"Tambah PDF…\" untuk memasukkan satu atau beberapa berkas.\n"
                               "Halaman dari semua berkas tampil di sini dan bisa disusun ulang sebelum disimpan.")
            c.configure(scrollregion=(0, 0, width, 300))
            self._update_status()
            return
        focused = self.focus_get() is c
        self.cursor = max(0, min(self.cursor, len(self.pages) - 1))
        name_cache: dict[str, str] = {}
        for idx, ref in enumerate(self.pages):
            x, y = self._tile_origin(idx)
            w, h = self.tile_w - self.pad, self.tile_h - self.pad
            sel = idx in self.selected
            c.create_rectangle(x, y, x + w, y + h,
                               fill=BRAND_TINT if sel else SURFACE,
                               outline=BRAND_DEEP if sel else EDGE,
                               width=3 if sel else 1)
            if focused and idx == self.cursor:
                c.create_rectangle(x - 4, y - 4, x + w + 4, y + h + 4, outline=INK, width=2, dash=(4, 3))
            cx = x + w // 2
            cy = y + self.pad // 2 + self.img_h // 2 + 4
            photo = self._photo(ref)
            if photo is None:
                c.create_rectangle(cx - self.img_w // 3, cy - self.img_h // 2.5,
                                   cx + self.img_w // 3, cy + self.img_h // 2.5, fill=SUNKEN, outline="")
                c.create_text(cx, cy, text="Memuat…", fill=MUTED, font=(UI_FONT, 9))
            item = c.create_image(cx, cy, image=photo if photo else "", anchor="center")
            self.image_items[idx] = item
            if ref.src not in name_cache:
                base = os.path.splitext(os.path.basename(ref.src))[0]
                name_cache[ref.src] = base if len(base) <= 18 else base[:16] + "…"
            rot = f" · putar {ref.rotate % 360}°" if ref.rotate % 360 else ""
            c.create_text(cx, y + h - int(28 * s), text=str(idx + 1),
                          font=(UI_FONT, 10, "bold"), fill=INK)
            c.create_text(cx, y + h - int(12 * s), text=f"{name_cache[ref.src]} hal {ref.index + 1}{rot}",
                          font=(UI_FONT, 8), fill=MUTED, width=w - 6)
        rows = (len(self.pages) + self.cols - 1) // self.cols
        c.configure(scrollregion=(0, 0, width, rows * self.tile_h + 2 * self.pad))
        self._update_status()

    def _update_status(self):
        files = len({p.src for p in self.pages})
        self.status.configure(
            text=f"{len(self.pages)} halaman dari {files} berkas · {len(self.selected)} terpilih"
            if self.pages else "")

    def _scroll_to(self, idx: int):
        if not self.pages:
            return
        _, y = self._tile_origin(idx)
        total = max(1, ((len(self.pages) + self.cols - 1) // self.cols) * self.tile_h + 2 * self.pad)
        top, bottom = self.canvas.yview()
        if y / total < top or (y + self.tile_h) / total > bottom:
            self.canvas.yview_moveto(max(0, (y - self.pad) / total))

    def move_cursor(self, step: int, extend: bool):
        if not self.pages:
            return "break"
        new = max(0, min(len(self.pages) - 1, self.cursor + step))
        if extend:
            if self.anchor is None:
                self.anchor = self.cursor
            a, b = sorted((self.anchor, new))
            self.selected = set(range(a, b + 1))
        else:
            self.selected = {new}
            self.anchor = new
        self.cursor = new
        self.redraw()
        self._scroll_to(new)
        return "break"

    def toggle_cursor(self, _e=None):
        if self.pages:
            self.selected ^= {self.cursor}
            self.anchor = self.cursor
            self.redraw()
        return "break"

    def _index_at(self, ex, ey) -> Optional[int]:
        x, y = self.canvas.canvasx(ex), self.canvas.canvasy(ey)
        col = int((x - self.pad) // self.tile_w)
        row = int((y - self.pad) // self.tile_h)
        if col < 0 or col >= self.cols or row < 0:
            return None
        idx = row * self.cols + col
        return idx if idx < len(self.pages) else None

    def _gap_at(self, ex, ey) -> int:
        x, y = self.canvas.canvasx(ex), self.canvas.canvasy(ey)
        col = max(0, min(self.cols - 1, int((x - self.pad) // self.tile_w)))
        row = max(0, int((y - self.pad) // self.tile_h))
        within = (x - self.pad) - col * self.tile_w
        gap = row * self.cols + col + (1 if within > self.tile_w / 2 else 0)
        return max(0, min(len(self.pages), gap))

    def on_press(self, e):
        self.canvas.focus_set()
        idx = self._index_at(e.x, e.y)
        self.drag_start = (e.x, e.y, idx)
        self.dragging = False
        ctrl = bool(e.state & 0x0004)
        shift = bool(e.state & 0x0001)
        if idx is None:
            if not ctrl and not shift:
                self.selected.clear()
                self.redraw()
            return
        self.cursor = idx
        if ctrl:
            self.selected ^= {idx}
            self.anchor = idx
        elif shift and self.anchor is not None:
            a, b = sorted((self.anchor, idx))
            self.selected = set(range(a, b + 1))
        elif idx not in self.selected:
            self.selected = {idx}
            self.anchor = idx
        self.redraw()

    def on_motion(self, e):
        if not self.drag_start or self.drag_start[2] is None or not self.selected:
            return
        sx, sy, _ = self.drag_start
        if not self.dragging and abs(e.x - sx) + abs(e.y - sy) < 10:
            return
        self.dragging = True
        gap = self._gap_at(e.x, e.y)
        if self.insert_marker:
            self.canvas.delete(self.insert_marker)
        if gap < len(self.pages):
            x, y = self._tile_origin(gap)
        else:
            x, y = self._tile_origin(len(self.pages) - 1)
            x += self.tile_w
        x -= self.pad // 2
        self.insert_marker = self.canvas.create_line(
            x, y, x, y + self.tile_h - self.pad, fill=BRAND_DEEP, width=5)
        h = self.canvas.winfo_height()
        if e.y < 30:
            self.canvas.yview_scroll(-1, "units")
        elif e.y > h - 30:
            self.canvas.yview_scroll(1, "units")

    def on_release(self, e):
        if self.insert_marker:
            self.canvas.delete(self.insert_marker)
            self.insert_marker = None
        if self.dragging:
            self.move_selected_to(self._gap_at(e.x, e.y))
        elif self.drag_start and self.drag_start[2] is not None:
            idx = self.drag_start[2]
            if not (e.state & 0x0004) and not (e.state & 0x0001) and len(self.selected) > 1:
                self.selected = {idx}
                self.anchor = idx
                self.redraw()
        self.drag_start = None
        self.dragging = False

    def select_all(self, _e=None):
        self.selected = set(range(len(self.pages)))
        self.redraw()
        return "break"

    def move_selected_to(self, gap: int):
        if not self.selected:
            return
        sel = sorted(self.selected)
        moving = [self.pages[i] for i in sel]
        rest = [p for i, p in enumerate(self.pages) if i not in self.selected]
        target = gap - sum(1 for i in sel if i < gap)
        self.pages = rest[:target] + moving + rest[target:]
        self.selected = set(range(target, target + len(moving)))
        self.anchor = target
        self.cursor = target
        self.redraw()
        self._scroll_to(target)

    def shift(self, step: int):
        if not self.selected:
            return "break"
        sel = sorted(self.selected)
        if step < 0 and sel[0] > 0:
            self.move_selected_to(sel[0] - 1)
        elif step > 0 and sel[-1] < len(self.pages) - 1:
            self.move_selected_to(sel[-1] + 2)
        return "break"

    def rotate(self, deg: int):
        if not self.selected:
            messagebox.showinfo(core.APP_NAME, "Pilih dulu halaman yang ingin diputar.", parent=self)
            return
        for i in self.selected:
            self.pages[i].rotate = (self.pages[i].rotate + deg) % 360
        self.redraw()

    def delete_selected(self):
        if not self.selected:
            return
        self.pages = [p for i, p in enumerate(self.pages) if i not in self.selected]
        self.cursor = min(self.selected) if self.pages else 0
        self.selected.clear()
        self.redraw()

    def _snapshot(self, indices) -> list[core.PageRef]:
        return [replace(self.pages[i]) for i in indices]

    def _ask_out(self, default_name: str) -> Optional[str]:
        first = self.pages[0].src if self.pages else ""
        path = filedialog.asksaveasfilename(
            parent=self, title="Simpan sebagai", defaultextension=".pdf",
            initialdir=os.path.dirname(first) if first else None,
            initialfile=default_name, filetypes=PDF_TYPES)
        if not path:
            return None
        if any(same_file(path, src) for src in self.docs):
            messagebox.showwarning(core.APP_NAME,
                                   "Nama itu sama dengan berkas sumber yang sedang dibuka.\n"
                                   "Pilih nama lain agar berkas asli tetap aman.", parent=self)
            return None
        return path

    def save_all(self):
        if not self.pages:
            messagebox.showinfo(core.APP_NAME, "Ruang kerja masih kosong. Tambahkan PDF terlebih dahulu.",
                                parent=self)
            return
        out = self._ask_out("gabungan.pdf")
        if out:
            self._run_build(self._snapshot(range(len(self.pages))), out)

    def save_selected(self):
        if not self.selected:
            messagebox.showinfo(core.APP_NAME, "Pilih dulu halaman yang ingin diekstrak.", parent=self)
            return
        base = os.path.splitext(os.path.basename(self.pages[min(self.selected)].src))[0]
        out = self._ask_out(f"{base}_ekstrak.pdf")
        if out:
            self._run_build(self._snapshot(sorted(self.selected)), out)

    def _busy(self, on: bool, text: str = ""):
        if on:
            self.progress.pack(fill="x", pady=(6, 0))
            self.progress.configure(value=0)
            self.status.configure(text=text)
        else:
            self.progress.pack_forget()
            self._update_status()

    def _on_progress(self, info):
        done, total, msg = info
        self.progress.configure(maximum=max(total, 1), value=done)
        self.status.configure(text=msg)

    def _run_build(self, refs, out):
        if self.app.worker.busy:
            return
        self._busy(True, "Menyimpan…")

        def job(progress, cancel):
            return core.build_pdf(refs, out, progress, cancel)

        def done(n):
            self._busy(False)
            if messagebox.askyesno(core.APP_NAME, f"{n} halaman tersimpan di:\n{out}\n\nBuka foldernya?",
                                   parent=self):
                open_in_explorer(os.path.dirname(out))

        def err(e):
            self._busy(False)
            show_error(self, "Gagal menyimpan.", e)

        self.app.worker.run(job, done, err, self._on_progress, lambda _: self._busy(False))

    def split_dialog(self):
        if not self.pages:
            messagebox.showinfo(core.APP_NAME, "Ruang kerja masih kosong. Tambahkan PDF terlebih dahulu.",
                                parent=self)
            return
        SplitDialog(self)

    def run_split(self, groups, folder, base):
        refs = self._snapshot(range(len(self.pages)))
        self._busy(True, "Memisahkan…")

        def job(progress, cancel):
            return core.split_pages(refs, groups, folder, base, progress, cancel)

        def done(files):
            self._busy(False)
            if messagebox.askyesno(core.APP_NAME, f"{len(files)} berkas dibuat di:\n{folder}\n\nBuka foldernya?",
                                   parent=self):
                open_in_explorer(folder)

        def err(e):
            self._busy(False)
            show_error(self, "Gagal memisahkan.", e)

        self.app.worker.run(job, done, err, self._on_progress, lambda _: self._busy(False))


class SplitDialog(tk.Toplevel):
    def __init__(self, tab: PagesTab):
        super().__init__(tab, background=PAPER)
        self.tab = tab
        self.title("Pisahkan PDF")
        self.transient(tab.winfo_toplevel())
        self.resizable(False, False)
        n = len(tab.pages)
        frm = ttk.Frame(self, padding=16)
        frm.pack(fill="both", expand=True)
        ttk.Label(frm, text=f"Ruang kerja berisi {n} halaman. Urutan yang dipakai sama dengan yang tampil.").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
        self.mode = tk.StringVar(value="every")
        self.k = tk.IntVar(value=1)
        self.ranges = tk.StringVar(value=f"1-{max(1, n // 2)}, {min(n, n // 2 + 1)}-" if n > 1 else "1")
        ttk.Radiobutton(frm, text="Setiap", variable=self.mode, value="every").grid(row=1, column=0, sticky="w")
        ttk.Spinbox(frm, from_=1, to=max(1, n), textvariable=self.k, width=6).grid(row=1, column=1, sticky="w")
        ttk.Label(frm, text="halaman menjadi satu berkas").grid(row=1, column=2, sticky="w", padx=(6, 0))
        ttk.Radiobutton(frm, text="Berdasarkan rentang:", variable=self.mode, value="ranges").grid(
            row=2, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(frm, textvariable=self.ranges, width=28).grid(row=2, column=1, columnspan=2, sticky="we", pady=(8, 0))
        ttk.Label(frm, text="Contoh: 1-3, 4, 5-10, 11-   (setiap bagian yang dipisah koma menjadi satu berkas)",
                  style="Muted.TLabel").grid(row=3, column=0, columnspan=3, sticky="w", pady=(2, 0))
        first = tab.pages[0].src
        self.folder = tk.StringVar(value=os.path.join(os.path.dirname(first), "hasil_pisah"))
        self.base = tk.StringVar(value=os.path.splitext(os.path.basename(first))[0])
        ttk.Label(frm, text="Simpan ke folder:").grid(row=4, column=0, sticky="w", pady=(14, 0))
        ttk.Entry(frm, textvariable=self.folder, width=40).grid(row=4, column=1, sticky="we", pady=(14, 0))
        ttk.Button(frm, text="Pilih folder…", command=self._pick).grid(row=4, column=2, sticky="w", padx=6, pady=(14, 0))
        ttk.Label(frm, text="Awalan nama berkas:").grid(row=5, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(frm, textvariable=self.base, width=40).grid(row=5, column=1, sticky="we", pady=(8, 0))
        btns = ttk.Frame(frm)
        btns.grid(row=6, column=0, columnspan=3, sticky="e", pady=(18, 0))
        ttk.Button(btns, text="Batal", command=self.destroy).pack(side="right")
        ttk.Button(btns, text="Pisahkan sekarang", style="Accent.TButton", command=self._ok).pack(side="right", padx=6)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._ok())
        place_dialog(self)
        self.grab_set()
        self.focus_set()

    def _pick(self):
        d = filedialog.askdirectory(parent=self, initialdir=os.path.dirname(self.folder.get()))
        if d:
            self.folder.set(d)

    def _ok(self):
        n = len(self.tab.pages)
        try:
            if self.mode.get() == "every":
                groups = core.split_every(n, int(self.k.get()))
            else:
                groups = core.parse_ranges(self.ranges.get(), n)
        except (ValueError, tk.TclError) as e:
            messagebox.showerror(core.APP_NAME, str(e), parent=self)
            return
        base = self.base.get().strip() or "bagian"
        folder = self.folder.get().strip()
        if not folder:
            messagebox.showerror(core.APP_NAME, "Folder tujuan masih kosong.", parent=self)
            return
        self.destroy()
        self.tab.run_split(groups, folder, base)


class BatchTab(ttk.Frame):
    """Dasar tab yang memproses banyak berkas berurutan (Kompres, OCR)."""
    suffix = "_hasil"
    action_text = "Proses"
    empty_hint = ""

    def __init__(self, master, app: "App"):
        super().__init__(master, padding=(12, 10))
        self.app = app
        self.files: list[str] = []
        self.passwords: dict[str, Optional[str]] = {}
        self.cancel_event: Optional[threading.Event] = None
        self.last_folder: Optional[str] = None
        self._build()

    def _build(self):
        top = ttk.Frame(self)
        top.pack(fill="both", expand=False)
        left = ttk.Frame(top)
        left.pack(side="left", fill="both", expand=True)
        section_title(left, "1", "Berkas").pack(anchor="w", pady=(0, 6))
        holder = tk.Frame(left, background=SURFACE, highlightthickness=1, highlightbackground=EDGE)
        holder.pack(fill="both", expand=True)
        self.listbox = tk.Listbox(holder, height=8, selectmode="extended", activestyle="none",
                                  borderwidth=0, highlightthickness=2, highlightcolor=BRAND_DEEP,
                                  highlightbackground=SURFACE, background=SURFACE, foreground=INK,
                                  selectbackground=BRAND, selectforeground=INK, font=(UI_FONT, 10))
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<Delete>", lambda e: self.remove_selected())
        self.empty_lbl = tk.Label(holder, text=self.empty_hint, background=SURFACE, foreground=MUTED,
                                  font=(UI_FONT, 10), justify="center")
        lb = ttk.Frame(left)
        lb.pack(fill="x", pady=(8, 0))
        ttk.Button(lb, text="Tambah PDF…", command=self.add_files).pack(side="left")
        ttk.Button(lb, text="Buang yang dipilih", command=self.remove_selected).pack(side="left", padx=6)
        ttk.Button(lb, text="Kosongkan daftar", command=self.clear).pack(side="left")

        right = ttk.Frame(top)
        right.pack(side="left", fill="both", padx=(18, 0))
        section_title(right, "2", "Pengaturan").pack(anchor="w", pady=(0, 6))
        self.build_options(right)
        ttk.Separator(right).pack(fill="x", pady=10)
        self.out_mode = tk.StringVar(value="same")
        self.out_folder = tk.StringVar(value="")
        ttk.Radiobutton(right, text=f"Simpan di folder berkas asli (akhiran {self.suffix})",
                        variable=self.out_mode, value="same").pack(anchor="w")
        row = ttk.Frame(right)
        row.pack(anchor="w", fill="x", pady=(2, 0))
        ttk.Radiobutton(row, text="Simpan ke folder lain:", variable=self.out_mode, value="other").pack(side="left")
        ttk.Button(row, text="Pilih folder…", command=self.pick_folder).pack(side="left", padx=6)
        ttk.Label(right, textvariable=self.out_folder, style="Muted.TLabel",
                  wraplength=int(340 * self.app.scale)).pack(anchor="w")

        section_title(self, "3", "Jalankan").pack(anchor="w", pady=(14, 6))
        actions = ttk.Frame(self)
        actions.pack(fill="x", pady=(0, 6))
        self.run_btn = ttk.Button(actions, text=self.action_text, style="Accent.TButton", command=self.start)
        self.run_btn.pack(side="left")
        self.cancel_btn = ttk.Button(actions, text="Batalkan proses", command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=6)
        self.open_btn = ttk.Button(actions, text="Buka folder hasil", command=self.open_folder, state="disabled")
        self.open_btn.pack(side="left")
        self.progress = ttk.Progressbar(self, mode="determinate")
        self.progress.pack(fill="x")
        self.status = ttk.Label(self, text="Belum ada proses yang dijalankan.", style="Muted.TLabel")
        self.status.pack(fill="x", pady=(4, 6))
        self.log = tk.Text(self, height=8, wrap="word", state="disabled", background=SURFACE, foreground=INK,
                           relief="flat", highlightthickness=1, highlightbackground=EDGE, takefocus=0,
                           font=(UI_FONT, 10), padx=8, pady=6)
        self.log.pack(fill="both", expand=True)
        self._refresh_empty()

    def build_options(self, frame):
        pass

    def _refresh_empty(self):
        if self.files:
            self.empty_lbl.place_forget()
        else:
            self.empty_lbl.place(relx=0.5, rely=0.5, anchor="center")

    def add_files(self):
        paths = filedialog.askopenfilenames(title="Pilih PDF", filetypes=PDF_TYPES, parent=self)
        for p in paths:
            p = os.path.abspath(p)
            if p in self.files:
                continue
            ok, pw = check_open(self, p)
            if ok:
                self.files.append(p)
                self.passwords[p] = pw
                self.listbox.insert("end", p)
        self._refresh_empty()

    def remove_selected(self):
        for i in reversed(self.listbox.curselection()):
            self.listbox.delete(i)
            self.files.pop(i)
        self._refresh_empty()

    def clear(self):
        self.listbox.delete(0, "end")
        self.files.clear()
        self._refresh_empty()

    def pick_folder(self):
        d = filedialog.askdirectory(parent=self)
        if d:
            self.out_folder.set(d)
            self.out_mode.set("other")

    def target_folder(self, src: str) -> str:
        if self.out_mode.get() == "other" and self.out_folder.get():
            return self.out_folder.get()
        return os.path.dirname(src)

    def write_log(self, text: str):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_running(self, on: bool):
        self.run_btn.configure(state="disabled" if on else "normal")
        self.cancel_btn.configure(state="normal" if on else "disabled")

    def cancel(self):
        if self.cancel_event:
            self.cancel_event.set()
            self.status.configure(text="Membatalkan setelah langkah yang sedang berjalan selesai…")

    def open_folder(self):
        if self.last_folder:
            open_in_explorer(self.last_folder)

    def start(self):
        if not self.files:
            messagebox.showinfo(core.APP_NAME, "Tambahkan dulu berkas PDF ke daftar.", parent=self)
            return
        if self.app.worker.busy:
            messagebox.showinfo(core.APP_NAME, "Masih ada proses lain yang berjalan. Tunggu sampai selesai.",
                                parent=self)
            return
        if self.out_mode.get() == "other" and not self.out_folder.get():
            messagebox.showinfo(core.APP_NAME, "Pilih dulu folder tujuan.", parent=self)
            return
        opts = self.collect_options()
        if opts is None:
            return
        jobs = [(f, self.passwords.get(f), self.target_folder(f)) for f in self.files]
        self.last_folder = jobs[0][2]
        self.set_running(True)
        self.write_log(f"Mulai memproses {len(jobs)} berkas…")

        def job(progress, cancel):
            results = []
            for n, (src, pw, folder) in enumerate(jobs, start=1):
                if cancel.is_set():
                    raise core.Dibatalkan()

                def sub(done, total, msg, n=n):
                    progress(done, total, f"Berkas {n} dari {len(jobs)} · {msg}")
                progress(0, 1, f"Berkas {n} dari {len(jobs)} · {os.path.basename(src)}")
                try:
                    res = self.process(src, pw, folder, opts, sub, cancel)
                    self.app.worker.q.put((self.write_log, self.describe(res)))
                    results.append(res)
                except core.Dibatalkan:
                    raise
                except Exception as e:  # noqa: BLE001
                    log_error(traceback.format_exc())
                    self.app.worker.q.put((self.write_log, f"GAGAL  {os.path.basename(src)}: {e}"))
            return results

        def done(results):
            self.set_running(False)
            self.progress.configure(maximum=1, value=1)
            failed = len(jobs) - len(results)
            msg = f"Selesai: {len(results)} dari {len(jobs)} berkas berhasil diproses."
            if failed:
                msg += f" {failed} berkas gagal; alasannya tercatat di daftar di bawah."
            self.status.configure(text=msg)
            self.open_btn.configure(state="normal")

        def err(e):
            self.set_running(False)
            self.status.configure(text="Proses berhenti karena galat.")
            show_error(self, "Proses gagal.", e)

        def cancelled(_):
            self.set_running(False)
            self.status.configure(text="Dibatalkan. Berkas yang sudah selesai tetap tersimpan.")
            self.write_log("Proses dibatalkan oleh pengguna.")

        def on_progress(info):
            done_, total, msg = info
            self.progress.configure(maximum=max(total, 1), value=done_)
            self.status.configure(text=msg)

        self.cancel_event = self.app.worker.run(job, done, err, on_progress, cancelled)

    def collect_options(self):
        return {}

    def process(self, src, pw, folder, opts, progress, cancel):
        raise NotImplementedError

    def describe(self, res) -> str:
        return str(res)


class CompressTab(BatchTab):
    suffix = "_kompres"
    action_text = "Kompres berkas"
    empty_hint = "Belum ada berkas.\nKlik \"Tambah PDF…\" untuk memilih PDF yang ingin dikecilkan."

    def build_options(self, frame):
        ttk.Label(frame, text="Tingkat kompresi").pack(anchor="w")
        self.preset = tk.StringVar(value="sedang")
        for key, p in core.COMPRESS_PRESETS.items():
            ttk.Radiobutton(frame, text=p["label"], variable=self.preset, value=key).pack(anchor="w", pady=1)
        self.gray = tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text="Ubah gambar menjadi abu-abu (lebih kecil lagi)",
                        variable=self.gray).pack(anchor="w", pady=(8, 0))
        ttk.Label(frame, text="Berkas asli tidak diubah. Bila hasilnya tidak lebih kecil,\n"
                              "berkas baru tidak dibuat.", style="Muted.TLabel").pack(anchor="w", pady=(6, 0))

    def collect_options(self):
        return {"preset": self.preset.get(), "gray": self.gray.get()}

    def process(self, src, pw, folder, opts, progress, cancel):
        progress(0, 1, f"Mengompres {os.path.basename(src)}…")
        out = core.suffixed_path(src, self.suffix, folder)
        res = core.compress_pdf(src, out, opts["preset"], opts["gray"], pw)
        progress(1, 1, "Selesai")
        return res

    def describe(self, r: core.CompressResult) -> str:
        name = os.path.basename(r.src)
        if r.out is None:
            return f"LEWAT  {name}: sudah optimal ({core.human_size(r.before)}), tidak ada berkas baru."
        return (f"OK  {name}: {core.human_size(r.before)} → {core.human_size(r.after)} "
                f"(hemat {r.saved_pct:.0f}%) → {os.path.basename(r.out)}")


LANG_LABELS = {"ind+eng": "Indonesia + Inggris", "ind": "Indonesia", "eng": "Inggris"}


class OcrTab(BatchTab):
    suffix = "_ocr"
    action_text = "Baca teks dengan OCR"
    empty_hint = "Belum ada berkas.\nKlik \"Tambah PDF…\" untuk memilih PDF hasil scan."

    def build_options(self, frame):
        langs = core.available_ocr_languages()
        options = [c for c in ("ind+eng", "ind", "eng") if all(l in langs for l in c.split("+"))]
        options += [l for l in langs if l not in ("ind", "eng")]
        self.lang_map = {LANG_LABELS.get(o, o): o for o in options}
        ttk.Label(frame, text="Bahasa dokumen").pack(anchor="w")
        self.lang = tk.StringVar(value=next(iter(self.lang_map), ""))
        ttk.Combobox(frame, textvariable=self.lang, values=list(self.lang_map), state="readonly",
                     width=26).pack(anchor="w", pady=(2, 0))
        if not options:
            ttk.Label(frame, text="Data bahasa OCR tidak ditemukan di folder tessdata.\n"
                                  "Salin berkas ind.traineddata ke folder itu.",
                      style="Danger.TLabel").pack(anchor="w")
        ttk.Label(frame, text="Ketajaman baca").pack(anchor="w", pady=(10, 0))
        self.dpi = tk.IntVar(value=300)
        ttk.Radiobutton(frame, text="300 dpi: lebih akurat (disarankan)", variable=self.dpi, value=300).pack(anchor="w")
        ttk.Radiobutton(frame, text="200 dpi: lebih cepat", variable=self.dpi, value=200).pack(anchor="w")
        ttk.Label(frame, text="Hanya halaman tanpa teks (hasil scan) yang dibaca.\n"
                              "Gambar asli tidak diubah; teks tak terlihat ditambahkan\n"
                              "sehingga isi PDF bisa dicari dan disalin.",
                  style="Muted.TLabel").pack(anchor="w", pady=(6, 0))

    def collect_options(self):
        lang = self.lang_map.get(self.lang.get())
        if not lang:
            messagebox.showerror(core.APP_NAME, "Data bahasa OCR tidak tersedia.", parent=self)
            return None
        return {"lang": lang, "dpi": self.dpi.get()}

    def process(self, src, pw, folder, opts, progress, cancel):
        out = core.suffixed_path(src, self.suffix, folder)
        return core.ocr_pdf(src, out, opts["lang"], opts["dpi"], pw, progress, cancel)

    def describe(self, r: core.OcrResult) -> str:
        name = os.path.basename(r.src)
        if not r.out:
            return f"LEWAT  {name}: semua halaman sudah berisi teks, tidak perlu OCR."
        return (f"OK  {name}: {r.pages_ocr} halaman dibaca ({r.words} kata), "
                f"{r.pages_skipped} halaman dilewati → {os.path.basename(r.out)}")


KIND_LABELS = {k: v[0] for k, v in core.REDACTION_PATTERNS.items()}
KIND_LABELS["frasa"] = "Kata/frasa"


class RedactTab(ttk.Frame):
    def __init__(self, master, app: "App"):
        super().__init__(master, padding=(12, 10))
        self.app = app
        self.session: Optional[core.RedactionSession] = None
        self.session_key = None
        self.src: Optional[str] = None
        self.password: Optional[str] = None
        self.temuan: list[core.Temuan] = []
        self.checked: list[bool] = []
        self.areas: dict[int, list[pymupdf.Rect]] = {}
        self.cancel_event = None
        self._build()

    def _build(self):
        s = self.app.scale
        left = ttk.Frame(self)
        left.pack(side="left", fill="y")
        right = ttk.Frame(self)
        right.pack(side="left", fill="both", expand=True, padx=(20, 0))

        section_title(left, "1", "Berkas").pack(anchor="w")
        self.src_var = tk.StringVar(value="Belum ada berkas yang dipilih.")
        ttk.Label(left, textvariable=self.src_var, style="Muted.TLabel",
                  wraplength=int(300 * s)).pack(anchor="w", pady=(4, 0))
        ttk.Button(left, text="Pilih PDF…", command=self.pick).pack(anchor="w", pady=(6, 0))
        self.ocr_first = tk.BooleanVar(value=True)
        ttk.Checkbutton(left, text="Baca halaman hasil scan dengan OCR dulu",
                        variable=self.ocr_first).pack(anchor="w", pady=(6, 0))

        section_title(left, "2", "Yang dicari").pack(anchor="w", pady=(16, 4))
        self.pattern_vars = {}
        for key, (label, _rx) in core.REDACTION_PATTERNS.items():
            v = tk.BooleanVar(value=True)
            self.pattern_vars[key] = v
            ttk.Checkbutton(left, text=label, variable=v).pack(anchor="w", pady=1)
        ttk.Label(left, text="Kata atau frasa lain, satu per baris\n(misalnya nama wajib pajak atau alamat):").pack(
            anchor="w", pady=(8, 4))
        self.phrases = tk.Text(left, height=4, width=34, wrap="word", background=SURFACE, foreground=INK,
                               insertbackground=INK, relief="flat", highlightthickness=2,
                               highlightbackground=EDGE, highlightcolor=BRAND_DEEP,
                               font=(UI_FONT, 10), padx=6, pady=4)
        self.phrases.pack(fill="x")
        tab_moves_focus(self.phrases)
        self.find_btn = ttk.Button(left, text="Cari data sensitif", style="Accent.TButton", command=self.find)
        self.find_btn.pack(anchor="w", pady=(10, 0))

        # Langkah 3 diletakkan di bawah daftar temuan agar panel kiri muat di layar 1366x768.
        apply_box = ttk.Frame(right)
        apply_box.pack(side="bottom", fill="x", pady=(12, 0))
        section_title(apply_box, "3", "Terapkan").pack(anchor="w")
        self.scrub = tk.BooleanVar(value=True)
        ttk.Checkbutton(apply_box, text="Hapus juga metadata dan data tersembunyi (penulis, judul, lampiran, JavaScript)",
                        variable=self.scrub).pack(anchor="w", pady=(4, 0))
        self.apply_btn = ttk.Button(apply_box, text="Terapkan redaksi dan simpan…", style="Accent.TButton",
                                    command=self.apply, state="disabled")
        self.apply_btn.pack(anchor="w", pady=(6, 0))
        ttk.Label(apply_box, style="Muted.TLabel",
                  text="Redaksi bersifat permanen pada berkas hasil: teks dan gambar di bawah kotak hitam dihapus. "
                       "Berkas asli tidak diubah.").pack(anchor="w", pady=(4, 0))

        ttk.Label(right, text="Temuan", style="Section.TLabel").pack(anchor="w")
        ttk.Label(right, style="Muted.TLabel",
                  text="Klik baris, atau tekan Spasi/Enter, untuk memilih atau membatalkan redaksinya.").pack(
            anchor="w", pady=(2, 4))
        cols = ("pilih", "hal", "jenis", "teks")
        body = ttk.Frame(right)
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(body, columns=cols, show="headings", selectmode="browse", cursor="hand2")
        for c, t, w in (("pilih", "Redaksi", 80), ("hal", "Hal.", 50), ("jenis", "Jenis", 190), ("teks", "Teks", 320)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=int(w * s), anchor="center" if c in ("pilih", "hal") else "w",
                             stretch=(c == "teks"))
        self.tree.tag_configure("off", foreground=MUTED)
        vs = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.tree.bind("<ButtonRelease-1>", self.toggle_row)
        self.tree.bind("<space>", self.toggle_row)
        self.tree.bind("<Return>", self.toggle_row)
        self.empty_lbl = tk.Label(body, background=SURFACE, foreground=MUTED, font=(UI_FONT, 10),
                                  justify="center", wraplength=int(420 * s))

        rb = ttk.Frame(right)
        rb.pack(fill="x", pady=(8, 0))
        ttk.Button(rb, text="Pilih semua", command=lambda: self.set_all(True)).pack(side="left")
        ttk.Button(rb, text="Batalkan semua", command=lambda: self.set_all(False)).pack(side="left", padx=6)
        self.area_btn = ttk.Button(rb, text="Tandai area manual…", command=self.open_areas, state="disabled")
        self.area_btn.pack(side="left", padx=(18, 0))
        self.summary = ttk.Label(right, text="")
        self.summary.pack(fill="x", pady=(8, 0))
        self.progress = ttk.Progressbar(right, mode="determinate")
        self.progress.pack(fill="x", pady=(6, 0))
        self.status = ttk.Label(right, text="", style="Muted.TLabel", wraplength=int(600 * s))
        self.status.pack(fill="x", pady=(4, 0))
        self._show_empty("Belum ada pencarian.\nPilih berkas di langkah 1, tentukan yang dicari di langkah 2, "
                         "lalu klik \"Cari data sensitif\".")

    def _show_empty(self, text: Optional[str]):
        if text:
            self.empty_lbl.configure(text=text)
            self.empty_lbl.place(relx=0.5, rely=0.5, anchor="center")
        else:
            self.empty_lbl.place_forget()

    def pick(self):
        if self.app.worker.busy:
            return
        path = filedialog.askopenfilename(title="Pilih PDF", filetypes=PDF_TYPES, parent=self)
        if not path:
            return
        ok, pw = check_open(self, path)
        if ok:
            self.load(path, pw)

    def load(self, path: str, pw: Optional[str] = None):
        self._reset_session()
        self.src = os.path.abspath(path)
        self.password = pw
        self.src_var.set(self.src)
        self.temuan, self.checked, self.areas = [], [], {}
        self._fill_tree()
        self._show_empty("Berkas siap. Tentukan yang dicari di langkah 2, lalu klik \"Cari data sensitif\".")
        self.status.configure(text="")

    def _reset_session(self):
        if self.session:
            self.session.close()
        self.session = None
        self.session_key = None

    def _set_busy(self, on: bool):
        self.find_btn.configure(state="disabled" if on else "normal")
        self.apply_btn.configure(state="disabled" if on or not self.session else "normal")
        self.area_btn.configure(state="disabled" if on or not self.session else "normal")

    def _on_progress(self, info):
        done, total, msg = info
        self.progress.configure(maximum=max(total, 1), value=done)
        self.status.configure(text=msg)

    def find(self):
        if not self.src:
            messagebox.showinfo(core.APP_NAME, "Pilih dulu berkas PDF di langkah 1.", parent=self)
            return
        if self.app.worker.busy:
            return
        keys = [k for k, v in self.pattern_vars.items() if v.get()]
        phrases = [l.strip() for l in self.phrases.get("1.0", "end").splitlines() if l.strip()]
        if not keys and not phrases:
            messagebox.showinfo(core.APP_NAME, "Centang minimal satu jenis data atau isi kata/frasa.", parent=self)
            return
        want_ocr = self.ocr_first.get()
        lang = "ind+eng"
        if want_ocr:
            have = core.available_ocr_languages()
            lang = "+".join(l for l in ("ind", "eng") if l in have)
            if not lang:
                messagebox.showerror(core.APP_NAME, "Data bahasa OCR tidak ditemukan di folder tessdata.", parent=self)
                return
        key = (self.src, want_ocr)
        if not (self.session is not None and self.session_key == key):
            self._reset_session()
            self.areas = {}
        src, pw = self.src, self.password
        holder = {"s": self.session}
        self._set_busy(True)
        self._show_empty("Sedang mencari… Halaman hasil scan dibaca dengan OCR lebih dulu, "
                         "jadi prosesnya bisa memakan waktu.")

        def job(progress, cancel):
            s = holder["s"]
            if s is None:
                s = core.RedactionSession(src, pw)
                holder["s"] = s
                if want_ocr and s.pages_without_text() > 0:
                    s.run_ocr(lang, 300, progress, cancel)
            found = s.find(keys, phrases, progress, cancel)
            return s, found, s.pages_without_text()

        def done(res):
            s, found, no_text = res
            self.session, self.session_key = s, key
            self.temuan = found
            self.checked = [True] * len(found)
            self._fill_tree()
            self._set_busy(False)
            msg = f"Ditemukan {len(found)} temuan."
            if s.ocr_pages:
                msg += f" {s.ocr_pages} halaman hasil scan sudah dibaca dengan OCR."
            if no_text:
                msg += (f" Perhatian: {no_text} halaman tetap tanpa teks, sehingga isinya tidak bisa dicari."
                        " Pakai \"Tandai area manual…\" untuk halaman tersebut.")
            self.status.configure(text=msg)
            if not found:
                self._show_empty("Tidak ada temuan untuk pilihan ini.\nCoba tambahkan kata atau frasa di langkah 2, "
                                 "atau tandai area secara manual.")

        def release(_=None):
            s = holder["s"]
            if s is not None and s is not self.session:
                s.close()
            self._set_busy(False)

        def err(e):
            release()
            self._show_empty("Pencarian gagal. Periksa pesan galat, lalu coba lagi.")
            show_error(self, "Pencarian gagal.", e)

        def cancelled(_):
            release()
            self._show_empty("Pencarian dibatalkan.")
            self.status.configure(text="")

        self.cancel_event = self.app.worker.run(job, done, err, self._on_progress, cancelled)

    def _fill_tree(self):
        self.tree.delete(*self.tree.get_children())
        for i, t in enumerate(self.temuan):
            self.tree.insert("", "end", iid=str(i), tags=() if self.checked[i] else ("off",), values=(
                "Ya" if self.checked[i] else "Tidak", t.page + 1, KIND_LABELS.get(t.kind, t.kind), t.text))
        if self.temuan:
            self._show_empty(None)
        self._update_summary()

    def _update_summary(self):
        if not self.session:
            self.summary.configure(text="")
            return
        n_sel = sum(self.checked)
        n_area = sum(len(v) for v in self.areas.values())
        self.summary.configure(text=f"{n_sel} dari {len(self.temuan)} temuan akan diredaksi · {n_area} area manual")

    def toggle_row(self, e=None):
        if e is not None and getattr(e, "num", None) == 1:
            if self.tree.identify_region(e.x, e.y) != "cell":
                return
            row = self.tree.identify_row(e.y)
            if not row:
                return
            sel = (row,)
        else:
            sel = self.tree.selection()
        if not sel:
            return "break"
        i = int(sel[0])
        self.checked[i] = not self.checked[i]
        self.tree.set(sel[0], "pilih", "Ya" if self.checked[i] else "Tidak")
        self.tree.item(sel[0], tags=() if self.checked[i] else ("off",))
        self._update_summary()
        return "break"

    def set_all(self, value: bool):
        self.checked = [value] * len(self.temuan)
        self._fill_tree()

    def open_areas(self):
        if not self.session or self.app.worker.busy:
            return
        chosen = [t for t, c in zip(self.temuan, self.checked) if c]
        AreaWindow(self, self.session.doc, self.areas, chosen, on_close=self._update_summary)

    def apply(self):
        if not self.session or self.app.worker.busy:
            return
        chosen = [t for t, c in zip(self.temuan, self.checked) if c]
        if not chosen and not any(self.areas.values()):
            messagebox.showinfo(core.APP_NAME, "Belum ada temuan yang dipilih atau area yang ditandai.", parent=self)
            return
        base = os.path.splitext(os.path.basename(self.src))[0]
        out = filedialog.asksaveasfilename(parent=self, title="Simpan hasil redaksi", defaultextension=".pdf",
                                           initialdir=os.path.dirname(self.src), initialfile=f"{base}_redaksi.pdf",
                                           filetypes=PDF_TYPES)
        if not out:
            return
        if same_file(out, self.src):
            messagebox.showwarning(core.APP_NAME, "Simpan dengan nama lain agar berkas asli tetap utuh.", parent=self)
            return
        session, areas, scrub = self.session, {k: list(v) for k, v in self.areas.items()}, self.scrub.get()
        self._set_busy(True)

        def job(progress, cancel):
            boxes = session.apply_and_save(chosen, areas, out, scrub, progress)
            return boxes, core.verify_redaction(out, chosen)

        def done(res):
            boxes, left = res
            # Dokumen kerja sudah berubah oleh redaksi, jadi sesi berikutnya harus mulai dari berkas asli.
            self._reset_session()
            self.temuan, self.checked, self.areas = [], [], {}
            self._fill_tree()
            self._set_busy(False)
            self._show_empty("Redaksi sudah diterapkan dan disimpan.\nUntuk meredaksi lagi, klik "
                             "\"Cari data sensitif\" atau pilih berkas lain.")
            if left:
                self.status.configure(text="Redaksi disimpan, tetapi sebagian teks masih terbaca. Lihat peringatan.")
                messagebox.showwarning(core.APP_NAME,
                                       "Redaksi disimpan, tetapi teks berikut masih terbaca di berkas hasil:\n\n"
                                       + "\n".join(left[:15]) + "\n\nTandai area manual untuk bagian tersebut "
                                       "lalu simpan ulang.", parent=self)
            else:
                self.status.configure(text=f"Selesai: {boxes} kotak redaksi diterapkan. Pemeriksaan ulang lulus: "
                                           f"teks yang diredaksi tidak lagi terbaca di berkas hasil.")
                if messagebox.askyesno(core.APP_NAME,
                                       f"Redaksi berhasil ({boxes} kotak) dan sudah diperiksa ulang.\n\n"
                                       f"Berkas hasil:\n{out}\n\nBuka berkas hasilnya?", parent=self):
                    open_in_explorer(out)

        def err(e):
            self._reset_session()
            self._set_busy(False)
            self._show_empty("Redaksi gagal. Klik \"Cari data sensitif\" untuk memulai ulang.")
            show_error(self, "Redaksi gagal. Ulangi pencarian sebelum mencoba lagi.", e)

        self.cancel_event = self.app.worker.run(job, done, err, self._on_progress, lambda _: self._set_busy(False))


class AreaWindow(tk.Toplevel):
    """Penampil halaman untuk menandai area redaksi dengan mouse atau satu halaman penuh."""

    def __init__(self, tab: RedactTab, doc: pymupdf.Document, areas: dict, temuan, on_close):
        super().__init__(tab, background=PAPER)
        self.tab, self.doc, self.areas, self.on_close_cb = tab, doc, areas, on_close
        self.temuan_by_page: dict[int, list[pymupdf.Rect]] = {}
        for t in temuan:
            self.temuan_by_page.setdefault(t.page, []).extend(t.rects)
        s = tab.app.scale
        self.title("Tandai area redaksi")
        self._size = (min(int(940 * s), self.winfo_screenwidth() - 40), min(int(800 * s), self.winfo_screenheight() - 80))
        self.geometry(f"{self._size[0]}x{self._size[1]}")
        self.transient(tab.winfo_toplevel())
        self.pno = 0
        self.zoom = 1.0
        self.photo = None
        self.drag = None
        self.temp = None
        self.item_map: dict[int, int] = {}

        bar = ttk.Frame(self, padding=(10, 8))
        bar.pack(fill="x")
        ttk.Button(bar, text="« Halaman sebelumnya", command=lambda: self.go(-1)).pack(side="left")
        self.page_lbl = ttk.Label(bar, text="", width=24, anchor="center")
        self.page_lbl.pack(side="left", padx=8)
        ttk.Button(bar, text="Halaman berikutnya »", command=lambda: self.go(1)).pack(side="left")
        ttk.Button(bar, text="Selesai", style="Accent.TButton", command=self.close).pack(side="right")
        bar2 = ttk.Frame(self, padding=(10, 0))
        bar2.pack(fill="x")
        ttk.Button(bar2, text="Hitamkan seluruh halaman ini", command=self.whole_page).pack(side="left")
        ttk.Button(bar2, text="Hapus area di halaman ini", command=self.clear_page).pack(side="left", padx=6)
        ttk.Label(self, padding=(10, 6), style="Muted.TLabel",
                  text="Tarik mouse untuk menandai area yang akan dihitamkan; klik kanan pada kotak merah untuk "
                       "menghapusnya. Garis jingga adalah temuan otomatis yang sudah dipilih. Papan ketik: panah "
                       "kiri/kanan berganti halaman, Esc menutup jendela.",
                  wraplength=int(900 * s)).pack(fill="x")
        self.canvas = tk.Canvas(self, background="#5B6656", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.canvas.bind("<Configure>", lambda e: self.after_idle(self.render))
        self.canvas.bind("<Button-1>", self.on_press)
        self.canvas.bind("<B1-Motion>", self.on_motion)
        self.canvas.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<Button-3>", self.on_right)
        self.bind("<Left>", lambda e: self.go(-1))
        self.bind("<Right>", lambda e: self.go(1))
        self.bind("<Prior>", lambda e: self.go(-1))
        self.bind("<Next>", lambda e: self.go(1))
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)
        place_dialog(self, size=self._size)
        self.grab_set()
        self.focus_set()

    def go(self, step):
        new = max(0, min(self.doc.page_count - 1, self.pno + step))
        if new != self.pno:
            self.pno = new
            self.render()

    def render(self):
        c = self.canvas
        cw, ch = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        page = self.doc[self.pno]
        disp = page.rect
        self.zoom = min((cw - 24) / disp.width, (ch - 24) / disp.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(self.zoom, self.zoom), alpha=False)
        self.photo = ImageTk.PhotoImage(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
        c.delete("all")
        self.ox = (cw - pix.width) // 2
        self.oy = (ch - pix.height) // 2
        c.create_image(self.ox, self.oy, image=self.photo, anchor="nw")
        for r in self.temuan_by_page.get(self.pno, []):
            c.create_rectangle(*self._to_canvas(core.page_rect_to_display(page, r)), outline=FOUND, width=2)
        self.item_map.clear()
        for i, r in enumerate(self.areas.get(self.pno, [])):
            item = c.create_rectangle(*self._to_canvas(core.page_rect_to_display(page, r)), outline=DANGER,
                                      width=2, fill="black", stipple="gray50")
            self.item_map[item] = i
        n_area = len(self.areas.get(self.pno, []))
        self.page_lbl.configure(text=f"Halaman {self.pno + 1} dari {self.doc.page_count}"
                                     + (f" · {n_area} area" if n_area else ""))

    def _to_canvas(self, r: pymupdf.Rect):
        return (self.ox + r.x0 * self.zoom, self.oy + r.y0 * self.zoom,
                self.ox + r.x1 * self.zoom, self.oy + r.y1 * self.zoom)

    def on_press(self, e):
        self.drag = (e.x, e.y)
        self.temp = self.canvas.create_rectangle(e.x, e.y, e.x, e.y, outline=DANGER, width=2, dash=(4, 2))

    def on_motion(self, e):
        if self.drag and self.temp:
            self.canvas.coords(self.temp, self.drag[0], self.drag[1], e.x, e.y)

    def on_release(self, e):
        if not self.drag:
            return
        x0, y0 = self.drag
        self.canvas.delete(self.temp)
        self.drag = self.temp = None
        if abs(e.x - x0) < 4 or abs(e.y - y0) < 4:
            return
        page = self.doc[self.pno]
        disp = pymupdf.Rect(
            (min(x0, e.x) - self.ox) / self.zoom, (min(y0, e.y) - self.oy) / self.zoom,
            (max(x0, e.x) - self.ox) / self.zoom, (max(y0, e.y) - self.oy) / self.zoom,
        ) & page.rect
        if disp.is_empty:
            return
        self.areas.setdefault(self.pno, []).append(core.display_rect_to_page(page, disp))
        self.render()

    def on_right(self, e):
        items = self.canvas.find_overlapping(e.x - 2, e.y - 2, e.x + 2, e.y + 2)
        for item in reversed(items):
            if item in self.item_map:
                del self.areas[self.pno][self.item_map[item]]
                if not self.areas[self.pno]:
                    del self.areas[self.pno]
                self.render()
                return

    def whole_page(self):
        page = self.doc[self.pno]
        self.areas[self.pno] = [core.display_rect_to_page(page, page.rect)]
        self.render()

    def clear_page(self):
        self.areas.pop(self.pno, None)
        self.render()

    def close(self):
        self.grab_release()
        self.destroy()
        self.on_close_cb()


class AboutTab(ttk.Frame):
    def __init__(self, master, app: "App"):
        super().__init__(master, padding=(18, 14))
        wrap = int(760 * app.scale)
        langs = ", ".join(core.available_ocr_languages()) or "tidak ada"
        section_title(self, "", f"{core.APP_NAME} vers. {core.APP_VERSION}").pack(anchor="w")
        blocks = [
            ("Privasi", "Aplikasi ini bekerja sepenuhnya di komputer ini. Tidak ada berkas, teks, atau data lain "
                        "yang dikirim ke internet, dan aplikasi tidak memeriksa pembaruan secara otomatis."),
            ("Lokasi berkas pendukung", f"Data bahasa OCR terpasang: {langs}\nFolder data OCR: {core.tessdata_dir()}\n"
                                        f"Catatan galat: {os.path.join(log_dir(), 'galat.log')}"),
            ("Memeriksa hasil redaksi", "Buka berkas hasil, blok area yang dihitamkan, salin, lalu tempel ke Notepad. "
                                        "Bila tidak ada teks yang muncul, redaksi sudah benar."),
            ("Komponen pihak ketiga",
             f"PyMuPDF {getattr(pymupdf, 'pymupdf_version', '')} dan MuPDF {getattr(pymupdf, 'mupdf_version', '')} "
             "(lisensi AGPL-3.0, Artifex Software). Mesin OCR Tesseract di dalam MuPDF beserta data bahasanya "
             "(lisensi Apache-2.0). Pillow (lisensi HPND)."),
        ]
        for title, text in blocks:
            ttk.Label(self, text=title, font=(UI_FONT, 10, "bold")).pack(anchor="w", pady=(14, 2))
            ttk.Label(self, text=text, justify="left", wraplength=wrap).pack(anchor="w")


class ToolWindow(tk.Toplevel):
    """Jendela terpisah untuk alat banyak berkas (gabung, kompres, OCR, redaksi)."""

    def __init__(self, app, title: str, panel_cls, width=1100, height=720):
        super().__init__(app.root, background=PAPER)
        self.app = app
        self.title(f"{title} · {core.APP_NAME}")
        s = app.scale
        size = (min(int(width * s), self.winfo_screenwidth() - 40), min(int(height * s), self.winfo_screenheight() - 80))
        self.panel = panel_cls(self, app)
        self.panel.pack(fill="both", expand=True)
        place_dialog(self, size=size)
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if self.app.worker.busy and not messagebox.askyesno(
                core.APP_NAME, "Masih ada proses berjalan. Tutup jendela ini?", parent=self):
            return
        self.destroy()


class Styler:
    """Gaya tema hijau untuk seluruh aplikasi."""

    def __init__(self, root: tk.Tk, scale: float):
        self.root = root
        self.scale = scale

    def apply(self):
        self._style()
        self._pointer_cursors()

    def _style(self):
        st = ttk.Style(self.root)
        # Tema clam dipakai di semua sistem agar warna identitas tampil konsisten;
        # tema bawaan Windows (vista) mengabaikan sebagian besar pengaturan warna.
        st.theme_use("clam")
        base = (UI_FONT, 10)
        st.configure(".", background=PAPER, foreground=INK, font=base, bordercolor=EDGE,
                     lightcolor=PAPER, darkcolor=PAPER, troughcolor=SUNKEN, focuscolor=BRAND_DEEP,
                     selectbackground=BRAND, selectforeground=INK, fieldbackground=SURFACE,
                     insertcolor=INK)
        st.configure("TFrame", background=PAPER)
        st.configure("TLabel", background=PAPER, foreground=INK)
        st.configure("Muted.TLabel", foreground=MUTED)
        st.configure("Danger.TLabel", foreground=DANGER)
        st.configure("Section.TLabel", foreground=HEADING, font=(UI_FONT, 11, "bold"))

        st.configure("TButton", background=SURFACE, foreground=INK, bordercolor=EDGE,
                     lightcolor=SURFACE, darkcolor=SURFACE, padding=(12, 6), relief="raised")
        st.map("TButton",
               background=[("disabled", DISABLED_BG), ("pressed", "#DCEBCF"), ("active", "#EEF6E6")],
               foreground=[("disabled", DISABLED_FG)],
               bordercolor=[("focus", BRAND_DEEP), ("active", BRAND_DEEP)],
               relief=[("pressed", "sunken")],
               # Tepi dalam ikut berwarna hijau tua saat fokus, sehingga cincin fokus terlihat tebal.
               lightcolor=[("focus", BRAND_DEEP), ("pressed", "#DCEBCF"), ("active", "#EEF6E6")],
               darkcolor=[("focus", BRAND_DEEP), ("pressed", "#DCEBCF"), ("active", "#EEF6E6")])
        st.configure("Accent.TButton", background=BRAND, foreground=INK, bordercolor=BRAND_DEEP,
                     lightcolor=BRAND, darkcolor=BRAND, font=(UI_FONT, 10, "bold"))
        st.map("Accent.TButton",
               background=[("disabled", DISABLED_BG), ("pressed", BRAND_PRESS), ("active", BRAND_HOVER)],
               foreground=[("disabled", DISABLED_FG)],
               bordercolor=[("disabled", EDGE), ("focus", INK)],
               relief=[("pressed", "sunken")],
               lightcolor=[("focus", INK), ("pressed", BRAND_PRESS), ("active", BRAND_HOVER)],
               darkcolor=[("focus", INK), ("pressed", BRAND_PRESS), ("active", BRAND_HOVER)])

        for w in ("TCheckbutton", "TRadiobutton"):
            st.configure(w, background=PAPER, foreground=INK, indicatorbackground=SURFACE,
                         indicatorforeground=BRAND_DEEP, indicatormargin=(0, 0, 6, 0), padding=(2, 3))
            st.map(w, background=[("focus", BRAND_TINT), ("active", PAPER)],
                   indicatorbackground=[("pressed", BRAND_TINT), ("selected", SURFACE)],
                   foreground=[("disabled", DISABLED_FG)])

        st.configure("TEntry", fieldbackground=SURFACE, bordercolor=EDGE, lightcolor=SURFACE, padding=4)
        st.map("TEntry", bordercolor=[("focus", BRAND_DEEP)], lightcolor=[("focus", BRAND_DEEP)])
        st.configure("TSpinbox", fieldbackground=SURFACE, bordercolor=EDGE, arrowcolor=INK, padding=3)
        st.map("TSpinbox", bordercolor=[("focus", BRAND_DEEP)])
        st.configure("TCombobox", fieldbackground=SURFACE, background=SURFACE, bordercolor=EDGE,
                     arrowcolor=INK, padding=3)
        st.map("TCombobox", fieldbackground=[("readonly", SURFACE)], bordercolor=[("focus", BRAND_DEEP)],
               selectbackground=[("readonly", SURFACE)], selectforeground=[("readonly", INK)])
        self.root.option_add("*TCombobox*Listbox.background", SURFACE)
        self.root.option_add("*TCombobox*Listbox.selectBackground", BRAND)
        self.root.option_add("*TCombobox*Listbox.selectForeground", INK)

        st.configure("TNotebook", background=PAPER, bordercolor=EDGE, tabmargins=(0, 0, 0, 0))
        st.configure("TNotebook.Tab", background=SUNKEN, foreground=INK, padding=(16, 7),
                     bordercolor=EDGE, lightcolor=SUNKEN)
        st.map("TNotebook.Tab",
               background=[("selected", BRAND), ("active", "#DCEFCB")],
               lightcolor=[("selected", BRAND)],
               bordercolor=[("selected", BRAND_DEEP)],
               expand=[("selected", (0, 3, 0, 0))],
               font=[("selected", (UI_FONT, 10, "bold"))])

        st.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=INK,
                     bordercolor=EDGE, rowheight=int(24 * self.scale))
        st.map("Treeview", background=[("selected", BRAND)], foreground=[("selected", INK)])
        st.configure("Treeview.Heading", background=SUNKEN, foreground=INK, bordercolor=EDGE,
                     font=(UI_FONT, 10, "bold"), padding=(6, 4))
        st.map("Treeview.Heading", background=[("active", "#DCEFCB")])

        st.configure("Horizontal.TProgressbar", background=BRAND_DEEP, troughcolor=SUNKEN,
                     bordercolor=EDGE, lightcolor=BRAND_DEEP, darkcolor=BRAND_DEEP)
        st.configure("TScrollbar", background=SUNKEN, troughcolor=PAPER, bordercolor=EDGE, arrowcolor=INK)
        st.map("TScrollbar", background=[("active", "#DCEFCB")])
        st.configure("TSeparator", background=EDGE)

    def _pointer_cursors(self):
        """Kursor tangan untuk kontrol yang bisa diklik, kursor larangan untuk yang nonaktif."""
        blocked = "no" if IS_WIN else "arrow"

        def on_enter(e):
            w = e.widget
            try:
                w.configure(cursor=blocked if w.instate(["disabled"]) else "hand2")
            except (tk.TclError, AttributeError):
                pass
        for cls in ("TButton", "TCheckbutton", "TRadiobutton", "TCombobox", "TNotebook", "TSpinbox",
                    "TMenubutton"):
            self.root.bind_class(cls, "<Enter>", on_enter, add="+")
