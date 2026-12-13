"""Bookmark (daftar isi PDF): model operasi dan panel di bilah samping.

Daftar isi PyMuPDF berupa baris [tingkat, judul, halaman(1..n), tujuan]. Setiap operasi
bekerja pada satu bookmark beserta sub-bookmark di bawahnya."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Optional

from icons import Tooltip, ttk_image
from panels import BRAND, INK, SURFACE, UI_FONT


def subtree_end(toc: list, i: int) -> int:
    j = i + 1
    while j < len(toc) and toc[j][0] > toc[i][0]:
        j += 1
    return j


def valid(toc: list) -> bool:
    prev = 0
    for row in toc:
        if row[0] < 1 or row[0] > prev + 1:
            return False
        prev = row[0]
    return True


def add(toc: list, after: Optional[int], title: str, page: int, child: bool = False) -> tuple[list, int]:
    """Tambahkan bookmark sesudah bookmark terpilih (sebagai saudara atau anak). Mengembalikan daftar baru
    dan indeks bookmark baru."""
    toc = [list(r) for r in toc]
    if after is None or not toc:
        toc.append([1, title, page])
        return toc, len(toc) - 1
    level = toc[after][0] + (1 if child else 0)
    pos = after + 1 if child else subtree_end(toc, after)
    toc.insert(pos, [level, title, page])
    return toc, pos


def delete(toc: list, i: int) -> list:
    toc = [list(r) for r in toc]
    del toc[i:subtree_end(toc, i)]
    return _repair(toc)


def rename(toc: list, i: int, title: str) -> list:
    toc = [list(r) for r in toc]
    toc[i][1] = title
    return toc


def _sibling_before(toc: list, i: int) -> Optional[int]:
    level = toc[i][0]
    j = i - 1
    while j >= 0:
        if toc[j][0] == level:
            return j
        if toc[j][0] < level:
            return None
        j -= 1
    return None


def move(toc: list, i: int, step: int) -> tuple[list, int]:
    """Tukar posisi dengan saudara sebelum (-1) atau sesudah (+1), bersama sub-bookmark masing-masing."""
    toc = [list(r) for r in toc]
    if step < 0:
        j = _sibling_before(toc, i)
        if j is None:
            return toc, i
        a, b = toc[j:i], toc[i:subtree_end(toc, i)]
        toc[j:subtree_end(toc, i)] = b + a
        return toc, j
    end = subtree_end(toc, i)
    if end >= len(toc) or toc[end][0] != toc[i][0]:
        return toc, i
    a, b = toc[i:end], toc[end:subtree_end(toc, end)]
    toc[i:i + len(a) + len(b)] = b + a
    return toc, i + len(b)


def indent(toc: list, i: int) -> list:
    """Jadikan sub-bookmark dari saudara di atasnya."""
    if i == 0 or _sibling_before(toc, i) is None:
        return toc
    toc = [list(r) for r in toc]
    for k in range(i, subtree_end(toc, i)):
        toc[k][0] += 1
    return toc


def outdent(toc: list, i: int) -> list:
    if toc[i][0] <= 1:
        return toc
    toc = [list(r) for r in toc]
    for k in range(i, subtree_end(toc, i)):
        toc[k][0] -= 1
    return _repair(toc)


def _repair(toc: list) -> list:
    prev = 0
    for row in toc:
        row[0] = max(1, min(row[0], prev + 1))
        prev = row[0]
    return toc


class BookmarkPanel(ttk.Frame):
    """Pohon bookmark dengan tombol tambah, ganti nama, dan hapus; susun ulang lewat klik kanan."""

    def __init__(self, master, view):
        super().__init__(master)
        self.view = view
        s = view.app.scale
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(2, 2))
        for icon, tip, cmd in (("bookmark_add", "Tambah bookmark untuk halaman ini (Ctrl+B)", self.add_current),
                               ("rename", "Ganti nama (F2)", self.rename_selected),
                               ("delete", "Hapus bookmark terpilih", self.delete_selected)):
            b = ttk.Button(bar, image=ttk_image(icon, 16 * s), style="StatusIcon.TButton", command=cmd)
            b.pack(side="left", padx=1)
            Tooltip(b, tip)
        self.tree = ttk.Treeview(self, show="tree", selectmode="browse", height=20)
        ys = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=ys.set)
        self.tree.pack(side="left", fill="both", expand=True)
        ys.pack(side="left", fill="y")
        self.empty = ttk.Label(self, text="Belum ada bookmark.\nKlik ikon tambah untuk\nmenandai halaman ini.",
                               style="Muted.TLabel", justify="left")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._go())
        self.tree.bind("<Return>", lambda e: self._go())
        self.tree.bind("<F2>", lambda e: self.rename_selected())
        self.tree.bind("<Delete>", lambda e: self.delete_selected())
        self.tree.bind("<Button-3>", self._context)
        self.menu = tk.Menu(self, tearoff=0, background=SURFACE, foreground=INK, activebackground=BRAND,
                            activeforeground=INK, font=(UI_FONT, 10))
        self.toc: list = []
        self.refresh()

    @property
    def doc(self):
        return self.view.doc

    def refresh(self, select: Optional[int] = None):
        self.toc = [list(r) for r in self.doc.get_toc(simple=False)]
        self.tree.delete(*self.tree.get_children())
        parents: dict[int, str] = {0: ""}
        for i, row in enumerate(self.toc):
            parent = parents.get(row[0] - 1, "")
            iid = self.tree.insert(parent, "end", iid=str(i), text=row[1], open=True)
            parents[row[0]] = iid
        if not self.toc:
            self.empty.place(x=8, y=40)
        else:
            self.empty.place_forget()
        if select is not None and str(select) in self.tree.get_children("") + tuple(self._all()):
            self.tree.selection_set(str(select))
            self.tree.see(str(select))

    def _all(self) -> list:
        out, stack = [], list(self.tree.get_children(""))
        while stack:
            iid = stack.pop()
            out.append(iid)
            stack.extend(self.tree.get_children(iid))
        return out

    def _selected(self) -> Optional[int]:
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def _go(self):
        i = self._selected()
        if i is not None and 0 < self.toc[i][2] <= self.doc.page_count:
            self.view.go_to(self.toc[i][2] - 1)

    def _store(self, toc: list, label: str, select: Optional[int] = None):
        with self.view.document.op(label):
            self.doc.set_toc(toc)
        self.view.changed()
        self.refresh(select)

    def add_current(self):
        from docview import TextDialog
        pno = self.view.current_page
        suggestion = (self.view.selected_text() or "").strip().splitlines()[0:1]
        title = TextDialog(self.view, "Tambah bookmark", "Judul bookmark:",
                           initial=suggestion[0][:120] if suggestion else f"Halaman {pno + 1}").result
        if not title or not title.strip():
            return
        toc, pos = add(self.toc, self._selected(), title.strip(), pno + 1)
        self._store(toc, "Tambah bookmark", pos)
        self.view.app.set_status(f"Bookmark '{title.strip()}' ditambahkan untuk halaman {pno + 1}.")

    def rename_selected(self):
        from docview import TextDialog
        i = self._selected()
        if i is None:
            return
        title = TextDialog(self.view, "Ganti nama bookmark", "Judul bookmark:", initial=self.toc[i][1]).result
        if title and title.strip() and title.strip() != self.toc[i][1]:
            self._store(rename(self.toc, i, title.strip()), "Ganti nama bookmark", i)

    def delete_selected(self):
        i = self._selected()
        if i is not None:
            self._store(delete(self.toc, i), "Hapus bookmark")

    def _context(self, e):
        iid = self.tree.identify_row(e.y)
        if not iid:
            return
        self.tree.selection_set(iid)
        i = int(iid)
        m = self.menu
        m.delete(0, "end")
        m.add_command(label="Ganti nama", accelerator="F2", command=self.rename_selected)
        m.add_command(label="Naikkan", command=lambda: self._reorder(move(self.toc, i, -1), "Pindah bookmark"))
        m.add_command(label="Turunkan", command=lambda: self._reorder(move(self.toc, i, 1), "Pindah bookmark"))
        m.add_command(label="Jadikan sub-bookmark", command=lambda: self._store(indent(self.toc, i), "Ubah tingkat", i))
        m.add_command(label="Naikkan tingkat", state="normal" if self.toc[i][0] > 1 else "disabled",
                      command=lambda: self._store(outdent(self.toc, i), "Ubah tingkat", i))
        m.add_command(label="Arahkan ke halaman ini", command=lambda: self._retarget(i))
        m.add_separator()
        m.add_command(label="Hapus", command=self.delete_selected)
        try:
            m.tk_popup(e.x_root, e.y_root)
        finally:
            m.grab_release()

    def _reorder(self, result: tuple, label: str):
        toc, pos = result
        self._store(toc, label, pos)

    def _retarget(self, i: int):
        toc = [list(r) for r in self.toc]
        toc[i] = [toc[i][0], toc[i][1], self.view.current_page + 1]
        self._store(toc, "Ubah tujuan bookmark", i)
