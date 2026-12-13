"""Tanda tangan digital bersertifikat (pyHanko): ID digital, penandatanganan, dan verifikasi offline.

ID digital buatan PrimeDF disimpan sebagai berkas PKCS#12 terenkripsi di %LOCALAPPDATA%\\PrimeDF\\id_digital.
Password ID tidak pernah disimpan. Untuk ID dari berkas PFX/P12 milik pengguna, PrimeDF hanya mencatat
lokasi berkas dan sertifikat publiknya."""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import re
import tempfile
import warnings
from dataclasses import dataclass, field
from typing import Optional

import pymupdf

import editing as E
from panels import log_dir

ID_FOLDER = "id_digital"
TRUST_FOLDER = "sertifikat_tepercaya"
REGISTRY = "id_digital.json"
REASONS = ("Saya menyetujui dokumen ini", "Saya penulis dokumen ini", "Saya telah memeriksa dokumen ini",
           "Saya menerima dokumen ini")


def _dir(name: str) -> str:
    path = os.path.join(log_dir(), name)
    os.makedirs(path, exist_ok=True)
    return path


def _quiet():
    # cryptography memberi peringatan DSA usang saat pyHanko dimuat; tidak relevan bagi pengguna.
    warnings.filterwarnings("ignore", module="pyhanko")
    warnings.filterwarnings("ignore", message=".*DSA.*")


@dataclass
class DigitalId:
    path: str
    name: str
    email: str = ""
    org: str = ""
    not_after: str = ""
    issuer: str = ""
    self_signed: bool = True
    made_here: bool = False
    cert_pem: str = field(default="", repr=False)

    @property
    def label(self) -> str:
        who = self.name + (f" <{self.email}>" if self.email else "")
        kind = "dibuat di PrimeDF" if self.made_here else os.path.basename(self.path)
        return f"{who} ({kind})"


def _attr(name, oid) -> str:
    vals = name.get_attributes_for_oid(oid)
    return vals[0].value if vals else ""


def _describe(cert, path: str, made_here: bool):
    from cryptography.hazmat.primitives import serialization
    from cryptography.x509.oid import NameOID
    subject = cert.subject
    issuer = cert.issuer
    return DigitalId(
        path=path, name=_attr(subject, NameOID.COMMON_NAME) or subject.rfc4514_string(),
        email=_attr(subject, NameOID.EMAIL_ADDRESS), org=_attr(subject, NameOID.ORGANIZATION_NAME),
        not_after=cert.not_valid_after_utc.strftime("%d-%m-%Y"),
        issuer=_attr(issuer, NameOID.COMMON_NAME) or issuer.rfc4514_string(),
        self_signed=subject == issuer, made_here=made_here,
        cert_pem=cert.public_bytes(serialization.Encoding.PEM).decode("ascii"))


def _registry_path() -> str:
    return os.path.join(log_dir(), REGISTRY)


def list_ids() -> list[DigitalId]:
    try:
        with open(_registry_path(), encoding="utf-8") as f:
            items = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for item in items:
        try:
            d = DigitalId(**item)
        except TypeError:
            continue
        if os.path.exists(d.path):
            out.append(d)
    return out


def _save_registry(ids: list[DigitalId]) -> None:
    tmp = _registry_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump([d.__dict__ for d in ids], f, ensure_ascii=False, indent=1)
    os.replace(tmp, _registry_path())


def _remember(new: DigitalId) -> DigitalId:
    ids = [d for d in list_ids() if os.path.normcase(d.path) != os.path.normcase(new.path)]
    _save_registry([new] + ids)
    return new


def forget_id(d: DigitalId) -> None:
    _save_registry([x for x in list_ids() if os.path.normcase(x.path) != os.path.normcase(d.path)])
    if d.made_here and os.path.dirname(os.path.abspath(d.path)) == os.path.abspath(_dir(ID_FOLDER)):
        try:
            os.remove(d.path)
        except OSError:
            pass


def _safe_name(text: str) -> str:
    return re.sub(r"[^\w\- ]+", "", text).strip()[:60] or "ID"


def create_id(name: str, email: str, org: str, password: str, years: int = 5) -> DigitalId:
    """Buat ID digital bersertifikat sendiri (self-signed) dengan kunci RSA 2048 bit."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    if not name.strip():
        raise ValueError("Nama wajib diisi.")
    if len(password) < 6:
        raise ValueError("Password ID digital minimal 6 karakter.")
    attrs = [x509.NameAttribute(NameOID.COMMON_NAME, name.strip())]
    if org.strip():
        attrs.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME, org.strip()))
    if email.strip():
        attrs.append(x509.NameAttribute(NameOID.EMAIL_ADDRESS, email.strip()))
    subject = x509.Name(attrs)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = dt.datetime.now(dt.timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
               .serial_number(x509.random_serial_number())
               .not_valid_before(now - dt.timedelta(minutes=10))
               .not_valid_after(now + dt.timedelta(days=365 * years))
               .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
               .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True, key_encipherment=False,
                                            data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                            crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
               # 1.2.840.113583.1.1.5: penggunaan "Adobe Authentic Documents" agar Acrobat menerima ID ini.
               .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION,
                                                     x509.ObjectIdentifier("1.2.840.113583.1.1.5")]), critical=False))
    if email.strip():
        builder = builder.add_extension(x509.SubjectAlternativeName([x509.RFC822Name(email.strip())]), critical=False)
    cert = builder.sign(key, hashes.SHA256())
    blob = pkcs12.serialize_key_and_certificates(name.strip().encode("utf-8"), key, cert, None,
                                                 serialization.BestAvailableEncryption(password.encode("utf-8")))
    base = os.path.join(_dir(ID_FOLDER), _safe_name(name))
    path, n = base + ".p12", 2
    while os.path.exists(path):
        path, n = f"{base} ({n}).p12", n + 1
    with open(path, "wb") as f:
        f.write(blob)
    return _remember(_describe(cert, path, made_here=True))


def _load_p12(path: str, password: str):
    from cryptography.hazmat.primitives.serialization import pkcs12
    with open(path, "rb") as f:
        blob = f.read()
    try:
        key, cert, extra = pkcs12.load_key_and_certificates(blob, password.encode("utf-8") if password else None)
    except ValueError as ex:
        raise ValueError("Password ID digital salah, atau berkasnya bukan PFX/P12 yang sah.") from ex
    if key is None or cert is None:
        raise ValueError("Berkas ini tidak berisi kunci tanda tangan. Pakai berkas PFX/P12 yang memuat kunci pribadi.")
    return key, cert, extra or []


def import_id(path: str, password: str) -> DigitalId:
    """Daftarkan berkas PFX/P12 milik pengguna. Berkasnya tidak disalin; hanya lokasinya yang dicatat."""
    _key, cert, _extra = _load_p12(path, password)
    if cert.not_valid_after_utc < dt.datetime.now(dt.timezone.utc):
        raise ValueError(f"Sertifikat ini sudah kedaluwarsa sejak {cert.not_valid_after_utc:%d-%m-%Y}.")
    return _remember(_describe(cert, os.path.abspath(path), made_here=False))


def load_signer(d: DigitalId, password: str):
    _quiet()
    _load_p12(d.path, password)  # pesan salah password yang jelas sebelum pyHanko memuatnya
    from pyhanko.sign import signers
    signer = signers.SimpleSigner.load_pkcs12(d.path, passphrase=password.encode("utf-8") if password else None)
    if signer is None:
        raise ValueError("ID digital tidak bisa dimuat.")
    return signer


# Kepercayaan

def trust_dir() -> str:
    return _dir(TRUST_FOLDER)


def trusted_certs() -> list:
    """Sertifikat yang dipercaya PrimeDF: ID digital milik sendiri dan sertifikat yang pengguna percayai."""
    from asn1crypto import pem, x509 as ax509
    out = []
    blobs = [d.cert_pem.encode("ascii") for d in list_ids() if d.cert_pem]
    for name in sorted(os.listdir(trust_dir())):
        if name.lower().endswith((".cer", ".crt", ".pem")):
            try:
                with open(os.path.join(trust_dir(), name), "rb") as f:
                    blobs.append(f.read())
            except OSError:
                pass
    for blob in blobs:
        try:
            der = pem.unarmor(blob)[2] if pem.detect(blob) else blob
            out.append(ax509.Certificate.load(der))
        except Exception:  # noqa: BLE001  berkas rusak dilewati
            continue
    return out


def trust_certificate(cert) -> str:
    """Simpan sertifikat penanda tangan (asn1crypto) ke daftar tepercaya PrimeDF."""
    from asn1crypto import pem
    name = _safe_name(cert.subject.native.get("common_name", "sertifikat"))
    path = os.path.join(trust_dir(), f"{name} {cert.sha1.hex()[:8]}.cer")
    with open(path, "wb") as f:
        f.write(pem.armor("CERTIFICATE", cert.dump()))
    return path


def export_certificate(cert_pem: str, path: str) -> None:
    with open(path, "w", encoding="ascii") as f:
        f.write(cert_pem)


# Tampilan tanda tangan

def zone_label(when: dt.datetime) -> str:
    off = when.utcoffset() or dt.timedelta(0)
    hours = off.total_seconds() / 3600
    return {7: "WIB", 8: "WITA", 9: "WIT"}.get(hours, f"UTC{hours:+g}")


@dataclass
class SignSpec:
    pno: int = 0
    rect: Optional[pymupdf.Rect] = None  # koordinat tampilan; None berarti tanda tangan tidak tampak
    reason: str = REASONS[0]
    location: str = ""
    image_path: str = ""
    existing: bool = False  # menandatangani kolom tanda tangan kosong yang sudah ada di dokumen


def _html_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def appearance(signer_id: DigitalId, spec: SignSpec, when: dt.datetime, rotation: int) -> bytes:
    """PDF satu halaman berisi tampilan tanda tangan, diputar mengikuti halaman tujuan agar terbaca tegak."""
    w, h = spec.rect.width, spec.rect.height
    a = pymupdf.open()
    pg = a.new_page(width=w, height=h)
    pg.draw_rect(pg.rect + (0.6, 0.6, -0.6, -0.6), color=(0.247, 0.478, 0.133), width=1.2)
    text_box = pg.rect + (7, 5, -7, -5)
    if spec.image_path:
        img_box = pymupdf.Rect(text_box.x0, text_box.y0, text_box.x0 + text_box.width * 0.42, text_box.y1)
        try:
            pg.insert_image(img_box, filename=spec.image_path, keep_proportion=True)
            text_box.x0 = img_box.x1 + 6
        except Exception:  # noqa: BLE001  gambar rusak: tetap tanda tangani dengan teks saja
            pass
    lines = [f"<b>{_html_escape(signer_id.name)}</b>"]
    if signer_id.org:
        lines.append(_html_escape(signer_id.org))
    lines.append(f"Ditandatangani secara digital {when:%d-%m-%Y %H:%M} {zone_label(when)}")
    if spec.reason:
        lines.append(_html_escape(spec.reason))
    if spec.location:
        lines.append("Lokasi: " + _html_escape(spec.location))
    css = "p {font-family: sans-serif; font-size: 9pt; line-height: 1.2; color: #1E2A1A; margin: 0}"
    # Kotak kecil: PyMuPDF memperkecil teks sampai muat.
    pg.insert_htmlbox(text_box, "<p>" + "<br>".join(lines) + "</p>", css=css, scale_low=0)
    return _rotated(a, w, h, rotation)


def _rotated(a: pymupdf.Document, w: float, h: float, rotation: int) -> bytes:
    if rotation % 360 == 0:
        return a.tobytes()
    b = pymupdf.open()
    bw, bh = (h, w) if rotation % 180 else (w, h)
    pb = b.new_page(width=bw, height=bh)
    pb.show_pdf_page(pb.rect, a, 0, rotate=rotation)
    return b.tobytes()


def default_rect(page: pymupdf.Page) -> pymupdf.Rect:
    """Kotak bawaan di pojok kanan bawah halaman (koordinat tampilan)."""
    r = page.rect
    w, h = min(230, r.width * 0.45), 78
    return pymupdf.Rect(r.x1 - 36 - w, r.y1 - 50 - h, r.x1 - 36, r.y1 - 50)


def next_field_name(doc: pymupdf.Document) -> str:
    names = {w.field_name for p in doc for w in p.widgets()}
    n = 1
    while f"Tanda_tangan_{n}" in names:
        n += 1
    return f"Tanda_tangan_{n}"


def signed_count(doc: pymupdf.Document) -> int:
    n = 0
    for p in doc:
        for w in p.widgets(types=[pymupdf.PDF_WIDGET_TYPE_SIGNATURE]):
            if doc.xref_get_key(w.xref, "V")[0] != "null":
                n += 1
    return n


def sign(data: bytes, signer_id: DigitalId, signer, spec: SignSpec, field_name: str,
         when: Optional[dt.datetime] = None) -> bytes:
    """Tandatangani PDF sebagai pembaruan bertahap, sehingga tanda tangan lain yang sudah ada tetap sah."""
    _quiet()
    from pyhanko import stamp
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers
    when = when or dt.datetime.now().astimezone()
    box = (0, 0, 0, 0)
    style = None
    tmp = None
    if spec.rect is not None:
        doc = pymupdf.open("pdf", data)
        page = doc[spec.pno]
        # pyHanko memakai koordinat PDF: halaman asli (tanpa putaran) dengan titik nol di kiri bawah.
        pr = E.to_page_rect(page, spec.rect) * ~page.transformation_matrix
        pr.normalize()
        box = (pr.x0, pr.y0, pr.x1, pr.y1)
        ap = appearance(signer_id, spec, when, page.rotation)
        doc.close()
        fd, tmp = tempfile.mkstemp(suffix=".pdf")
        with os.fdopen(fd, "wb") as f:
            f.write(ap)
        style = stamp.StaticStampStyle.from_pdf_file(tmp, border_width=0)
    try:
        meta = signers.PdfSignatureMetadata(
            field_name=field_name, reason=spec.reason or None, location=spec.location or None,
            name=signer_id.name, md_algorithm="sha256")
        spec_field = None if spec.existing else fields.SigFieldSpec(field_name, on_page=spec.pno, box=box)
        pdf_signer = signers.PdfSigner(meta, signer=signer, stamp_style=style, new_field_spec=spec_field)
        out = io.BytesIO()
        pdf_signer.sign_pdf(IncrementalPdfFileWriter(io.BytesIO(data)), output=out)
        return out.getvalue()
    finally:
        if tmp:
            os.remove(tmp)


# Verifikasi

@dataclass
class SigStatus:
    field: str
    signer: str = ""
    email: str = ""
    org: str = ""
    issuer: str = ""
    when: Optional[dt.datetime] = None
    reason: str = ""
    location: str = ""
    intact: bool = False
    trusted: bool = False
    own: bool = False
    expired: bool = False
    changes: str = "rusak"  # tidak_ada, diizinkan, setelahnya, rusak
    pno: int = -1
    cert: object = field(default=None, repr=False)
    cert_pem: str = field(default="", repr=False)
    error: str = ""

    @property
    def level(self) -> str:
        if not self.intact or self.changes == "rusak":
            return "rusak"
        if not self.trusted:
            return "belum_dipercaya"
        return "sah"

    @property
    def headline(self) -> str:
        return {"sah": "Sah", "belum_dipercaya": "Utuh, identitas belum dipercaya",
                "rusak": "Tidak sah"}[self.level]


def _context(extra: list):
    from pyhanko_certvalidator import ValidationContext
    try:
        # Akar sertifikat Windows dibaca dari komputer ini; tidak ada pengambilan data lewat internet.
        return ValidationContext(extra_trust_roots=extra, allow_fetching=False)
    except Exception:  # noqa: BLE001
        return ValidationContext(trust_roots=extra, allow_fetching=False)


def verify(data: bytes) -> list[SigStatus]:
    _quiet()
    import logging
    logging.getLogger("pyhanko").setLevel(logging.CRITICAL)
    logging.getLogger("pyhanko_certvalidator").setLevel(logging.CRITICAL)
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko.sign.validation.status import ModificationLevel, SignatureCoverageLevel
    own = trusted_certs()
    own_keys = {c.sha256 for c in own}
    ctx = _context(own)
    reader = PdfFileReader(io.BytesIO(data), strict=False)
    pages = {}
    try:
        doc = pymupdf.open("pdf", data)
        for p in doc:
            for w in p.widgets(types=[pymupdf.PDF_WIDGET_TYPE_SIGNATURE]):
                pages[w.field_name] = p.number
        doc.close()
    except Exception:  # noqa: BLE001
        pass
    out = []
    for es in reader.embedded_signatures:
        st = SigStatus(field=es.field_name or "", pno=pages.get(es.field_name, -1))
        try:
            sd = es.sig_object
            st.reason = str(sd.get("/Reason", "") or "")
            st.location = str(sd.get("/Location", "") or "")
        except Exception:  # noqa: BLE001
            pass
        try:
            res = validate_pdf_signature(es, ctx)
            cert = res.signing_cert
            st.cert = cert
            subj = cert.subject.native
            st.signer = subj.get("common_name", "") or cert.subject.human_friendly
            st.email = subj.get("email_address", "")
            st.org = subj.get("organization_name", "")
            st.issuer = cert.issuer.native.get("common_name", "") or cert.issuer.human_friendly
            st.when = res.signer_reported_dt
            st.intact = bool(res.intact and res.valid)
            st.trusted = bool(res.trusted)
            st.own = cert.sha256 in own_keys
            na = cert["tbs_certificate"]["validity"]["not_after"].native
            st.expired = na < (st.when or dt.datetime.now(dt.timezone.utc))
            from asn1crypto import pem
            st.cert_pem = pem.armor("CERTIFICATE", cert.dump()).decode("ascii")
            if res.coverage == SignatureCoverageLevel.ENTIRE_FILE:
                st.changes = "tidak_ada"
            elif res.coverage == SignatureCoverageLevel.ENTIRE_REVISION:
                mod = res.modification_level
                st.changes = "diizinkan" if mod in (ModificationLevel.NONE, ModificationLevel.LTA_UPDATES,
                                                     ModificationLevel.FORM_FILLING,
                                                     ModificationLevel.ANNOTATIONS) else "setelahnya"
            else:
                st.changes = "rusak"
        except Exception as ex:  # noqa: BLE001
            st.error = str(ex)[:300]
        out.append(st)
    return out


def describe_changes(st: SigStatus) -> str:
    return {
        "tidak_ada": "Dokumen tidak berubah sejak ditandatangani.",
        "diizinkan": "Sesudah ditandatangani, dokumen hanya mendapat tambahan yang diizinkan (tanda tangan lain, "
                     "isian formulir, atau komentar).",
        "setelahnya": "Dokumen diubah sesudah ditandatangani. Bagian yang ditandatangani tetap utuh, tetapi "
                      "ada perubahan lain yang tidak tercakup tanda tangan ini.",
        "rusak": "Isi dokumen tidak cocok dengan tanda tangan. Dokumen telah diubah atau disimpan ulang "
                 "sesudah ditandatangani.",
    }[st.changes]


def describe_trust(st: SigStatus) -> str:
    if st.own:
        return "Sertifikat dipercaya: ID digital milik Anda atau sertifikat yang Anda percayai di PrimeDF."
    if st.trusted:
        return f"Sertifikat dipercaya: diterbitkan oleh {st.issuer} yang dikenal Windows."
    return ("Identitas penanda tangan belum bisa dipastikan karena sertifikatnya tidak diterbitkan oleh pihak yang "
            "dipercaya komputer ini. Pastikan langsung kepada penanda tangan sebelum memercayainya.")
