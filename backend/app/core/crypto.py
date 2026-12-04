"""Symmetric encryption helpers for tenant tool credentials.

Tool auth headers are secrets: they are encrypted at rest and only decrypted
inside the deterministic executor immediately before an outbound request. API
schemas never expose the ciphertext or the plaintext.
"""

from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings


class CredentialDecryptionError(RuntimeError):
    """Raised when stored tool credentials cannot be decrypted."""


def _fernet(settings: Settings) -> Fernet:
    material = settings.app_encryption_key.get_secret_value().strip()
    if not material:
        # Local development fallback: derive a stable key from the JWT secret.
        # Production validation requires an explicit APP_ENCRYPTION_KEY.
        material = settings.jwt_secret_key
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_auth_config(payload: dict[str, Any], settings: Settings) -> str:
    """Encrypt a JSON-serializable auth config for storage."""
    serialized = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return _fernet(settings).encrypt(serialized).decode("ascii")


def decrypt_auth_config(ciphertext: str, settings: Settings) -> dict[str, Any]:
    """Decrypt a stored auth config, raising a clear error on tampering."""
    try:
        raw = _fernet(settings).decrypt(ciphertext.encode("ascii"))
    except (InvalidToken, ValueError) as exc:
        raise CredentialDecryptionError("Stored tool credentials could not be decrypted.") from exc
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CredentialDecryptionError("Stored tool credentials are malformed.") from exc
    if not isinstance(payload, dict):
        raise CredentialDecryptionError("Stored tool credentials are malformed.")
    return payload
