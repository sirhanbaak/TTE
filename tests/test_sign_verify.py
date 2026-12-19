"""Tes end-to-end: buat sertifikat -> PDF contoh -> tanda tangan -> verifikasi."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from create_sample_pdf import create_sample_pdf  # noqa: E402
from generate_cert import build_self_signed_cert, write_artifacts  # noqa: E402
from sign_pdf import sign_pdf  # noqa: E402
from verify_pdf import verify  # noqa: E402

PASSPHRASE = b"test-pass"


@pytest.fixture(scope="module")
def workdir(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Menyiapkan sertifikat dan PDF contoh sekali untuk seluruh modul tes."""
    tmp = tmp_path_factory.mktemp("tte")
    key, cert = build_self_signed_cert(
        common_name="Test Signer",
        organization="Test Org",
        country="ID",
        days=30,
        key_size=2048,
    )
    _, cert_pem, p12 = write_artifacts(key, cert, tmp / "certs", PASSPHRASE)
    pdf = create_sample_pdf(tmp / "sample.pdf")
    return {"dir": tmp, "cert_pem": cert_pem, "p12": p12, "pdf": pdf}


def test_certificate_generated(workdir: dict[str, Path]) -> None:
    assert workdir["cert_pem"].exists()
    assert workdir["p12"].exists()


def test_sign_produces_output(workdir: dict[str, Path]) -> None:
    out = workdir["dir"] / "signed" / "sample-signed.pdf"
    result = sign_pdf(
        pdf_in=workdir["pdf"],
        pdf_out=out,
        p12_path=workdir["p12"],
        passphrase=PASSPHRASE.decode(),
        signer_name="Test Signer",
        tsa=None,  # offline & deterministik untuk tes dasar
    )
    assert result.exists()
    assert result.stat().st_size > workdir["pdf"].stat().st_size


def test_verify_valid_signature(workdir: dict[str, Path]) -> None:
    out = workdir["dir"] / "signed" / "sample-signed.pdf"
    assert verify(out, trust_cert=workdir["cert_pem"]) is True


def test_sign_with_tsa_and_ltv(workdir: dict[str, Path]) -> None:
    """TSA + DSS/LTV: membutuhkan jaringan. Dilewati otomatis jika TSA tak terjangkau."""
    from pyhanko.pdf_utils.reader import PdfFileReader
    from trust import build_validation_context

    out = workdir["dir"] / "signed" / "sample-tsa.pdf"
    try:
        sign_pdf(
            pdf_in=workdir["pdf"],
            pdf_out=out,
            p12_path=workdir["p12"],
            passphrase=PASSPHRASE.decode(),
            signer_name="Test Signer",
            tsa="digicert",
            validation_context=build_validation_context(
                extra_certs=[workdir["cert_pem"]]
            ),
        )
    except Exception as exc:  # noqa: BLE001 - jaringan/TSA tidak tersedia
        pytest.skip(f"TSA tidak tersedia: {exc}")

    with open(out, "rb") as f:
        reader = PdfFileReader(f)
        # Tanda tangan + minimal satu document timestamp (PAdES-LTA).
        assert len(reader.embedded_signatures) >= 2
        assert "/DSS" in reader.root


def test_verify_detects_tampering(workdir: dict[str, Path]) -> None:
    signed = workdir["dir"] / "signed" / "sample-signed.pdf"
    data = bytearray(signed.read_bytes())
    idx = bytes(data).find(b"Surat")  # teks dari metadata dokumen
    assert idx >= 0, "penanda tidak ditemukan di PDF"
    data[idx] ^= 0xFF  # ubah satu byte
    tampered = workdir["dir"] / "tampered.pdf"
    tampered.write_bytes(bytes(data))
    assert verify(tampered, trust_cert=workdir["cert_pem"]) is False
