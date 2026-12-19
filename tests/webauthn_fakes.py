"""Simulasi authenticator WebAuthn untuk tes (tanpa perangkat keras).

Membangun attestation "none" saat registrasi dan assertion yang ditandatangani
dengan kunci ECDSA P-256 di perangkat lunak, agar alur server bisa diuji
end-to-end.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers import bytes_to_base64url

RP_ID = "localhost"
ORIGIN = "http://localhost:8000"


@dataclass
class FakeAuthenticator:
    """Authenticator ECDSA P-256 sederhana."""

    key: ec.EllipticCurvePrivateKey = field(
        default_factory=lambda: ec.generate_private_key(ec.SECP256R1())
    )
    credential_id: bytes = field(default_factory=lambda: hashlib.sha256(b"cred").digest()[:16])
    sign_count: int = 0

    # ------------------------------------------------------------- helpers
    @staticmethod
    def _client_data(kind: str, challenge_b64: str) -> bytes:
        return json.dumps(
            {
                "type": kind,
                "challenge": challenge_b64,
                "origin": ORIGIN,
                "crossOrigin": False,
            }
        ).encode()

    @staticmethod
    def _cose_public_key(key: ec.EllipticCurvePublicKey) -> dict[int, int]:
        numbers = key.public_numbers()
        return {
            1: 2,  # kty: EC2
            3: -7,  # alg: ES256
            -1: 1,  # crv: P-256
            -2: numbers.x.to_bytes(32, "big"),
            -3: numbers.y.to_bytes(32, "big"),
        }

    # ------------------------------------------------------- registrasi
    def registration_credential(self, challenge_b64: str) -> dict:
        client_data = self._client_data("webauthn.create", challenge_b64)
        auth_data = (
            hashlib.sha256(RP_ID.encode()).digest()  # rpIdHash
            + bytes([0x45])  # flags: UP + UV + AT
            + self.sign_count.to_bytes(4, "big")
            + b"\x00" * 16  # aaguid
            + len(self.credential_id).to_bytes(2, "big")
            + self.credential_id
            + cbor2.dumps(self._cose_public_key(self.key.public_key()))
        )
        attestation_object = cbor2.dumps(
            {"fmt": "none", "attStmt": {}, "authData": auth_data}
        )
        return {
            "id": bytes_to_base64url(self.credential_id),
            "rawId": bytes_to_base64url(self.credential_id),
            "type": "public-key",
            "response": {
                "clientDataJSON": bytes_to_base64url(client_data),
                "attestationObject": bytes_to_base64url(attestation_object),
                "transports": ["internal"],
            },
            "clientExtensionResults": {},
        }

    # ------------------------------------------------------- autentikasi
    def authentication_credential(self, challenge_b64: str) -> dict:
        self.sign_count += 1
        client_data = self._client_data("webauthn.get", challenge_b64)
        auth_data = (
            hashlib.sha256(RP_ID.encode()).digest()
            + bytes([0x05])  # flags: UP + UV
            + self.sign_count.to_bytes(4, "big")
        )
        signature = self.key.sign(
            auth_data + hashlib.sha256(client_data).digest(),
            ec.ECDSA(hashes.SHA256()),
        )
        return {
            "id": bytes_to_base64url(self.credential_id),
            "rawId": bytes_to_base64url(self.credential_id),
            "type": "public-key",
            "response": {
                "clientDataJSON": bytes_to_base64url(client_data),
                "authenticatorData": bytes_to_base64url(auth_data),
                "signature": bytes_to_base64url(signature),
                "userHandle": None,
            },
            "clientExtensionResults": {},
        }
