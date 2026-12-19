"""Aplikasi demo TTE: menempelkan sertifikat elektronik ke dalam file PDF.

Tanda tangan bersifat kriptografis (PAdES, subfilter ETSI.CAdES.detached)
disertai stempel visual di halaman PDF. Dengan TSA aktif, tanda tangan juga
diberi timestamp dan bukti validasi (DSS) sehingga mendukung LTV
(Long-Term Validation). Hasil disimpan di folder signed/.

Contoh:
    python app/sign_pdf.py input/contoh.pdf                  # TSA DigiCert (default)
    python app/sign_pdf.py input/contoh.pdf --tsa freetsa    # TSA FreeTSA
    python app/sign_pdf.py input/contoh.pdf --no-tsa         # tanpa TSA (offline)
"""
from __future__ import annotations

import argparse
import os
from datetime import datetime
from pathlib import Path

from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign import fields, signers
from pyhanko.sign.signers import PdfSigner
from pyhanko.sign.timestamps import HTTPTimeStamper
from pyhanko.stamp import TextStampStyle
from pyhanko_certvalidator import ValidationContext

ROOT = Path(__file__).resolve().parent.parent
SIGNED_DIR = ROOT / "signed"
DEFAULT_P12 = ROOT / "certs" / "demo.p12"
DEFAULT_PASSPHRASE = os.environ.get("TTE_PASSPHRASE", "demo1234")

# Preset penyedia TSA gratis (RFC 3161 over HTTP/HTTPS).
TSA_PRESETS: dict[str, str] = {
    "digicert": "http://timestamp.digicert.com",
    "freetsa": "https://freetsa.org/tsr",
}
DEFAULT_TSA = "digicert"


def make_timestamper(tsa: str | None) -> HTTPTimeStamper | None:
    """Membuat klien TSA dari nama preset atau URL penuh. None = tanpa TSA."""
    if tsa is None or tsa.lower() in {"none", "off"}:
        return None
    url = TSA_PRESETS.get(tsa.lower(), tsa)
    return HTTPTimeStamper(url, https=url.startswith("https://"))


def load_signer(p12_path: Path, passphrase: str) -> signers.SimpleSigner:
    """Memuat sertifikat + private key dari bundel PKCS#12."""
    if not p12_path.exists():
        raise FileNotFoundError(
            f"Sertifikat tidak ditemukan: {p12_path}\n"
            "Jalankan dulu: python app/generate_cert.py"
        )
    return signers.SimpleSigner.load_pkcs12(
        pfx_file=str(p12_path), passphrase=passphrase.encode()
    )


def sign_pdf(
    pdf_in: Path,
    pdf_out: Path,
    p12_path: Path = DEFAULT_P12,
    passphrase: str = DEFAULT_PASSPHRASE,
    signer_name: str = "Demo TTE Signer",
    reason: str = "Persetujuan dokumen demo",
    location: str = "Jakarta",
    tsa: str | None = DEFAULT_TSA,
    validation_context: ValidationContext | None = None,
) -> Path:
    """Menandatangani PDF dan menyimpan hasilnya ke pdf_out.

    Jika tsa diisi, tanda tangan diberi timestamp TSA. Jika validation_context
    juga diberikan, bukti validasi ditanamkan (DSS) dan document timestamp
    ditambahkan (PAdES-LTA) sebagai dasar LTV.
    """
    if not pdf_in.exists():
        raise FileNotFoundError(f"PDF input tidak ditemukan: {pdf_in}")
    pdf_out.parent.mkdir(parents=True, exist_ok=True)

    signer = load_signer(p12_path, passphrase)
    timestamper = make_timestamper(tsa)
    ltv = timestamper is not None and validation_context is not None
    meta = signers.PdfSignatureMetadata(
        field_name="Signature1",
        md_algorithm="sha256",
        reason=reason,
        location=location,
        name=signer_name,
        subfilter=fields.SigSeedSubFilter.PADES,
        # LTV: DSS + document timestamp (PAdES-LTA) hanya jika TSA dan
        # validation_context tersedia -- pyHanko butuh keduanya.
        use_pades_lta=ltv,
        embed_validation_info=ltv,
        validation_context=validation_context if ltv else None,
    )
    stamp_style = TextStampStyle(
        stamp_text=(
            "Ditandatangani secara elektronik oleh:\n"
            "%(signer)s\n"
            "Waktu: %(ts)s\n"
            "Lokasi: " + location
        ),
        timestamp_format="%Y-%m-%d %H:%M:%S %Z",
    )
    new_field = fields.SigFieldSpec(
        sig_field_name="Signature1",
        on_page=0,  # halaman pertama (0-based)
        box=(40, 40, 360, 130),  # x1, y1, x2, y2 (poin)
    )
    pdf_signer = PdfSigner(
        meta,
        signer=signer,
        timestamper=timestamper,
        stamp_style=stamp_style,
        new_field_spec=new_field,
    )

    with open(pdf_in, "rb") as inf:
        writer = IncrementalPdfFileWriter(inf)
        with open(pdf_out, "wb") as outf:
            pdf_signer.sign_pdf(writer, output=outf)

    return pdf_out


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Tempelkan sertifikat elektronik ke file PDF (demo TTE)."
    )
    parser.add_argument("pdf", type=Path, help="PDF input yang akan ditandatangani")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Path output (default: signed/<nama>-signed.pdf)",
    )
    parser.add_argument("--p12", type=Path, default=DEFAULT_P12, help="Bundel PKCS#12")
    parser.add_argument(
        "--cert",
        type=Path,
        default=ROOT / "certs" / "demo-cert.pem",
        help="Sertifikat penanda tangan (PEM) untuk trust store LTV",
    )
    parser.add_argument(
        "--passphrase", default=DEFAULT_PASSPHRASE, help="Passphrase PKCS#12"
    )
    parser.add_argument("--name", default="Demo TTE Signer", help="Nama penanda tangan")
    parser.add_argument("--reason", default="Persetujuan dokumen demo", help="Alasan")
    parser.add_argument("--location", default="Jakarta", help="Lokasi penandatanganan")
    tsa_group = parser.add_mutually_exclusive_group()
    tsa_group.add_argument(
        "--tsa",
        default=DEFAULT_TSA,
        help=f"Penyedia TSA: {', '.join(TSA_PRESETS)} atau URL RFC 3161",
    )
    tsa_group.add_argument(
        "--no-tsa", action="store_true", help="Tanpa timestamp TSA (mode offline)"
    )
    args = parser.parse_args()

    out = args.out or SIGNED_DIR / f"{args.pdf.stem}-signed.pdf"
    tsa = None if args.no_tsa else args.tsa
    # Dengan TSA aktif, siapkan validation context agar DSS/LTV ikut ditanamkan.
    validation_context = None
    if tsa:
        from trust import build_validation_context

        validation_context = build_validation_context(
            extra_certs=[args.cert] if args.cert.exists() else []
        )
    result = sign_pdf(
        pdf_in=args.pdf,
        pdf_out=out,
        p12_path=args.p12,
        passphrase=args.passphrase,
        signer_name=args.name,
        reason=args.reason,
        location=args.location,
        tsa=tsa,
        validation_context=validation_context,
    )
    print(f"PDF berhasil ditandatangani -> {result}")


if __name__ == "__main__":
    main()
