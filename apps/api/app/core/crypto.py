"""Envelope-less AES-256-GCM for small secrets (provider credentials).

Ciphertext format: "<key_id>:<base64(nonce|ciphertext|tag)>". The key id allows rotation:
add the new key, re-encrypt, retire the old one.
"""

from __future__ import annotations

import base64
import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


def _key() -> tuple[str, bytes]:
    s = get_settings()
    raw = base64.b64decode(s.credentials_kek.get_secret_value())
    if len(raw) != 32:
        raise ValueError("CREDENTIALS_KEK must decode to 32 bytes")
    return s.credentials_kek_id, raw


def encrypt_json(data: dict[str, Any], *, aad: str) -> str:
    key_id, key = _key()
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, json.dumps(data).encode(), aad.encode())
    return f"{key_id}:{base64.b64encode(nonce + ct).decode()}"


def decrypt_json(token: str, *, aad: str) -> dict[str, Any]:
    key_id, key = _key()
    kid, _, payload = token.partition(":")
    if kid != key_id:
        raise ValueError(f"Unknown credentials key id {kid!r}")
    blob = base64.b64decode(payload)
    plain = AESGCM(key).decrypt(blob[:12], blob[12:], aad.encode())
    result: dict[str, Any] = json.loads(plain)
    return result
