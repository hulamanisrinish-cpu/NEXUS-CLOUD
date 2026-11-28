"""Password hashing, JWT issuance/verification and API-key primitives."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import settings

TokenType = Literal["access", "refresh"]

# Argon2id with conservative, explicitly documented parameters.
_password_hasher = PasswordHasher(
    time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16
)

API_KEY_PREFIX = "nxs"


class TokenError(Exception):
    """Raised when a JWT is missing, malformed, expired or has the wrong claims."""


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _password_hasher.verify(hashed, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(hashed: str) -> bool:
    try:
        return _password_hasher.check_needs_rehash(hashed)
    except InvalidHashError:
        return True


def _now() -> datetime:
    return datetime.now(UTC)


def create_token(
    *,
    subject: str,
    token_type: TokenType,
    expires_delta: timedelta,
    jti: str | None = None,
    family: str | None = None,
    extra: dict[str, Any] | None = None,
) -> tuple[str, str, datetime]:
    """Create a signed JWT. Returns (token, jti, expires_at)."""
    issued_at = _now()
    expires_at = issued_at + expires_delta
    token_id = jti or uuid.uuid4().hex
    payload: dict[str, Any] = {
        "sub": subject,
        "jti": token_id,
        "iat": int(issued_at.timestamp()),
        "nbf": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "type": token_type,
    }
    if family:
        payload["family"] = family
    if extra:
        payload.update(extra)
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, token_id, expires_at


def decode_token(token: str, expected_type: TokenType) -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            audience=settings.JWT_AUDIENCE,
            issuer=settings.JWT_ISSUER,
            options={"require": ["exp", "iat", "sub", "jti", "aud", "iss"]},
        )
    except jwt.PyJWTError as exc:  # includes expiry, audience and issuer errors
        raise TokenError("Invalid or expired token") from exc

    if payload.get("type") != expected_type:
        raise TokenError("Unexpected token type")
    return payload


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_api_key(key: str) -> str:
    """API keys are high-entropy, so a keyed SHA-256 is appropriate here."""
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"), key.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def generate_api_key() -> tuple[str, str, str]:
    """Returns (plaintext_key, prefix, hash). The plaintext is shown once."""
    prefix = f"{API_KEY_PREFIX}_{secrets.token_hex(4)}"
    secret = secrets.token_urlsafe(32)
    key = f"{prefix}_{secret}"
    return key, prefix, hash_api_key(key)


def constant_time_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def access_token_ttl() -> timedelta:
    return timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)


def refresh_token_ttl() -> timedelta:
    return timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
