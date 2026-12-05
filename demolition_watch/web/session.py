"""Sessions, password checks and CSRF tokens.

Deliberately small: an HMAC-signed cookie with an expiry, and a constant-time
password comparison. No third-party auth service, no session table, no
plaintext password stored anywhere.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from demolition_watch import config

COOKIE_NAME = "dw_session"
SESSION_TTL_SECONDS = 12 * 60 * 60


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _sign(payload: bytes) -> bytes:
    return hmac.new(config.SECRET_KEY.encode("utf-8"), payload, hashlib.sha256).digest()


def issue(subject: str, ttl: int = SESSION_TTL_SECONDS) -> str:
    payload = json.dumps(
        {"sub": subject, "exp": int(time.time()) + ttl, "nonce": secrets.token_hex(8)},
        separators=(",", ":"),
    ).encode("utf-8")
    return f"{_b64encode(payload)}.{_b64encode(_sign(payload))}"


def verify(token: str | None) -> str | None:
    """Return the subject for a valid, unexpired token, or None. Fails closed."""
    if not token or "." not in token:
        return None
    payload_part, signature_part = token.split(".", 1)
    try:
        payload = _b64decode(payload_part)
        signature = _b64decode(signature_part)
    except (ValueError, base64.binascii.Error):
        return None
    if not hmac.compare_digest(signature, _sign(payload)):
        return None
    try:
        claims = json.loads(payload)
    except json.JSONDecodeError:
        return None
    if not isinstance(claims, dict):
        return None
    if claims.get("exp", 0) < int(time.time()):
        return None
    subject = claims.get("sub")
    return subject if isinstance(subject, str) and subject else None


def csrf_token(session_token: str) -> str:
    return _b64encode(_sign(("csrf:" + session_token).encode("utf-8")))


def csrf_valid(session_token: str, candidate: str | None) -> bool:
    if not candidate:
        return False
    return hmac.compare_digest(csrf_token(session_token), candidate)


def _pbkdf2(password: str, salt: bytes, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


def hash_password(password: str, iterations: int = 260_000) -> str:
    """Colon-separated so the hash survives .env files and shell interpolation."""
    salt = secrets.token_bytes(16)
    digest = _pbkdf2(password, salt, iterations)
    return "pbkdf2_sha256:{}:{}:{}".format(
        iterations, _b64encode(salt), _b64encode(digest)
    )


def check_password(password: str) -> bool:
    """Constant-time password check. Returns False when admin access is unset."""
    if config.ADMIN_PASSWORD_HASH:
        try:
            stored = config.ADMIN_PASSWORD_HASH
            separator = ":" if stored.count(":") >= 3 else "$"
            scheme, iterations, salt, digest = stored.split(separator)
            if scheme != "pbkdf2_sha256":
                return False
            expected = _b64decode(digest)
            actual = _pbkdf2(password, _b64decode(salt), int(iterations))
            return hmac.compare_digest(expected, actual)
        except (ValueError, base64.binascii.Error):
            return False
    if config.ADMIN_PASSWORD:
        return hmac.compare_digest(config.ADMIN_PASSWORD, password)
    return False


def admin_configured() -> bool:
    return bool(config.ADMIN_PASSWORD_HASH or config.ADMIN_PASSWORD)
