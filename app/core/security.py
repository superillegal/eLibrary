import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from jwt import InvalidTokenError

from app.core.config import Settings
from app.models import User
from app.schemas.auth import TokenPair


TokenKind = Literal["access", "refresh"]


def _derive_key(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=2**15,
        r=8,
        p=3,
        maxmem=64 * 1024 * 1024,
        dklen=32,
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _derive_key(password, salt)
    return f"scrypt-v1${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    version, salt_hex, digest_hex = encoded.split("$")
    return version == "scrypt-v1" and hmac.compare_digest(
        _derive_key(password, bytes.fromhex(salt_hex)), bytes.fromhex(digest_hex)
    )


def password_version(user: User, settings: Settings) -> str:
    # Binding JWTs to this fingerprint revokes them when the password changes.
    return hmac.digest(
        settings.jwt_secret.encode(), user.password_hash.encode(), "sha256"
    ).hex()


def make_token_pair(user: User, settings: Settings) -> TokenPair:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user.id),
        "iat": now,
        "version": password_version(user, settings),
    }

    def encode(kind: TokenKind, lifetime: timedelta) -> str:
        return jwt.encode(
            {
                **claims,
                "kind": kind,
                "exp": now + lifetime,
                "jti": secrets.token_hex(16),
            },
            settings.jwt_secret,
            algorithm="HS256",
        )

    return TokenPair(
        access_token=encode("access", timedelta(minutes=settings.access_minutes)),
        refresh_token=encode("refresh", timedelta(days=settings.refresh_days)),
    )


def token_identity(token: str, kind: TokenKind, settings: Settings) -> tuple[int, str]:
    claims = jwt.decode(
        token,
        settings.jwt_secret,
        algorithms=["HS256"],
        options={"require": ["sub", "exp", "iat", "jti", "kind", "version"]},
    )
    if claims["kind"] != kind:
        raise InvalidTokenError("Unexpected token kind")
    return int(claims["sub"]), claims["version"]
