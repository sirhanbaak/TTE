"""Memverifikasi tanda tangan elektronik pada file PDF.

Karena sertifikat demo bersifat self-signed (bukan diterbitkan CA publik),
sertifikat penanda tangan hanya dipercaya jika diberikan secara eksplisit
lewat opsi --trust-cert. Integritas dokumen tetap diperiksa terlepas dari itu.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from asn1crypto import pem
from asn1crypto.x509 import Certificate
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import validate_pdf_signature, validate_pdf_timestamp
from pyhanko.sign.validation.errors import SignatureValidationError
from pyhanko_certvalidator import ValidationContext


def load_trust_root(pem_path: Path) -> list[Certificate]:
    """Memuat sertifikat PEM sebagai trust root yang dipercaya."""
    data = pem_path.read_bytes()
    der = pem.unarmor(data)[2] if pem.detect(data) else data
    return [Certificate.load(der)]


def verify(pdf_path: Path, trust_cert: Path | None = None) -> bool:
    """Memeriksa semua tanda tangan di PDF. True jika semua tanda tangan valid."""
    roots = load_trust_root(trust_cert) if trust_cert else []
    return verify_with_context(
        pdf_path, ValidationContext(trust_roots=roots, allow_fetching=False)
    )


def verify_with_context(pdf_path: Path, vc: ValidationContext) -> bool:
    """Inti verifikasi; menerima ValidationContext yang sudah dikonfigurasi."""
    with open(pdf_path, "rb") as inf:
        reader = PdfFileReader(inf)
        embedded = reader.embedded_signatures
        if not embedded:
            print("Tidak ada tanda tangan yang ditemukan.")
            return False
        all_ok = True
        for sig in embedded:
            try:
                status = validate_pdf_signature(sig, signer_validation_context=vc)
            except SignatureValidationError:
                # Bukan tanda tangan biasa: ini document timestamp (LTV).
                ts = validate_pdf_timestamp(sig, validation_context=vc)
                print(f"Field          : {sig.field_name} (document timestamp)")
                print(f"Waktu TSA      : {ts.timestamp}")
                print(f"Intact         : {ts.intact}")
                print(f"Trusted        : {ts.trusted}")
                print(f"Valid          : {ts.valid}")
                print("-" * 50)
                all_ok = all_ok and ts.intact and ts.valid
                continue
            print(f"Field          : {sig.field_name}")
            print(f"Penanda tangan : {status.signer_reported_dt}")
            print(f"Intact         : {status.intact}")
            print(f"Covered        : {status.coverage.name}")
            print(f"Trusted        : {status.trusted}")
            print(f"Valid          : {status.valid}")
            tv = status.timestamp_validity
            if tv is not None:
                print(f"Timestamp TSA  : ada (valid={tv.valid}, trusted={tv.trusted})")
            print("-" * 50)
            all_ok = all_ok and status.intact and status.valid
        return all_ok


def main() -> None:
    parser = argparse.ArgumentParser(description="Verifikasi tanda tangan PDF.")
    parser.add_argument("pdf", type=Path, help="PDF yang telah ditandatangani")
    parser.add_argument(
        "--trust-cert",
        type=Path,
        default=None,
        help="Sertifikat penanda tangan (PEM) yang dipercaya (untuk self-signed)",
    )
    parser.add_argument(
        "--ltv",
        action="store_true",
        help="Gunakan trust store lengkap (certifi + trust/) untuk memvalidasi TSA/LTV",
    )
    args = parser.parse_args()
    if not args.pdf.exists():
        print(f"File tidak ditemukan: {args.pdf}")
        sys.exit(2)
    if args.ltv:
        from trust import build_validation_context

        ok = verify_with_context(
            args.pdf,
            build_validation_context(
                extra_certs=[args.trust_cert] if args.trust_cert else []
            ),
        )
    else:
        ok = verify(args.pdf, trust_cert=args.trust_cert)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
