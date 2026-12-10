"""Argon2id password hashing, email normalization, opaque session tokens, and CSRF helpers."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.config import SecuritySettings

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_PASSWORD_HASHER = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().isoformat(timespec="microseconds")


def parse_utc_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def future_utc_iso(*, hours: int = 0, seconds: int = 0) -> str:
    return (utc_now() + timedelta(hours=hours, seconds=seconds)).isoformat(timespec="microseconds")


def normalize_email(raw_email: str) -> tuple[str, str]:
    """Return (normalized_email, clean_display_email) or raise ValueError."""
    display = (raw_email or "").strip()
    normalized = display.lower()
    if not normalized or len(normalized) > 254 or not EMAIL_RE.match(normalized):
        raise ValueError("Please enter a valid email address.")
    return normalized, display


def validate_password_policy(password: str, settings: SecuritySettings) -> None:
    """Enforce reasonable minimum length while accepting long passphrases."""
    if not isinstance(password, str):
        raise ValueError("Password must be text.")
    if len(password) < settings.min_password_length:
        raise ValueError(
            f"Password must be at least {settings.min_password_length} characters long. "
            "Passphrases with spaces are supported."
        )
    if len(password) > settings.max_password_length:
        raise ValueError(
            f"Password must be at most {settings.max_password_length} characters long."
        )
    if not password.strip():
        raise ValueError("Password cannot consist only of spaces.")


def hash_password(password: str) -> str:
    """Hash a password using Argon2id."""
    return _PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, candidate_password: str) -> tuple[bool, bool]:
    """Verify password against Argon2id hash. Returns (is_valid, needs_rehash)."""
    try:
        valid = _PASSWORD_HASHER.verify(password_hash, candidate_password)
        return bool(valid), _PASSWORD_HASHER.check_needs_rehash(password_hash)
    except (VerifyMismatchError, InvalidHashError):
        return False, False


def generate_opaque_token() -> str:
    """Return a 256-bit cryptographically random URL-safe opaque token."""
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str, secret: str | None = None) -> str:
    """Deterministically hash an opaque session token before database storage."""
    raw_bytes = raw_token.encode("utf-8")
    if secret:
        return hmac.new(secret.encode("utf-8"), raw_bytes, hashlib.sha256).hexdigest()
    return hashlib.sha256(raw_bytes).hexdigest()


def verify_csrf_token(expected_token: str, provided_token: str | None) -> bool:
    if not expected_token or not provided_token:
        return False
    return hmac.compare_digest(expected_token, provided_token.strip())
