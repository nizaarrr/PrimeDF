"""Kotak penyunting teks kaya untuk mode Edit: setiap karakter membawa satu gaya (huruf, ukuran,
tebal, miring, warna, garis bawah, coret, stabilo, superskrip, subskrip), dan setiap baris
adalah satu paragraf dengan perataannya sendiri. Isinya dibaca dan ditulis sebagai E.Para."""
from __future__ import annotations

from dataclasses import replace
from typing import Callable, Optional

import tkinter as tk
from tkinter import font as tkfont

import editing as E
from panels import BRAND, BRAND_DEEP, BRAND_TINT, INK, SURFACE

ALIGN_TK = {0: "left", 1: "center", 2: "right", 3: "left"}  # Tk tidak punya rata kanan-kiri


class RichEditor(tk.Text):
    def __init__(self, master, zoom: float, block: E.TextBlock, on_state: Optional[Callable] = None):
        super().__init__(master, wrap="word", borderwidth=0, padx=0, pady=0, highlightthickness=2,
                         highlightcolor=BRAND_DEEP, highlightbackground=BRAND_DEEP, background=SURFACE,
                         insertbackground=INK, insertwidth=2, undo=True, relief="flat", spacing1=0,
                         selectbackground=BRAND, selectforeground=INK, inactiveselectbackground=BRAND_TINT,
                         exportselection=False)
        self.zoom = zoom
        self.block = block
        self.on_state = on_state
        main = E.plain_paras("x", block)[0].runs[0][1]
        self.default = main
        self.lineheight = block.lineheight or 1.2
        self.styles: dict[str, E.Style] = {}
        self.tags: dict[E.Style, str] = {}
        self.fonts: dict = {}
        self.pending: Optional[E.Style] = None
        self.pending_at: Optional[str] = None
        for a in range(4):
            self.tag_configure(f"A{a}", justify=ALIGN_TK[a])
        self._apply_spacing()
        for seq in ("<KeyRelease>", "<ButtonRelease-1>"):
            self.bind(seq, lambda e: self.after_idle(self.refresh), add="+")
        self.bind("<<Paste>>", lambda e: self.after_idle(self.refresh), add="+")

    # Gaya ke tampilan

    def _family(self, st: E.Style) -> str:
        return E.tk_family_for(st.font, st.bold, st.italic)

    def _tag(self, st: E.Style) -> str:
        name = self.tags.get(st)
        if name:
            return name
        name = f"S{len(self.tags)}"
        self.tags[st], self.styles[name] = name, st
        size = st.size * (0.7 if st.script else 1)
        px = max(5, round(size * self.zoom))
        key = (self._family(st), px, st.bold, st.italic)
        if key not in self.fonts:
            self.fonts[key] = tkfont.Font(family=key[0], size=-px, weight="bold" if st.bold else "normal",
                                          slant="italic" if st.italic else "roman")
        offset = round(st.size * self.zoom * 0.33) * st.script
        self.tag_configure(name, font=self.fonts[key], foreground=st.color, background=st.highlight or "",
                           underline=st.underline, overstrike=st.strike, offset=offset)
        self.tag_raise("sel")
        return name

    def _apply_spacing(self):
        px = self.default.size * self.zoom
        f = tkfont.Font(family=self._family(self.default), size=-max(5, round(px)))
        extra = max(0, round(self.lineheight * px - f.metrics("linespace")))
        self.configure(spacing2=extra, spacing3=extra)

    # Isi

    def load(self, paras: list):
        self.delete("1.0", "end")
        for i, p in enumerate(paras):
            start = self.index("end-1c")
            for t, st in p.runs:
                self.insert("end", t, (self._tag(st),))
            if i < len(paras) - 1:
                self.insert("end", "\n")
            self.tag_add(f"A{p.align}", start, "end")
        self.edit_reset()
        self.refresh()

    def _style_of(self, index: str) -> Optional[E.Style]:
        for t in self.tag_names(index):
            if t in self.styles:
                return self.styles[t]
        return None

    def paras(self) -> list:
        self.normalize()
        out = []
        last = int(self.index("end-1c").split(".")[0])
        for line in range(1, last + 1):
            align = self._align_of(line)
            runs = []
            for i, ch in enumerate(self.get(f"{line}.0", f"{line}.end")):
                st = self._style_of(f"{line}.{i}") or self.default
                runs.append((ch, st))
            out.append(E.Para(align, E.merge_runs(runs)))
        return out

    def _align_of(self, line: int) -> int:
        for idx in (f"{line}.0", f"{line}.end"):
            for t in self.tag_names(idx):
                if t[:1] == "A" and t[1:].isdigit():
                    return int(t[1:])
        return -1

    def normalize(self):
        """Karakter tanpa gaya (hasil ketikan di perbatasan dua gaya, atau tempelan) mengambil gaya
        karakter di kirinya. Setiap baris memegang tepat satu tag perataan."""
        if self.pending is not None and self.pending_at is not None:
            ins = self.index("insert")
            if self.compare(ins, ">", self.pending_at) and ins.split(".")[0] == self.pending_at.split(".")[0]:
                pending = self.pending
                self._set_style(self.pending_at, ins, lambda st: pending)
                self.pending_at = ins
            elif self.compare(ins, "!=", self.pending_at):
                self.pending = self.pending_at = None
        text = self.get("1.0", "end-1c")
        prev = None
        for i, ch in enumerate(text):
            idx = f"1.0+{i}c"
            st = self._style_of(idx)
            if st is None and ch != "\n":
                base = prev or self._next_style(i, text) or self.default
                self.tag_add(self._tag(base), idx)
                st = base
            if ch != "\n":
                prev = st
        last = int(self.index("end-1c").split(".")[0])
        prev_align = 0
        for line in range(1, last + 1):
            a = self._align_of(line)
            a = prev_align if a < 0 else a
            for k in range(4):
                self.tag_remove(f"A{k}", f"{line}.0", f"{line}.end+1c")
            self.tag_add(f"A{a}", f"{line}.0", f"{line}.end+1c")
            prev_align = a

    def _next_style(self, i: int, text: str) -> Optional[E.Style]:
        for j in range(i + 1, len(text)):
            st = self._style_of(f"1.0+{j}c")
            if st is not None:
                return st
        return None

    # Pemformatan

    def _target(self) -> Optional[tuple[str, str]]:
        """Rentang yang diformat: teks terpilih, atau kata di bawah kursor seperti Word."""
        try:
            return self.index("sel.first"), self.index("sel.last")
        except tk.TclError:
            pass
        ins = self.index("insert")
        before, after = self.get(f"{ins}-1c"), self.get(ins)
        if before.strip() and after.strip() and before.isalnum() and after.isalnum():
            return self.index(f"{ins} wordstart"), self.index(f"{ins} wordend")
        return None

    def _set_style(self, start: str, end: str, fn: Callable[[E.Style], E.Style]):
        i = start
        while self.compare(i, "<", end):
            ch = self.get(i)
            if ch != "\n":
                old = self._style_of(i) or self.default
                new = fn(old)
                if new != old:
                    if old in self.tags:
                        self.tag_remove(self.tags[old], i)
                    self.tag_add(self._tag(new), i)
            i = self.index(f"{i}+1c")

    def format(self, fn: Callable[[E.Style], E.Style]):
        target = self._target()
        if target:
            self._set_style(target[0], target[1], fn)
        else:
            # Tanpa pilihan dan di luar kata: berlaku untuk huruf yang diketik berikutnya.
            self.pending = fn(self.current_style())
            self.pending_at = self.index("insert")
        self.focus_set()
        self.refresh()

    def set_align(self, align: int):
        try:
            first, last = self.index("sel.first"), self.index("sel.last")
        except tk.TclError:
            first = last = self.index("insert")
        for line in range(int(first.split(".")[0]), int(last.split(".")[0]) + 1):
            for k in range(4):
                self.tag_remove(f"A{k}", f"{line}.0", f"{line}.end+1c")
            self.tag_add(f"A{align}", f"{line}.0", f"{line}.end+1c")
        self.focus_set()
        self.refresh()

    def set_lineheight(self, value: float):
        self.lineheight = value
        self._apply_spacing()
        self.focus_set()
        self.refresh()

    def change_case(self, mode: str):
        target = self._target()
        if not target:
            return
        start, end = target
        text = self.get(start, end)
        new = {"lower": text.lower(), "upper": text.upper(), "title": text.title()}[mode]
        i = start
        for ch_old, ch_new in zip(text, new):
            if ch_old != ch_new:
                tags = self.tag_names(i)
                self.delete(i)
                self.insert(i, ch_new, tags)
            i = self.index(f"{i}+1c")
        self.tag_add("sel", start, end)
        self.focus_set()
        self.refresh()

    def clear_format(self):
        base = self.default
        self.format(lambda st: replace(base, font=base.font, size=base.size))

    def current_style(self) -> E.Style:
        if self.pending is not None and self.pending_at == self.index("insert"):
            return self.pending
        try:
            idx = self.index("sel.first")
        except tk.TclError:
            idx = self.index("insert-1c") if self.compare("insert", ">", "insert linestart") else self.index("insert")
        return self._style_of(idx) or self._style_of(self.index("insert")) or self.default

    def current_align(self) -> int:
        a = self._align_of(int(self.index("insert").split(".")[0]))
        return 0 if a < 0 else a

    def refresh(self):
        self.normalize()
        if self.on_state:
            self.on_state(self)
