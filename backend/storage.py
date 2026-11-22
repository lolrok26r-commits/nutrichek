"""SQLite storage: sessions, Q&A history and the library of knowledge documents.

Every session points to one document of the library (sessions.document_id). Databases created by the first
version (a single `document` table) are migrated automatically on start.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
import uuid
from typing import Any

DEFAULT_TITLE = "Новая сессия"

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS documents (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    kind        TEXT NOT NULL,
    chars       INTEGER NOT NULL,
    chunks_json TEXT NOT NULL,
    warnings    TEXT NOT NULL DEFAULT '[]',
    digest      TEXT NOT NULL DEFAULT '',
    loaded_at   REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id          TEXT PRIMARY KEY,
    title       TEXT NOT NULL,
    created_at  REAL NOT NULL,
    updated_at  REAL NOT NULL,
    document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role       TEXT NOT NULL,
    payload    TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
"""

_SESSION_SQL = """SELECT s.*, (SELECT COUNT(*) FROM messages m
                               WHERE m.session_id = s.id AND m.role = 'user') AS cnt
                  FROM sessions s"""


def _digest(chunks: list[dict[str, str]]) -> str:
    h = hashlib.sha256()
    for c in chunks:
        h.update(c["text"].encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


class Storage:
    def __init__(self, path: str):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(SCHEMA)
            self._migrate()
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---- migration from the single-document version --------------------
    def _migrate(self) -> None:
        cols = {r["name"] for r in self._db.execute("PRAGMA table_info(sessions)")}
        if "document_id" not in cols:
            self._db.execute(
                "ALTER TABLE sessions ADD COLUMN document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL"
            )
        old = self._db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='document'").fetchone()
        if not old:
            return
        row = self._db.execute(
            "SELECT name, kind, chars, chunks_json, warnings, loaded_at FROM document WHERE id = 1"
        ).fetchone()
        if row:
            chunks = json.loads(row["chunks_json"])
            cur = self._db.execute(
                "INSERT INTO documents (name, kind, chars, chunks_json, warnings, digest, loaded_at) VALUES (?,?,?,?,?,?,?)",
                (row["name"], row["kind"], row["chars"], row["chunks_json"], row["warnings"], _digest(chunks), row["loaded_at"]),
            )
            self._db.execute("UPDATE sessions SET document_id = ? WHERE document_id IS NULL", (cur.lastrowid,))
        self._db.execute("DROP TABLE document")

    # ---- sessions ----------------------------------------------------
    @staticmethod
    def _session_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "document_id": row["document_id"],
            "count": row["cnt"],
        }

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(_SESSION_SQL + " ORDER BY s.created_at DESC").fetchall()
        return [self._session_row(r) for r in rows]

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute(_SESSION_SQL + " WHERE s.id = ?", (session_id,)).fetchone()
        return self._session_row(row) if row else None

    def create_session(self, title: str = DEFAULT_TITLE, document_id: int | None = None) -> dict[str, Any]:
        sid, now = uuid.uuid4().hex, time.time()
        with self._lock:
            self._db.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at, document_id) VALUES (?,?,?,?,?)",
                (sid, title, now, now, document_id),
            )
            self._db.commit()
        return self.get_session(sid)  # type: ignore[return-value]

    def rename_session(self, session_id: str, title: str) -> dict[str, Any] | None:
        title = " ".join(title.split())[:80] or DEFAULT_TITLE
        with self._lock:
            self._db.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?", (title, time.time(), session_id)
            )
            self._db.commit()
        return self.get_session(session_id)

    def delete_session(self, session_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self._db.commit()

    def set_session_document(self, session_id: str, document_id: int | None) -> dict[str, Any] | None:
        with self._lock:
            self._db.execute("UPDATE sessions SET document_id = ? WHERE id = ?", (document_id, session_id))
            self._db.commit()
        return self.get_session(session_id)

    # ---- messages ----------------------------------------------------
    def add_exchange(self, session_id: str, question: dict[str, Any], answer: dict[str, Any]) -> None:
        """Store question and answer together, so history never holds a dangling question."""
        now = time.time()
        with self._lock:
            if not self._db.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone():
                raise KeyError("session was deleted")
            self._db.execute(
                "INSERT INTO messages (session_id, role, payload, created_at) VALUES (?,?,?,?)",
                (session_id, "user", json.dumps(question, ensure_ascii=False), now),
            )
            self._db.execute(
                "INSERT INTO messages (session_id, role, payload, created_at) VALUES (?,?,?,?)",
                (session_id, "assistant", json.dumps(answer, ensure_ascii=False), now + 0.001),
            )
            self._db.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
            self._db.commit()

    def get_messages(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, role, payload, created_at FROM messages WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        out = []
        for r in rows:
            try:
                payload = json.loads(r["payload"])
            except ValueError:
                payload = {}
            out.append({"id": r["id"], "role": r["role"], "created_at": r["created_at"], **payload})
        return out

    # ---- documents (library) -----------------------------------------
    def save_document(self, name: str, kind: str, chunks: list[dict[str, str]], warnings: list[str]) -> int:
        """Add a document to the library. The same content is stored once (the name is refreshed)."""
        digest = _digest(chunks)
        chars = sum(len(c["text"]) for c in chunks)
        with self._lock:
            row = self._db.execute("SELECT id FROM documents WHERE digest = ?", (digest,)).fetchone()
            if row:
                self._db.execute(
                    "UPDATE documents SET name = ?, loaded_at = ?, warnings = ? WHERE id = ?",
                    (name, time.time(), json.dumps(warnings, ensure_ascii=False), row["id"]),
                )
                self._db.commit()
                return row["id"]
            cur = self._db.execute(
                """INSERT INTO documents (name, kind, chars, chunks_json, warnings, digest, loaded_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (name, kind, chars, json.dumps(chunks, ensure_ascii=False),
                 json.dumps(warnings, ensure_ascii=False), digest, time.time()),
            )
            self._db.commit()
            return int(cur.lastrowid)

    @staticmethod
    def _doc_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "kind": row["kind"],
            "chars": row["chars"],
            "chunks": row["chunks"],
            "warnings": json.loads(row["warnings"] or "[]"),
            "loaded_at": row["loaded_at"],
        }

    _DOC_SQL = ("SELECT id, name, kind, chars, warnings, loaded_at, "
                "json_array_length(chunks_json) AS chunks FROM documents")

    def list_documents(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(self._DOC_SQL + " ORDER BY loaded_at DESC").fetchall()
        return [self._doc_row(r) for r in rows]

    def document_info(self, document_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute(self._DOC_SQL + " WHERE id = ?", (document_id,)).fetchone()
        return self._doc_row(row) if row else None

    def load_chunks(self, document_id: int) -> tuple[list[dict[str, str]], float] | None:
        with self._lock:
            row = self._db.execute(
                "SELECT chunks_json, loaded_at FROM documents WHERE id = ?", (document_id,)
            ).fetchone()
        if not row:
            return None
        return json.loads(row["chunks_json"]), row["loaded_at"]

    def delete_document(self, document_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM documents WHERE id = ?", (document_id,))
            self._db.commit()
