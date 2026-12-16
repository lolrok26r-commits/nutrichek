"""Local accounts: an e-mail, a password and a personal data folder.

The account list lives in `accounts.json` next to `config.json`. Passwords are never stored: only a
scrypt hash with a per-account salt, so a copied file does not reveal them.

Every account owns a folder of its own (`users/<id>`), where the app keeps its database, settings,
usage ledger and speech cache. The first account made on an installation where NutriChek already has
data keeps the old folder (`default`), so upgrading never moves or loses anything.

Accounts are the foundation for syncing later: the folder holds only this account's data, and the
account id is stable, so a server can map it to a remote user without touching the storage code.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import uuid
from pathlib import Path
from typing import Any

DEFAULT_ID = "default"
FILE_NAME = "accounts.json"

# scrypt parameters: ~16 MB and a few dozen milliseconds, comfortable for a desktop login.
_SCRYPT_N = 2 ** 14
_SCRYPT_R = 8
_SCRYPT_P = 1
_DKLEN = 32

MIN_PASSWORD = 8
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")

ERR_INVALID_EMAIL = "invalid_email"
ERR_WEAK_PASSWORD = "weak_password"
ERR_EMAIL_TAKEN = "email_taken"
ERR_BAD_CREDENTIALS = "bad_credentials"
ERR_UNKNOWN_ACCOUNT = "unknown_account"
ERR_DELETE_DEFAULT = "cannot_delete_default"


class AccountError(ValueError):
    """A login or registration failure with a stable code the UI can translate."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _norm_email(email: Any) -> str:
    return str(email or "").strip().lower()


def _hash(password: str, salt: bytes, n: int = _SCRYPT_N, r: int = _SCRYPT_R, p: int = _SCRYPT_P) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=_DKLEN)


class Accounts:
    """accounts.json: registration, login and the personal folder of each account."""

    def __init__(self, base: str | os.PathLike):
        self.base = Path(base)
        self.path = self.base / FILE_NAME
        self._lock = threading.RLock()
        self._data = self._load()

    # ---- persistence -------------------------------------------------
    def _load(self) -> dict[str, Any]:
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        accounts = data.get("accounts")
        return {"version": 1,
                "accounts": accounts if isinstance(accounts, list) else [],
                "current": data.get("current") or None}

    def _save(self) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        tmp = str(self.path) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def _raw(self, account_id: str) -> dict[str, Any] | None:
        for a in self._data["accounts"]:
            if isinstance(a, dict) and a.get("id") == account_id:
                return a
        return None

    def _by_email(self, email: str) -> dict[str, Any] | None:
        for a in self._data["accounts"]:
            if isinstance(a, dict) and a.get("email") == email:
                return a
        return None

    # ---- public data -------------------------------------------------
    @staticmethod
    def public(account: dict[str, Any]) -> dict[str, Any]:
        return {"id": account.get("id"), "email": account.get("email"), "name": account.get("name") or "",
                "created_at": account.get("created_at"), "last_login_at": account.get("last_login_at")}

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self.public(a) for a in self._data["accounts"] if isinstance(a, dict)]

    def get(self, account_id: str) -> dict[str, Any] | None:
        with self._lock:
            account = self._raw(account_id)
            return self.public(account) if account else None

    @property
    def current(self) -> str | None:
        with self._lock:
            value = self._data.get("current")
            return value if self._raw(str(value)) else None

    def set_current(self, account_id: str | None) -> None:
        with self._lock:
            if account_id is not None and not self._raw(account_id):
                raise AccountError(ERR_UNKNOWN_ACCOUNT)
            self._data["current"] = account_id
            self._save()

    def empty(self) -> bool:
        with self._lock:
            return not self._data["accounts"]

    # ---- registration and login --------------------------------------
    def register(self, email: str, password: str, name: str = "") -> dict[str, Any]:
        email = _norm_email(email)
        if not _EMAIL_RE.match(email):
            raise AccountError(ERR_INVALID_EMAIL)
        if len(str(password or "")) < MIN_PASSWORD:
            raise AccountError(ERR_WEAK_PASSWORD)
        with self._lock:
            if self._by_email(email):
                raise AccountError(ERR_EMAIL_TAKEN)
            account_id = DEFAULT_ID if (not self._data["accounts"] and self.has_legacy_data()) else uuid.uuid4().hex[:16]
            salt = secrets.token_bytes(16)
            now = time.time()
            account = {"id": account_id, "email": email, "name": str(name or "").strip(),
                       "salt": base64.b64encode(salt).decode("ascii"),
                       "hash": base64.b64encode(_hash(password, salt)).decode("ascii"),
                       "n": _SCRYPT_N, "r": _SCRYPT_R, "p": _SCRYPT_P,
                       "created_at": now, "last_login_at": now}
            self._data["accounts"].append(account)
            self._data["current"] = account_id
            self._save()
            self.profile_dir(account_id).mkdir(parents=True, exist_ok=True)
            return self.public(account)

    def login(self, email: str, password: str) -> dict[str, Any]:
        email = _norm_email(email)
        with self._lock:
            account = self._by_email(email)
            if account is None or not self._check(account, password):
                raise AccountError(ERR_BAD_CREDENTIALS)
            account["last_login_at"] = time.time()
            self._data["current"] = account["id"]
            self._save()
            return self.public(account)

    def verify(self, account_id: str, password: str) -> bool:
        """Password check without changing the current account (used when resuming a session)."""
        with self._lock:
            account = self._raw(account_id)
            return bool(account and self._check(account, password))

    def change_password(self, account_id: str, old: str, new: str) -> None:
        if len(str(new or "")) < MIN_PASSWORD:
            raise AccountError(ERR_WEAK_PASSWORD)
        with self._lock:
            account = self._raw(account_id)
            if account is None or not self._check(account, old):
                raise AccountError(ERR_BAD_CREDENTIALS)
            salt = secrets.token_bytes(16)
            account["salt"] = base64.b64encode(salt).decode("ascii")
            account["hash"] = base64.b64encode(_hash(new, salt)).decode("ascii")
            self._save()

    def remove(self, account_id: str, password: str) -> bool:
        """Drop the account and its personal folder. The shared folder of the first account is kept."""
        with self._lock:
            account = self._raw(account_id)
            if account is None or not self._check(account, password):
                raise AccountError(ERR_BAD_CREDENTIALS)
            if account.get("id") == DEFAULT_ID:
                raise AccountError(ERR_DELETE_DEFAULT)
            self._data["accounts"] = [a for a in self._data["accounts"] if a is not account]
            if self._data.get("current") == account.get("id"):
                self._data["current"] = None
            self._save()
        _remove_tree(self.profile_dir(account_id))
        return True

    @staticmethod
    def _check(account: dict[str, Any], password: str) -> bool:
        try:
            salt = base64.b64decode(account.get("salt") or "")
            expected = base64.b64decode(account.get("hash") or "")
            got = _hash(password or "", salt, int(account.get("n") or _SCRYPT_N),
                        int(account.get("r") or _SCRYPT_R), int(account.get("p") or _SCRYPT_P))
        except Exception:
            return False
        return hmac.compare_digest(got, expected)

    # ---- folders ------------------------------------------------------
    def profile_dir(self, account_id: str) -> Path:
        """The personal data folder. The first account keeps the old shared one."""
        if account_id == DEFAULT_ID:
            return self.base
        return self.base / "users" / account_id

    def has_legacy_data(self) -> bool:
        """True when the installation already has data from before accounts existed."""
        return any((self.base / name).exists() for name in ("config.json", "nutrichek.db"))


def _remove_tree(path: Path) -> None:
    for root, dirs, files in os.walk(path, topdown=False):
        for name in files:
            try:
                os.remove(os.path.join(root, name))
            except OSError:
                pass
        for name in dirs:
            try:
                os.rmdir(os.path.join(root, name))
            except OSError:
                pass
    try:
        path.rmdir()
    except OSError:
        pass
