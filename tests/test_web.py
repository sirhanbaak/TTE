"""Tes aplikasi web: halaman utama, upload, guard passkey, dan alur tanda tangan."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import web  # noqa: E402
from webauthn_fakes import FakeAuthenticator  # noqa: E402

client = TestClient(web.app)


@pytest.fixture()
def sample_pdf() -> Path:
    pdf = ROOT / "input" / "contoh.pdf"
    if not pdf.exists():
        from create_sample_pdf import create_sample_pdf

        create_sample_pdf(pdf)
    return pdf


def test_index_page() -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "Demo TTE" in res.text


def test_upload_rejects_non_pdf() -> None:
    res = client.post(
        "/api/upload", files={"file": ("catatan.txt", b"bukan pdf", "text/plain")}
    )
    assert res.status_code == 400


def test_upload_accepts_pdf(sample_pdf: Path) -> None:
    res = client.post(
        "/api/upload",
        files={"file": ("contoh.pdf", sample_pdf.read_bytes(), "application/pdf")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["file_id"]
    assert body["filename"].endswith("contoh.pdf")


def test_sign_requires_passkey(sample_pdf: Path) -> None:
    """Kredensial passkey wajib ada; tanpa itu server menolak."""
    res = client.post("/api/sign", data={"filename": sample_pdf.name})
    assert res.status_code == 422  # field credential tidak dikirim


def test_sign_rejects_invalid_fingerprint(sample_pdf: Path) -> None:
    """Sidik jari tidak cocok -> 401 Unauthorized dan PDF tidak ditandatangani."""
    _register_fake_passkey()
    login_options = client.post("/api/webauthn/login/options").json()
    auth = FakeAuthenticator()  # kunci berbeda -> tanda tangan tidak cocok
    assertion = auth.authentication_credential(login_options["challenge"])
    res = client.post(
        "/api/sign",
        data={
            "filename": sample_pdf.name,
            "credential": json.dumps(assertion),
            "tsa": "none",
        },
    )
    assert res.status_code == 401
    assert "unauthorized" in res.json()["detail"].lower()


def test_sign_with_passkey(sample_pdf: Path) -> None:
    """Sidik jari cocok -> sertifikat ditempelkan dan hasilnya tersimpan."""
    auth = _register_fake_passkey()
    login_options = client.post("/api/webauthn/login/options").json()
    assertion = auth.authentication_credential(login_options["challenge"])
    res = client.post(
        "/api/sign",
        data={
            "filename": sample_pdf.name,
            "credential": json.dumps(assertion),
            "tsa": "none",
            "signer_name": "Tes Web",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ok"] is True
    assert (ROOT / "signed" / body["signed"]).exists()


def test_sign_challenge_is_single_use(sample_pdf: Path) -> None:
    """Kredensial yang sama tidak dapat dipakai dua kali (challenge sekali pakai)."""
    auth = _register_fake_passkey()
    login_options = client.post("/api/webauthn/login/options").json()
    assertion = auth.authentication_credential(login_options["challenge"])
    data = {"filename": sample_pdf.name, "credential": json.dumps(assertion), "tsa": "none"}
    assert client.post("/api/sign", data=data).status_code == 200
    second = client.post("/api/sign", data=data)
    assert second.status_code == 401
    assert "unauthorized" in second.json()["detail"].lower()


def test_login_options_without_credentials() -> None:
    web.CRED_FILE.unlink(missing_ok=True)
    res = client.post("/api/webauthn/login/options")
    assert res.status_code == 400


def test_download_signed_file() -> None:
    signed = sorted((ROOT / "signed").glob("*.pdf"))
    assert signed, "tidak ada PDF hasil tanda tangan"
    res = client.get(f"/signed/{signed[0].name}")
    assert res.status_code == 200
    assert res.content.startswith(b"%PDF")


def test_download_rejects_traversal() -> None:
    res = client.get("/signed/..%5Ccerts%5Cdemo.p12")
    assert res.status_code == 404


def _register_fake_passkey() -> FakeAuthenticator:
    """Mendaftarkan authenticator tiruan sebagai passkey di server."""
    web.CRED_FILE.unlink(missing_ok=True)
    auth = FakeAuthenticator()
    reg_options = client.post("/api/webauthn/register/options").json()
    credential = auth.registration_credential(reg_options["challenge"])
    res = client.post(
        "/api/webauthn/register/verify",
        data={"credential": json.dumps(credential)},
    )
    assert res.status_code == 200, res.text
    return auth


def test_passkey_register_and_confirm() -> None:
    """Alur passkey lengkap dengan authenticator tiruan (bukan Windows Hello)."""
    auth = _register_fake_passkey()
    assert json.loads(web.CRED_FILE.read_text(encoding="utf-8"))

    login_options = client.post("/api/webauthn/login/options").json()
    assertion = auth.authentication_credential(login_options["challenge"])
    res = client.post(
        "/api/webauthn/login/verify",
        data={"credential": json.dumps(assertion)},
    )
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is True


def test_register_verify_rejects_bad_credential() -> None:
    client.post("/api/webauthn/register/options")
    res = client.post("/api/webauthn/register/verify", data={"credential": "bukan-json"})
    assert res.status_code == 400
    assert "JSON" in res.json()["detail"]
