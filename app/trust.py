"""Membangun ValidationContext untuk verifikasi TSA & LTV.

Trust store berisi root CA publik dari bundel certifi, ditambah semua
sertifikat di folder trust/ (mis. root TSA DigiCert) dan sertifikat demo
self-signed kita sendiri.
"""
from __future__ import annotations

from pathlib import Path

import certifi
from asn1crypto import pem, x509
from pyhanko_certvalidator import ValidationContext

ROOT = Path(__file__).resolve().parent.parent
TRUST_DIR = ROOT / "trust"


def load_pem_certificates(pem_path: Path) -> list[x509.Certificate]:
    """Memuat satu atau banyak sertifikat dari file PEM/DER."""
    data = pem_path.read_bytes()
    if pem.detect(data):
        return [x509.Certificate.load(der) for _, _, der in pem.unarmor(data, multiple=True)]
    return [x509.Certificate.load(data)]


def build_validation_context(
    extra_certs: list[Path] | None = None,
    allow_fetching: bool = True,
    revocation_mode: str = "soft-fail",
) -> ValidationContext:
    """Membuat ValidationContext dengan root publik + sertifikat tambahan."""
    mozilla_bundle = Path(certifi.where()).read_bytes()
    roots = [x509.Certificate.load(der) for _, _, der in pem.unarmor(mozilla_bundle, multiple=True)]
    # Root tambahan (mis. root TSA DigiCert) disimpan di trust/.
    if TRUST_DIR.is_dir():
        for path in sorted(TRUST_DIR.glob("*.pem")) + sorted(TRUST_DIR.glob("*.crt")):
            roots.extend(load_pem_certificates(path))
    for path in extra_certs or []:
        roots.extend(load_pem_certificates(Path(path)))
    return ValidationContext(
        trust_roots=roots,
        allow_fetching=allow_fetching,
        revocation_mode=revocation_mode,
    )
