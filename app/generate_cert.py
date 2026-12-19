"""Membuat sertifikat elektronik self-signed untuk keperluan demo TTE.

Sertifikat ini HANYA untuk pengembangan/demo dan tidak dipercaya oleh
verifier publik. Untuk produksi gunakan sertifikat dari PSrE tersertifikasi.

Output (folder certs/):
  - demo-cert.pem : sertifikat publik (X.509)
  - demo-key.pem  : private key (terenkripsi passphrase)
  - demo.p12      : bundel PKCS#12 (key + cert), dipakai aplikasi signing
"""
from __future__ import annotations

import argparse
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parent.parent
CERT_DIR = ROOT / "certs"

DEFAULT_PASSPHRASE = os.environ.get("TTE_PASSPHRASE", "demo1234").encode()


def build_self_signed_cert(
    common_name: str,
    organization: str,
    country: str,
    days: int,
    key_size: int,
) -> tuple[rsa.RSAPrivateKey, x509.Certificate]:
    """Membangun pasangan private key + sertifikat self-signed."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=key_size)
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, country),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, organization),
            x509.NameAttribute(NameOID.COMMON_NAME, common_name),
        ]
    )
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)  # self-signed: issuer == subject
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=days))
        # Bukan CA: sertifikat ini hanya untuk menandatangani dokumen.
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        # KeyUsage wajib mendukung digitalSignature + non-repudiation.
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,  # non-repudiation
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=None,
                decipher_only=None,
            ),
            critical=True,
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    return key, cert


def write_artifacts(
    key: rsa.RSAPrivateKey,
    cert: x509.Certificate,
    out_dir: Path,
    passphrase: bytes,
) -> tuple[Path, Path, Path]:
    """Menyimpan private key (PEM terenkripsi), sertifikat (PEM), dan PKCS#12."""
    out_dir.mkdir(parents=True, exist_ok=True)
    key_pem = out_dir / "demo-key.pem"
    cert_pem = out_dir / "demo-cert.pem"
    p12_path = out_dir / "demo.p12"

    key_pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.BestAvailableEncryption(passphrase),
        )
    )
    cert_pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    p12_path.write_bytes(
        pkcs12.serialize_key_and_certificates(
            name=b"demo-tte",
            key=key,
            cert=cert,
            cas=None,
            encryption_algorithm=serialization.BestAvailableEncryption(passphrase),
        )
    )
    return key_pem, cert_pem, p12_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Buat sertifikat self-signed demo TTE.")
    parser.add_argument("--cn", default="Demo TTE Signer", help="Common Name (CN)")
    parser.add_argument("--org", default="Demo TTE App", help="Organization (O)")
    parser.add_argument("--country", default="ID", help="Country (C), 2 huruf")
    parser.add_argument("--days", type=int, default=365, help="Masa berlaku (hari)")
    parser.add_argument("--key-size", type=int, default=3072, help="Ukuran kunci RSA")
    parser.add_argument(
        "--passphrase",
        default=DEFAULT_PASSPHRASE.decode(),
        help="Passphrase untuk private key & PKCS#12",
    )
    parser.add_argument(
        "--out-dir", type=Path, default=CERT_DIR, help="Folder output sertifikat"
    )
    args = parser.parse_args()

    key, cert = build_self_signed_cert(
        common_name=args.cn,
        organization=args.org,
        country=args.country,
        days=args.days,
        key_size=args.key_size,
    )
    paths = write_artifacts(key, cert, args.out_dir, args.passphrase.encode())

    print(f"Sertifikat dibuat: {cert.subject.rfc4514_string()}")
    print(f"Berlaku sampai  : {cert.not_valid_after_utc:%Y-%m-%d %H:%M:%S} UTC")
    print(f"Serial          : {cert.serial_number}")
    for p in paths:
        print(f"  -> {p}")


if __name__ == "__main__":
    main()
