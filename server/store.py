"""SQLite storage of the sync server: users, one-time codes, tokens and rate-limit counters.

SQLite keeps the first deployment simple (one file, no services). Everything is behind a lock, because
a WSGI server may handle several requests in threads; moving to Postgres later touches only this file.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from typing import Any

from . import security

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    email       TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL DEFAULT '',
    salt        TEXT NOT NULL,
    hash        TEXT NOT NULL,
    verified_at REAL,
    created_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS codes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose    TEXT NOT NULL,
    code_hash  TEXT NOT NULL,
    salt       TEXT NOT NULL,
    expires_at REAL NOT NULL,
    attempts   INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_codes_user ON codes(user_id, purpose);
CREATE TABLE IF NOT EXISTS tokens (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    last_seen  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tokens_user ON tokens(user_id);
CREATE TABLE IF NOT EXISTS rate (
    key          TEXT PRIMARY KEY,
    window_start REAL NOT NULL,
    count        INTEGER NOT NULL
);
"""


class Store:
    def __init__(self, path: str, code_ttl: int = 900, token_ttl: int = 30 * 24 * 3600,
                 max_attempts: int = 5, rate_window: int = 600, rate_max: int = 10):
        folder = os.path.dirname(os.path.abspath(path))
        if folder:
            os.makedirs(folder, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self.code_ttl = code_ttl
        self.token_ttl = token_ttl
        self.max_attempts = max_attempts
        self.rate_window = rate_window
        self.rate_max = rate_max
        with self._lock:
            self._db.executescript(SCHEMA)
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- users --------------------------------------------------------
    def create_user(self, email: str, password: str, name: str = "") -> dict[str, Any]:
        salt = security.new_salt()
        now = time.time()
        user = {"id": security.new_id(), "email": email, "name": (name or "").strip()[:200],
                "salt": security.b64(salt), "hash": security.b64(security.hash_password(password, salt)),
                "verified_at": None, "created_at": now}
        with self._lock:
            self._db.execute(
                "INSERT INTO users (id, email, name, salt, hash, verified_at, created_at) VALUES (?,?,?,?,?,?,?)",
                (user["id"], user["email"], user["name"], user["salt"], user["hash"], None, now),
            )
            self._db.commit()
        return user

    def user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        return dict(row) if row else None

    def user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None

    def mark_verified(self, user_id: str) -> None:
        with self._lock:
            self._db.execute("UPDATE users SET verified_at = ? WHERE id = ?", (time.time(), user_id))
            self._db.commit()

    def set_name(self, user_id: str, name: str) -> None:
        with self._lock:
            self._db.execute("UPDATE users SET name = ? WHERE id = ?", ((name or "").strip()[:200], user_id))
            self._db.commit()

    def set_password(self, user_id: str, password: str) -> None:
        salt = security.new_salt()
        with self._lock:
            self._db.execute("UPDATE users SET salt = ?, hash = ? WHERE id = ?",
                             (security.b64(salt), security.b64(security.hash_password(password, salt)), user_id))
            self._db.execute("DELETE FROM tokens WHERE user_id = ?", (user_id,))   # other devices sign out
            self._db.commit()

    @staticmethod
    def public_user(user: dict[str, Any]) -> dict[str, Any]:
        return {"id": user.get("id"), "email": user.get("email"), "name": user.get("name") or "",
                "verified": bool(user.get("verified_at")), "created_at": user.get("created_at")}

    # ---- one-time codes ----------------------------------------------
    def issue_code(self, user_id: str, purpose: str) -> str:
        """Make a new code for the user; the old ones of that purpose stop working."""
        code = security.new_code()
        salt = security.new_id()
        now = time.time()
        with self._lock:
            self._db.execute("DELETE FROM codes WHERE user_id = ? AND purpose = ?", (user_id, purpose))
            self._db.execute(
                "INSERT INTO codes (user_id, purpose, code_hash, salt, expires_at, attempts, created_at) "
                "VALUES (?,?,?,?,?,0,?)",
                (user_id, purpose, security.hash_code(code, salt), salt, now + self.code_ttl, now),
            )
            self._db.commit()
        return code

    def consume_code(self, user_id: str, purpose: str, code: str) -> str:
        """Check and use up a code. Returns 'ok', 'no_code', 'expired' or 'too_many'."""
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM codes WHERE user_id = ? AND purpose = ? ORDER BY id DESC LIMIT 1",
                (user_id, purpose),
            ).fetchone()
            if not row:
                return "no_code"
            if row["attempts"] >= self.max_attempts:
                return "too_many"
            if row["expires_at"] < time.time():
                self._db.execute("DELETE FROM codes WHERE id = ?", (row["id"],))
                self._db.commit()
                return "expired"
            if not security.check_code(code, row["salt"], row["code_hash"]):
                self._db.execute("UPDATE codes SET attempts = attempts + 1 WHERE id = ?", (row["id"],))
                self._db.commit()
                return "wrong"
            self._db.execute("DELETE FROM codes WHERE id = ?", (row["id"],))
            self._db.commit()
            return "ok"

    # ---- tokens -------------------------------------------------------
    def issue_token(self, user_id: str) -> str:
        token = security.new_token()
        now = time.time()
        with self._lock:
            self._db.execute(
                "INSERT INTO tokens (user_id, token_hash, created_at, expires_at, last_seen) VALUES (?,?,?,?,?)",
                (user_id, security.hash_token(token), now, now + self.token_ttl, now),
            )
            self._db.commit()
        return token

    def user_by_token(self, token: str) -> dict[str, Any] | None:
        digest = security.hash_token(token)
        with self._lock:
            row = self._db.execute(
                "SELECT u.*, t.id AS token_id, t.expires_at FROM tokens t JOIN users u ON u.id = t.user_id "
                "WHERE t.token_hash = ?", (digest,),
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] < time.time():
                self._db.execute("DELETE FROM tokens WHERE id = ?", (row["token_id"],))
                self._db.commit()
                return None
            self._db.execute("UPDATE tokens SET last_seen = ? WHERE id = ?", (time.time(), row["token_id"]))
            self._db.commit()
        user = dict(row)
        user.pop("expires_at", None)
        user.pop("token_id", None)
        return user

    def revoke_token(self, token: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM tokens WHERE token_hash = ?", (security.hash_token(token),))
            self._db.commit()

    # ---- rate limit ---------------------------------------------------
    def allow(self, key: str, cost: int = 1) -> bool:
        """A small fixed window counter: at most rate_max actions per window for the key."""
        now = time.time()
        with self._lock:
            row = self._db.execute("SELECT * FROM rate WHERE key = ?", (key,)).fetchone()
            if not row or now - row["window_start"] > self.rate_window:
                self._db.execute("INSERT OR REPLACE INTO rate (key, window_start, count) VALUES (?,?,?)",
                                 (key, now, cost))
                self._db.commit()
                return True
            if row["count"] + cost > self.rate_max:
                return False
            self._db.execute("UPDATE rate SET count = count + ? WHERE key = ?", (cost, key))
            self._db.commit()
            return True

    def reset_rate(self, key: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM rate WHERE key = ?", (key,))
            self._db.commit()
