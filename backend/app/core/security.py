import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import Settings
from app.core.exceptions import AppError

_password_hasher = PasswordHasher()

_PASSWORD_UPPER_RE = re.compile(r"[A-Z]")
_PASSWORD_LOWER_RE = re.compile(r"[a-z]")
_PASSWORD_DIGIT_RE = re.compile(r"\d")
_PASSWORD_SYMBOL_RE = re.compile(r"[^A-Za-z0-9]")


def validate_password_strength(password: str) -> None:
    """Enforce minimum password length and character complexity."""
    issues: list[str] = []
    if len(password) < 12:
        issues.append("at least 12 characters")
    if not _PASSWORD_UPPER_RE.search(password):
        issues.append("one uppercase letter")
    if not _PASSWORD_LOWER_RE.search(password):
        issues.append("one lowercase letter")
    if not _PASSWORD_DIGIT_RE.search(password):
        issues.append("one digit")
    if not _PASSWORD_SYMBOL_RE.search(password):
        issues.append("one special character")

    if issues:
        raise AppError(
            code="WEAK_PASSWORD",
            message="Password must contain " + ", ".join(issues) + ".",
            status_code=422,
        )


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return bool(_password_hasher.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError):
        return False


def generate_refresh_token() -> str:
    """Generate a 256-bit cryptographically random opaque refresh token."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """Compute SHA-256 hex digest of an opaque refresh token for database storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(
    *,
    user_id: UUID,
    session_family_id: UUID,
    settings: Settings,
) -> tuple[str, int]:
    """Create a short-lived signed JWT access token."""
    now = datetime.now(UTC)
    ttl_seconds = settings.access_token_expire_minutes * 60
    expires_at = now + timedelta(seconds=ttl_seconds)

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "sid": str(session_family_id),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, ttl_seconds


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate a business user JWT access token."""
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "sid", "type", "exp", "iat"]},
        )
    except jwt.PyJWTError as exc:
        raise AppError(
            code="INVALID_TOKEN",
            message="Invalid or expired access token.",
            status_code=401,
        ) from exc

    if payload.get("type") != "access":
        raise AppError(
            code="INVALID_TOKEN",
            message="Invalid token type.",
            status_code=401,
        )
    return payload


def create_customer_token(
    *,
    customer_id: UUID,
    organization_id: UUID,
    settings: Settings,
) -> tuple[str, int]:
    """Create a tenant-scoped JWT for customer portal/widget sessions."""
    now = datetime.now(UTC)
    ttl_seconds = settings.customer_token_expire_minutes * 60
    expires_at = now + timedelta(seconds=ttl_seconds)

    payload: dict[str, Any] = {
        "sub": str(customer_id),
        "org_id": str(organization_id),
        "type": "customer",
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, ttl_seconds


def decode_customer_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate a tenant-scoped customer portal JWT."""
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "org_id", "type", "exp", "iat"]},
        )
    except jwt.PyJWTError as exc:
        raise AppError(
            code="INVALID_CUSTOMER_TOKEN",
            message="Invalid or expired customer session token.",
            status_code=401,
        ) from exc

    if payload.get("type") != "customer":
        raise AppError(
            code="INVALID_CUSTOMER_TOKEN",
            message="Invalid customer token type.",
            status_code=401,
        )
    return payload
