"""Password and code hashing for the server. scrypt for passwords, PBKDF2 for short-lived codes."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

N, R, P = 2 ** 14, 8, 1
DKLEN = 32


def new_salt() -> bytes:
    return secrets.token_bytes(16)


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=N, r=R, p=P, dklen=DKLEN)


def check_password(password: str, salt_b64: str, hash_b64: str) -> bool:
    try:
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        got = hash_password(password or "", salt)
    except Exception:
        return False
    return hmac.compare_digest(got, expected)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(code: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", str(code).encode("utf-8"), salt.encode("ascii"), 100_000).hex()


def check_code(code: str, salt: str, expected: str) -> bool:
    return hmac.compare_digest(hash_code(code, salt), expected)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def new_id() -> str:
    return secrets.token_hex(12)
