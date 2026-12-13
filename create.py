"""Membuat satu PDF dari gambar (foto, hasil scan), dokumen Office, dan PDF lain."""
from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
from typing import Callable, Optional

import pymupdf
from PIL import Image, ImageOps

import core

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}
OFFICE_EXT = {".doc", ".docx", ".rtf", ".odt", ".xls", ".xlsx", ".xlsm", ".ods", ".csv", ".ppt", ".pptx", ".odp"}
WORD_EXT = {".doc", ".docx", ".rtf", ".odt"}
EXCEL_EXT = {".xls", ".xlsx", ".xlsm", ".ods", ".csv"}
MM = 72 / 25.4
PAGE_SIZES = {"a4": (210 * MM, 297 * MM), "f4": (215 * MM, 330 * MM)}  # F4 (folio) lazim di kantor Indonesia
MAX_SIDE = 2500


def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        return "pdf"
    if ext in IMAGE_EXT:
        return "image"
    if ext in OFFICE_EXT:
        return "office"
    return "other"


def _image_bytes(path: str, shrink: bool) -> tuple[bytes, int, int, float]:
    """Gambar dengan orientasi EXIF dibetulkan (foto ponsel), diperkecil bila terlalu besar."""
    with Image.open(path) as im:
        dpi = float((im.info.get("dpi") or (96, 96))[0] or 96)
        try:
            orientation = im.getexif().get(0x0112, 1)
        except Exception:  # noqa: BLE001
            orientation = 1
        big = max(im.size) > MAX_SIDE
        if im.format == "JPEG" and orientation in (1, None) and not (shrink and big):
            with open(path, "rb") as f:
                return f.read(), im.width, im.height, dpi  # JPEG asli ditanam tanpa kompresi ulang
        img = ImageOps.exif_transpose(im)
        if img.mode in ("P", "LA", "PA"):
            img = img.convert("RGBA")
        if img.mode == "RGBA" and img.getextrema()[3][0] == 255:
            img = img.convert("RGB")  # saluran alfa yang penuh tidak perlu dibawa
        if img.mode not in ("RGB", "RGBA", "L"):
            img = img.convert("RGB")
        if shrink and big:
            ratio = MAX_SIDE / max(img.size)
            img = img.resize((round(img.width * ratio), round(img.height * ratio)), Image.LANCZOS)
            dpi *= ratio
        buf = io.BytesIO()
        if img.mode == "RGBA" or not shrink:
            img.save(buf, "PNG")
        else:
            img.save(buf, "JPEG", quality=88)
        return buf.getvalue(), img.width, img.height, dpi


def add_image_page(doc: pymupdf.Document, path: str, size: str = "a4", margin_mm: float = 10,
                   shrink: bool = True) -> None:
    data, w, h, dpi = _image_bytes(path, shrink)
    img_w, img_h = w / max(dpi, 1) * 72, h / max(dpi, 1) * 72
    if size == "fit":
        page = doc.new_page(width=img_w, height=img_h)
        page.insert_image(page.rect, stream=data)
        return
    pw, ph = PAGE_SIZES[size]
    if w > h:
        pw, ph = ph, pw  # gambar melebar memakai halaman mendatar
    page = doc.new_page(width=pw, height=ph)
    m = margin_mm * MM
    box = pymupdf.Rect(m, m, pw - m, ph - m)
    page.insert_image(box, stream=data, keep_proportion=True)


def find_libreoffice() -> Optional[str]:
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p:
            return p
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
        p = os.path.join(base, "LibreOffice", "program", "soffice.exe")
        if os.path.exists(p):
            return p
    return None


def _office_com(path: str, out: str) -> None:
    """Ekspor lewat Microsoft Office yang terpasang. Instans yang sudah dibuka pengguna tidak ditutup."""
    import comtypes
    import comtypes.client

    ext = os.path.splitext(path)[1].lower()
    src = os.path.abspath(path)
    comtypes.CoInitialize()
    try:
        if ext in WORD_EXT:
            app = comtypes.client.CreateObject("Word.Application", dynamic=True)
            app.DisplayAlerts = 0
            d = app.Documents.Open(src, False, True, False)  # ConfirmConversions, ReadOnly, AddToRecentFiles
            try:
                d.ExportAsFixedFormat(out, 17)  # wdExportFormatPDF
            finally:
                d.Close(0)
                if app.Documents.Count == 0:
                    app.Quit()
        elif ext in EXCEL_EXT:
            app = comtypes.client.CreateObject("Excel.Application", dynamic=True)
            app.DisplayAlerts = False
            wb = app.Workbooks.Open(src, 0, True)  # UpdateLinks, ReadOnly
            try:
                wb.ExportAsFixedFormat(0, out)  # xlTypePDF
            finally:
                wb.Close(False)
                if app.Workbooks.Count == 0:
                    app.Quit()
        else:
            app = comtypes.client.CreateObject("PowerPoint.Application", dynamic=True)
            pres = app.Presentations.Open(src, True, False, False)  # ReadOnly, Untitled, WithWindow
            try:
                pres.SaveAs(out, 32)  # ppSaveAsPDF
            finally:
                pres.Close()
                if app.Presentations.Count == 0:
                    app.Quit()
    finally:
        comtypes.CoUninitialize()


def office_to_pdf(path: str, out_dir: str) -> str:
    """Ubah dokumen Office menjadi PDF memakai Microsoft Office, atau LibreOffice bila Office tidak ada."""
    stem = os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(out_dir, stem + ".pdf")
    errors = []
    if sys.platform.startswith("win"):
        try:
            _office_com(path, out)
            if os.path.exists(out):
                return out
        except Exception as ex:  # noqa: BLE001
            errors.append(f"Microsoft Office: {ex}")
    soffice = find_libreoffice()
    if soffice:
        flags = 0x08000000 if sys.platform.startswith("win") else 0
        profile = tempfile.mkdtemp(prefix="primedf_lo_")
        cmd = [soffice, f"-env:UserInstallation=file:///{profile.replace(os.sep, '/').lstrip('/')}",
               "--headless", "--norestore", "--convert-to", "pdf", "--outdir", out_dir, path]
        try:
            subprocess.run(cmd, capture_output=True, timeout=180, creationflags=flags, check=False)
        except subprocess.TimeoutExpired:
            errors.append("LibreOffice: waktu habis")
        finally:
            shutil.rmtree(profile, ignore_errors=True)
        if os.path.exists(out):
            return out
        errors.append("LibreOffice: berkas PDF tidak terbentuk")
    if not errors:
        raise RuntimeError("Mengubah dokumen Office butuh Microsoft Office atau LibreOffice di komputer ini.")
    raise RuntimeError("Dokumen Office tidak bisa diubah menjadi PDF. " + "; ".join(errors))


def build(paths: list[str], size: str = "a4", margin_mm: float = 10, shrink: bool = True,
          progress: Optional[Callable] = None, cancel=None) -> pymupdf.Document:
    """Gabungkan berkas-berkas sesuai urutan menjadi satu dokumen PDF baru."""
    out = pymupdf.open()
    work = tempfile.mkdtemp(prefix="primedf_buat_")
    try:
        for i, path in enumerate(paths):
            if cancel is not None and cancel.is_set():
                raise core.Dibatalkan()
            if progress:
                progress(i, len(paths), os.path.basename(path))
            kind = kind_of(path)
            if kind == "image":
                add_image_page(out, path, size, margin_mm if size != "fit" else 0, shrink)
            elif kind == "pdf":
                with core.open_pdf(path) as src:
                    out.insert_pdf(src)
            elif kind == "office":
                pdf = office_to_pdf(path, work)
                with pymupdf.open(pdf) as src:
                    out.insert_pdf(src)
            else:
                raise ValueError(f"Jenis berkas tidak didukung: {os.path.basename(path)}")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if progress:
        progress(len(paths), len(paths), "Selesai")
    return out
