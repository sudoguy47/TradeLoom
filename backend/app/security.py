"""Password hashing (Argon2id, legacy PBKDF2 verify-only) and JWT helpers."""
import hashlib
import hmac
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from .config import get_settings

settings = get_settings()
ALGO = "HS256"

# Argon2id parameters: 64 MiB memory, 3 iterations, parallelism 1
# (measured ~73ms/hash on the dev workstation; OWASP 2nd-recommendation profile).
_ARGON2 = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1)

# Small denylist of ubiquitous breached passwords (exact, case-insensitive).
# Length/composition rules are intentionally minimal so passphrases and
# password managers work; this only blocks the most common credentials.
COMMON_PASSWORDS = {
    "password", "password1", "password123", "123456", "1234567", "12345678",
    "123456789", "1234567890", "123123", "qwerty", "qwerty123", "abc123",
    "letmein", "admin", "admin123", "administrator", "welcome", "welcome1",
    "monkey", "dragon", "football", "baseball", "iloveyou", "sunshine",
    "master", "shadow", "superman", "trustno1", "hello123", "passw0rd",
    "p@ssw0rd", "changeme", "secret", "demo1234", "test1234", "user1234",
}


def hash_password(password: str) -> str:
    """Hash with Argon2id (unique per-user salt inside the PHC string)."""
    return _ARGON2.hash(password)


def verify_password(password: str, stored: str) -> bool:
    """Verify against Argon2id or legacy PBKDF2-HMAC-SHA256 hashes."""
    if not stored:
        return False
    if stored.startswith("$argon2id$"):
        try:
            return _ARGON2.verify(stored, password)
        except VerifyMismatchError:
            return False
        except Exception:
            return False
    try:
        scheme, iterations, salt, hexhash = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iterations))
        return hmac.compare_digest(dk.hex(), hexhash)
    except Exception:
        return False


def needs_rehash(stored: str) -> bool:
    """True when the stored hash should be upgraded (anything not Argon2id)."""
    return not (stored or "").startswith("$argon2id$")


def validate_password_strength(password: str) -> str | None:
    """Return an error message, or None when the password is acceptable.

    Minimum length 8 (enforced by request schemas too); rejects ubiquitous
    breached passwords. No composition rules — passphrases welcome.
    """
    if not password or len(password) < 8:
        return "Password must be at least 8 characters long."
    if password.lower() in COMMON_PASSWORDS:
        return "This password is too common. Choose a unique passphrase."
    return None


def create_token(
    subject: str,
    token_type: str,
    expires_delta: timedelta,
    extra_claims: dict | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGO)


def create_access_token(user_id: str, token_version: int = 0, family_id: str | None = None) -> str:
    claims: dict = {"tv": token_version}
    if family_id:
        claims["fam"] = family_id
    return create_token(
        user_id, "access", timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES), claims
    )


def create_refresh_token(
    user_id: str,
    token_version: int = 0,
    family_id: str | None = None,
    jti: str | None = None,
) -> str:
    claims: dict = {"tv": token_version, "jti": jti or uuid.uuid4().hex}
    if family_id:
        claims["fam"] = family_id
    return create_token(
        user_id, "refresh", timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS), claims
    )


def hash_token(raw_token: str) -> str:
    """SHA-256 hash for storing opaque/refresh tokens at rest."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


MCP_TOKEN_PREFIX = "tlmcp_"  # nosec B105 -- public token-type prefix, not a secret


def generate_mcp_token() -> tuple[str, str, str]:
    """Mint an opaque MCP personal access token.

    Returns (raw_token, display_prefix, sha256_hash). The raw value is shown
    to the user exactly once; only the hash is ever persisted.
    """
    import secrets

    raw = MCP_TOKEN_PREFIX + secrets.token_urlsafe(40)
    return raw, raw[:14], hash_token(raw)


def decode_token(token: str, expected_type: str = "access") -> dict:
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGO])
    if payload.get("type") != expected_type:
        raise jwt.InvalidTokenError("Wrong token type")
    return payload
