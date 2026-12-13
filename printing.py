"""Cetak langsung ke printer Windows tanpa pustaka tambahan: dialog cetak bawaan Windows
(comdlg32) dan GDI lewat ctypes. Halaman digambar oleh PyMuPDF, termasuk anotasi dan stempel."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from typing import Callable, Optional

import pymupdf
from PIL import Image

import core

# Ukuran tipe dibuat eksplisit (bukan ctypes.wintypes) supaya tata letak struktur sama persis
# dengan Windows 64-bit dan bisa diperiksa di sistem lain.
DWORD, WORD, LONG = ctypes.c_uint32, ctypes.c_uint16, ctypes.c_int32
HANDLE = ctypes.c_void_p
_PACK = 1 if ctypes.sizeof(ctypes.c_void_p) == 4 else 8  # commdlg.h: pack 1 di 32-bit


class PRINTDLGW(ctypes.Structure):
    _pack_ = _PACK
    _fields_ = [("lStructSize", DWORD), ("hwndOwner", HANDLE), ("hDevMode", HANDLE), ("hDevNames", HANDLE),
                ("hDC", HANDLE), ("Flags", DWORD), ("nFromPage", WORD), ("nToPage", WORD),
                ("nMinPage", WORD), ("nMaxPage", WORD), ("nCopies", WORD), ("hInstance", HANDLE),
                ("lCustData", ctypes.c_ssize_t), ("lpfnPrintHook", HANDLE), ("lpfnSetupHook", HANDLE),
                ("lpPrintTemplateName", ctypes.c_wchar_p), ("lpSetupTemplateName", ctypes.c_wchar_p),
                ("hPrintTemplate", HANDLE), ("hSetupTemplate", HANDLE)]


class DOCINFOW(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_int32), ("lpszDocName", ctypes.c_wchar_p), ("lpszOutput", ctypes.c_wchar_p),
                ("lpszDatatype", ctypes.c_wchar_p), ("fwType", DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", DWORD), ("biWidth", LONG), ("biHeight", LONG), ("biPlanes", WORD),
                ("biBitCount", WORD), ("biCompression", DWORD), ("biSizeImage", DWORD),
                ("biXPelsPerMeter", LONG), ("biYPelsPerMeter", LONG), ("biClrUsed", DWORD),
                ("biClrImportant", DWORD)]


PD_PAGENUMS, PD_NOSELECTION, PD_RETURNDC = 0x2, 0x4, 0x100
PD_USEDEVMODECOPIESANDCOLLATE, PD_HIDEPRINTTOFILE = 0x40000, 0x100000
HORZRES, VERTRES, LOGPIXELSX, LOGPIXELSY = 8, 10, 88, 90
HALFTONE, SRCCOPY, DIB_RGB_COLORS = 4, 0x00CC0020, 0
MAX_DPI = 300


@dataclass
class Plan:
    """Cara menaruh satu halaman PDF di kertas, dalam piksel printer."""
    rotate: bool
    x: int
    y: int
    w: int
    h: int
    zoom: float  # perbesaran render PyMuPDF (1 = 72 dpi)


def plan_page(page_w: float, page_h: float, dpi_x: int, dpi_y: int, area_w: int, area_h: int) -> Plan:
    """Halaman diputar bila orientasinya berlawanan dengan kertas, lalu diperkecil seperlunya agar
    muat di area cetak (tidak pernah diperbesar), dan ditaruh di tengah."""
    rotate = (page_w > page_h) != (area_w > area_h) and abs(page_w - page_h) > 1
    if rotate:
        page_w, page_h = page_h, page_w
    natural_w, natural_h = page_w / 72 * dpi_x, page_h / 72 * dpi_y
    scale = min(1.0, area_w / natural_w, area_h / natural_h)
    w, h = max(1, round(natural_w * scale)), max(1, round(natural_h * scale))
    render_dpi = min(dpi_x, MAX_DPI) * scale
    return Plan(rotate, (area_w - w) // 2, (area_h - h) // 2, w, h, max(0.2, render_dpi / 72))


def dib_bytes(pix: pymupdf.Pixmap) -> tuple[bytes, int, int]:
    """Piksel RGB menjadi baris BGR yang lebarnya kelipatan 4 byte, urutan atas ke bawah."""
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    stride = (pix.width * 3 + 3) & ~3
    return img.tobytes("raw", "BGR", stride, 1), pix.width, pix.height


def available() -> bool:
    return sys.platform.startswith("win")


def choose_printer(hwnd: int, page_count: int, current: int) -> Optional[dict]:
    """Dialog cetak Windows. Mengembalikan DC printer dan halaman yang dipilih, atau None bila batal."""
    comdlg32, kernel32 = ctypes.windll.comdlg32, ctypes.windll.kernel32
    pd = PRINTDLGW()
    pd.lStructSize = ctypes.sizeof(PRINTDLGW)
    pd.hwndOwner = hwnd
    pd.Flags = PD_RETURNDC | PD_NOSELECTION | PD_USEDEVMODECOPIESANDCOLLATE | PD_HIDEPRINTTOFILE
    pd.nMinPage, pd.nMaxPage = 1, min(page_count, 0xFFFF)
    pd.nFromPage, pd.nToPage = current + 1, current + 1
    pd.nCopies = 1
    if not comdlg32.PrintDlgW(ctypes.byref(pd)):
        err = comdlg32.CommDlgExtendedError()
        if err:
            raise OSError(f"Dialog cetak gagal dibuka (kode {err:#x}).")
        return None
    for h in (pd.hDevMode, pd.hDevNames):
        if h:
            kernel32.GlobalFree(HANDLE(h))
    if not pd.hDC:
        raise OSError("Printer tidak bisa disiapkan.")
    if pd.Flags & PD_PAGENUMS:
        pages = list(range(max(1, pd.nFromPage) - 1, min(page_count, pd.nToPage)))
    else:
        pages = list(range(page_count))
    return {"hdc": pd.hDC, "pages": pages}


def print_pages(data: bytes, hdc: int, pages: list[int], title: str,
                progress: Optional[Callable] = None, cancel=None) -> int:
    """Kirim halaman ke printer. Dijalankan di thread latar; data adalah salinan isi dokumen."""
    gdi32 = ctypes.windll.gdi32
    gdi32.StretchDIBits.argtypes = [HANDLE] + [ctypes.c_int] * 8 + [ctypes.c_void_p, ctypes.c_void_p,
                                                                    ctypes.c_uint, DWORD]
    gdi32.GetDeviceCaps.argtypes = [HANDLE, ctypes.c_int]
    for fn in ("StartPage", "EndPage", "EndDoc", "AbortDoc", "DeleteDC"):
        getattr(gdi32, fn).argtypes = [HANDLE]
    gdi32.SetStretchBltMode.argtypes = [HANDLE, ctypes.c_int]
    gdi32.StartDocW.argtypes = [HANDLE, ctypes.c_void_p]
    caps = {k: gdi32.GetDeviceCaps(hdc, v) for k, v in
            (("w", HORZRES), ("h", VERTRES), ("dx", LOGPIXELSX), ("dy", LOGPIXELSY))}
    doc = pymupdf.open("pdf", data)
    di = DOCINFOW()
    di.cbSize = ctypes.sizeof(DOCINFOW)
    di.lpszDocName = title
    printed = 0
    try:
        if gdi32.StartDocW(hdc, ctypes.byref(di)) <= 0:
            raise OSError("Printer menolak pekerjaan cetak.")
        try:
            gdi32.SetStretchBltMode(hdc, HALFTONE)
            for i, pno in enumerate(pages):
                if cancel is not None and cancel.is_set():
                    raise core.Dibatalkan()
                if progress:
                    progress(i, len(pages), f"Halaman {pno + 1}")
                page = doc[pno]
                plan = plan_page(page.rect.width, page.rect.height, caps["dx"], caps["dy"], caps["w"], caps["h"])
                mat = pymupdf.Matrix(plan.zoom, plan.zoom)
                if plan.rotate:
                    mat = mat.prerotate(90)
                pix = page.get_pixmap(matrix=mat, alpha=False, annots=True)
                bits, bw, bh = dib_bytes(pix)
                bmi = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=bw, biHeight=-bh,
                                       biPlanes=1, biBitCount=24, biCompression=0)
                if gdi32.StartPage(hdc) <= 0:
                    raise OSError("Printer menolak halaman baru.")
                buf = ctypes.create_string_buffer(bits, len(bits))
                lines = gdi32.StretchDIBits(hdc, plan.x, plan.y, plan.w, plan.h, 0, 0, bw, bh, buf,
                                            ctypes.byref(bmi), DIB_RGB_COLORS, SRCCOPY)
                if lines == 0 or lines == -1:
                    raise OSError("Gambar halaman ditolak driver printer.")
                if gdi32.EndPage(hdc) <= 0:
                    raise OSError("Printer gagal menyelesaikan halaman.")
                printed += 1
            gdi32.EndDoc(hdc)
        except BaseException:
            gdi32.AbortDoc(hdc)
            raise
    finally:
        doc.close()
        gdi32.DeleteDC(hdc)
    if progress:
        progress(len(pages), len(pages), "Selesai")
    return printed


def open_in_edge(data: bytes, title: str) -> str:
    """Cadangan bila cetak langsung gagal: buka salinan di Microsoft Edge, yang punya dialog cetak sendiri."""
    folder = tempfile.mkdtemp(prefix="primedf_cetak_")
    path = os.path.join(folder, os.path.splitext(title)[0] + " (cetak).pdf")
    with open(path, "wb") as f:
        f.write(data)
    if sys.platform.startswith("win"):
        subprocess.Popen(["cmd", "/c", "start", "", "msedge", path], creationflags=0x08000000)
    return path
