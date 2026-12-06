"""Passwords and tokens (ADR 0009).

- Passwords: argon2id.
- Access token: short-lived signed JWT carrying the user and the refresh-token family.
- Refresh token: opaque random string. Only its SHA-256 hash is stored.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import Settings

_hasher = PasswordHasher()  # argon2id with the library's current recommended parameters
_ALGORITHM = "HS256"
_AUDIENCE = "forge-api"

# Verified against when the account does not exist, so a miss costs the same as a hit.
_DUMMY_HASH = _hasher.hash("forge-dummy-password-for-timing")


class InvalidTokenError(Exception):
    """The access token is missing, malformed, expired or not ours."""


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Constant-shape check: always runs one argon2 verification."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: UUID
    family_id: UUID


def create_access_token(
    user_id: UUID, family_id: UUID, settings: Settings, now: datetime | None = None
) -> tuple[str, int]:
    issued = now or datetime.now(UTC)
    ttl = settings.access_token_ttl_s
    payload = {
        "sub": str(user_id),
        "fam": str(family_id),
        "aud": _AUDIENCE,
        "iat": issued,
        "exp": issued + timedelta(seconds=ttl),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=_ALGORITHM), ttl


def decode_access_token(token: str, settings: Settings) -> AccessClaims:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[_ALGORITHM],
            audience=_AUDIENCE,
            options={"require": ["sub", "fam", "exp", "iat", "aud"]},
        )
        return AccessClaims(UUID(payload["sub"]), UUID(payload["fam"]))
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise InvalidTokenError(str(exc)) from exc


def new_refresh_token() -> tuple[str, str]:
    """Returns (token for the client, hash for the database)."""
    raw = secrets.token_urlsafe(48)
    return raw, hash_refresh_token(raw)


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
