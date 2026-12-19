"""Aplikasi web demo TTE: pilih PDF, konfirmasi dengan passkey, lalu tanda tangan.

Alur:
  1. User memilih file PDF (dari input/ atau upload).
  2. User mendaftarkan passkey (sekali) dan mengonfirmasi dengan sidik jari/PIN
     melalui WebAuthn (Windows Hello, Touch ID, dll.).
  3. Setelah konfirmasi lolos, sertifikat ditempelkan ke PDF (TSA + LTV)
     dan hasilnya disimpan di signed/.

Jalankan:  uvicorn app.web:app --reload --port 8000
Buka:      http://localhost:8000
"""
from __future__ import annotations

import base64
import json
import os
import secrets
import sys
import uuid
from pathlib import Path

# Izinkan impor modul saudara (sign_pdf, trust) walau dijalankan sebagai paket.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from sign_pdf import DEFAULT_PASSPHRASE, DEFAULT_P12, SIGNED_DIR, sign_pdf
from trust import build_validation_context

ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT / "input"
DATA_DIR = ROOT / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
CRED_FILE = DATA_DIR / "webauthn_credentials.json"
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

# Di deploy (mis. Railway) atur lewat env var: TTE_RP_ID & TTE_ORIGIN.
# WebAuthn hanya berjalan di localhost atau HTTPS.
RP_ID = os.environ.get("TTE_RP_ID", "localhost")
RP_NAME = "Demo TTE"
ORIGIN = os.environ.get("TTE_ORIGIN", "http://localhost:8000")

app = FastAPI(title="Demo TTE")
app.mount(
    "/static",
    StaticFiles(directory=str(Path(__file__).resolve().parent / "static")),
    name="static",
)
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


# --------------------------------------------------------------------------- #
# Penyimpanan sederhana (JSON) untuk kredensial passkey & challenge.
# --------------------------------------------------------------------------- #
def _load_credentials() -> list[dict]:
    if CRED_FILE.exists():
        return json.loads(CRED_FILE.read_text(encoding="utf-8"))
    return []


def _save_credentials(creds: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CRED_FILE.write_text(json.dumps(creds, indent=2), encoding="utf-8")


# Challenge disimpan di memori (cukup untuk demo satu proses server).
_challenges: dict[str, str] = {}


def _session_id(request: Request) -> str:
    return request.cookies.get("tte_session") or secrets.token_urlsafe(16)


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    pdfs = sorted(p.name for p in INPUT_DIR.glob("*.pdf")) if INPUT_DIR.is_dir() else []
    signed: list[str] = []
    if SIGNED_DIR.is_dir():
        signed = sorted(
            (p.name for p in SIGNED_DIR.glob("*.pdf")),
            key=lambda n: (SIGNED_DIR / n).stat().st_mtime,
            reverse=True,
        )
    return templates.TemplateResponse(
        request, "index.html", {"pdfs": pdfs, "signed": signed}
    )


@app.post("/api/upload")
async def upload_pdf(file: UploadFile = File(...)) -> JSONResponse:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="File harus berformat PDF")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    file_id = uuid.uuid4().hex
    dest = UPLOAD_DIR / f"{file_id}-{Path(file.filename).name}"
    content = await file.read()
    if not content.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="Isi file bukan PDF yang valid")
    dest.write_bytes(content)
    return JSONResponse({"file_id": file_id, "filename": dest.name})


def _parse_credential(raw: str) -> dict:
    """Mengubah field form `credential` (string JSON) menjadi dict tervalidasi."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400, detail=f"Kredensial passkey bukan JSON yang valid: {exc}"
        )
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="Kredensial passkey harus berupa objek JSON")
    for key in ("id", "type", "response"):
        if key not in data:
            raise HTTPException(
                status_code=400, detail=f"Kredensial passkey tidak lengkap: '{key}' diperlukan"
            )
    if not isinstance(data["response"], dict):
        raise HTTPException(status_code=400, detail="Field 'response' harus berupa objek")
    return data


def _resolve_pdf(file_id: str | None, filename: str | None) -> Path:
    """Menentukan path PDF dari file_id (upload) atau nama file di input/."""
    if file_id:
        matches = list(UPLOAD_DIR.glob(f"{file_id}-*.pdf"))
        if not matches:
            raise HTTPException(status_code=404, detail="File upload tidak ditemukan")
        return matches[0]
    if filename:
        candidate = (INPUT_DIR / Path(filename).name).resolve()
        if candidate.parent != INPUT_DIR.resolve() or not candidate.exists():
            raise HTTPException(status_code=404, detail="File tidak ditemukan di input/")
        return candidate
    raise HTTPException(status_code=400, detail="Pilih file PDF terlebih dahulu")


# --------------------------------------------------------------------------- #
# WebAuthn (passkey)
# --------------------------------------------------------------------------- #
@app.post("/api/webauthn/register/options")
async def register_options(request: Request) -> JSONResponse:
    sid = _session_id(request)
    creds = _load_credentials()
    options = generate_registration_options(
        rp_id=RP_ID,
        rp_name=RP_NAME,
        user_id=f"demo-user-{sid}".encode(),
        user_name=f"demo-user-{sid[:8]}",
        user_display_name="Demo TTE User",
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(c["credential_id"]))
            for c in creds
        ],
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    _challenges[f"reg:{sid}"] = bytes_to_base64url(options.challenge)
    resp = JSONResponse(json.loads(options_to_json(options)))
    resp.set_cookie("tte_session", sid, httponly=True, samesite="lax")
    return resp


@app.post("/api/webauthn/register/verify")
async def register_verify(request: Request, credential: str = Form(...)) -> JSONResponse:
    sid = _session_id(request)
    challenge = _challenges.pop(f"reg:{sid}", None)
    if not challenge:
        raise HTTPException(status_code=400, detail="Challenge tidak ditemukan")
    try:
        result = verify_registration_response(
            credential=_parse_credential(credential),
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=RP_ID,
            expected_origin=ORIGIN,
            require_user_verification=True,
        )
    except Exception as exc:  # noqa: BLE001 - pesan diteruskan ke klien
        raise HTTPException(status_code=400, detail=f"Registrasi passkey gagal: {exc}")
    creds = _load_credentials()
    creds.append(
        {
            "credential_id": bytes_to_base64url(result.credential_id),
            "public_key": base64.b64encode(result.credential_public_key).decode(),
            "sign_count": result.sign_count,
        }
    )
    _save_credentials(creds)
    return JSONResponse({"ok": True, "message": "Passkey berhasil didaftarkan"})


@app.post("/api/webauthn/login/options")
async def login_options(request: Request) -> JSONResponse:
    sid = _session_id(request)
    creds = _load_credentials()
    if not creds:
        raise HTTPException(
            status_code=400,
            detail="Belum ada passkey. Daftarkan passkey terlebih dahulu.",
        )
    options = generate_authentication_options(
        rp_id=RP_ID,
        allow_credentials=[
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(c["credential_id"]))
            for c in creds
        ],
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    _challenges[f"login:{sid}"] = bytes_to_base64url(options.challenge)
    resp = JSONResponse(json.loads(options_to_json(options)))
    resp.set_cookie("tte_session", sid, httponly=True, samesite="lax")
    return resp


def _verify_passkey(sid: str, credential: str) -> str:
    """Memverifikasi sidik jari/passkey untuk satu aksi (challenge sekali pakai).

    Mengembalikan pesan sukses; melempar 401 Unauthorized jika gagal.
    """
    challenge = _challenges.pop(f"login:{sid}", None)
    if not challenge:
        raise HTTPException(
            status_code=401, detail="Unauthorized: challenge passkey tidak ditemukan"
        )
    cred = _parse_credential(credential)
    creds = {c["credential_id"]: c for c in _load_credentials()}
    raw_id = cred.get("rawId") or cred.get("id")
    stored = creds.get(raw_id)
    if stored is None:
        raise HTTPException(status_code=401, detail="Unauthorized: passkey tidak dikenal")
    try:
        result = verify_authentication_response(
            credential=cred,
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=RP_ID,
            expected_origin=ORIGIN,
            credential_public_key=base64.b64decode(stored["public_key"]),
            credential_current_sign_count=stored["sign_count"],
            require_user_verification=True,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=401,
            detail=f"Unauthorized: sidik jari tidak cocok atau ditolak ({exc})",
        )
    stored["sign_count"] = result.new_sign_count
    _save_credentials(list(creds.values()))
    return "Sidik jari terverifikasi"


@app.post("/api/webauthn/login/verify")
async def login_verify(request: Request, credential: str = Form(...)) -> JSONResponse:
    """Verifikasi passkey terpisah (opsional); /api/sign juga memverifikasi sendiri."""
    return JSONResponse({"ok": True, "message": _verify_passkey(_session_id(request), credential)})


# --------------------------------------------------------------------------- #
# Tanda tangan
# --------------------------------------------------------------------------- #
@app.post("/api/sign")
async def sign(
    request: Request,
    file_id: str | None = Form(None),
    filename: str | None = Form(None),
    signer_name: str = Form("Demo TTE Signer"),
    reason: str = Form("Persetujuan dokumen"),
    location: str = Form("Jakarta"),
    tsa: str = Form("digicert"),
    credential: str = Form(...),
) -> JSONResponse:
    # Konfirmasi sidik jari/passkey wajib untuk aksi tanda tangan ini.
    _verify_passkey(_session_id(request), credential)
    pdf_in = _resolve_pdf(file_id, filename)
    if not DEFAULT_P12.exists():
        raise HTTPException(
            status_code=500,
            detail="Sertifikat belum dibuat. Jalankan: python app/generate_cert.py",
        )
    out = SIGNED_DIR / f"{pdf_in.stem}-signed.pdf"
    validation_context = None
    if tsa and tsa != "none":
        validation_context = build_validation_context(
            extra_certs=[ROOT / "certs" / "demo-cert.pem"]
        )
    try:
        # sign_pdf menjalankan asyncio.run() di dalamnya, jadi harus berjalan di
        # thread terpisah (bukan di event loop server).
        from starlette.concurrency import run_in_threadpool

        await run_in_threadpool(
            sign_pdf,
            pdf_in=pdf_in,
            pdf_out=out,
            p12_path=DEFAULT_P12,
            passphrase=DEFAULT_PASSPHRASE,
            signer_name=signer_name,
            reason=reason,
            location=location,
            tsa=None if tsa == "none" else tsa,
            validation_context=validation_context,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Gagal menandatangani: {exc}")
    return JSONResponse(
        {
            "ok": True,
            "signed": out.name,
            "ltv": validation_context is not None,
            "tsa": tsa,
            "download_url": f"/signed/{out.name}",
        }
    )


@app.get("/signed/{name}")
def download_signed(name: str) -> FileResponse:
    path = (SIGNED_DIR / Path(name).name).resolve()
    if path.parent != SIGNED_DIR.resolve() or not path.exists():
        raise HTTPException(status_code=404, detail="File tidak ditemukan")
    return FileResponse(path, media_type="application/pdf", filename=path.name)
