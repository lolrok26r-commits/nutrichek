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
CREATE TABLE IF NOT EXISTS folders (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS session_closed (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    folder_id  INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
    PRIMARY KEY (session_id, folder_id)
);
CREATE TABLE IF NOT EXISTS marks (
    message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    bookmarked INTEGER NOT NULL DEFAULT 0,
    note       TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tags (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    key  TEXT NOT NULL UNIQUE          /* casefold(name): SQLite NOCASE folds ASCII only, Russian needs this */
);
CREATE TABLE IF NOT EXISTS session_tags (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tag_id     INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (session_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_session_tags_tag ON session_tags(tag_id);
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


from .richtext import strip_markup  # noqa: E402
from .textutil import shorten  # noqa: E402


def _load(payload: str) -> dict[str, Any]:
    try:
        value = json.loads(payload)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _load_list(raw: Any) -> list[Any]:
    """A stored JSON list. A corrupt or truncated value must never break the app: it becomes empty."""
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


def _flatten(payload: dict[str, Any], note: str = "") -> str:
    """All human-readable text of a stored message, for search."""
    parts: list[Any] = [strip_markup(payload.get("text") or ""), payload.get("quote"), strip_markup(payload.get("explanation") or ""),
                        payload.get("source_location"), payload.get("clarified_as"), note]
    parts += payload.get("claims") or []
    for c in payload.get("citations") or []:
        if isinstance(c, dict):
            parts += [c.get("quote"), c.get("source_location")]
    for it in payload.get("items") or []:
        if isinstance(it, dict):
            parts += [it.get("claim"), it.get("quote"), it.get("explanation")]
    return " ".join(str(p) for p in parts if p)


class Storage:
    def __init__(self, path: str):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._trash: dict[str, dict[str, Any]] = {}   # deleted sessions, restorable until the app closes
        with self._lock:
            self._db.executescript(SCHEMA)
            self._migrate()
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def __del__(self) -> None:
        """A safety net for callers that forget close() (tests, error paths): no «unclosed database» warning."""
        try:
            self._db.close()
        except Exception:
            pass

    # ---- migration from the single-document version --------------------
    def _migrate(self) -> None:
        cols = {r["name"] for r in self._db.execute("PRAGMA table_info(sessions)")}
        if "document_id" not in cols:
            self._db.execute(
                "ALTER TABLE sessions ADD COLUMN document_id INTEGER REFERENCES documents(id) ON DELETE SET NULL"
            )
        if "pinned" not in cols:
            self._db.execute("ALTER TABLE sessions ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
        dcols = {r["name"] for r in self._db.execute("PRAGMA table_info(documents)").fetchall()}
        if "folder_id" not in dcols:
            self._db.execute("ALTER TABLE documents ADD COLUMN folder_id INTEGER REFERENCES folders(id) ON DELETE CASCADE")
        for col, ddl in (("lead", "TEXT NOT NULL DEFAULT ''"), ("description", "TEXT NOT NULL DEFAULT ''"),
                         ("keywords", "TEXT NOT NULL DEFAULT ''"), ("described", "INTEGER NOT NULL DEFAULT 0"),
                         ("display_name", "TEXT NOT NULL DEFAULT ''"), ("ai_name", "TEXT NOT NULL DEFAULT ''"),
                         ("names_src", "INTEGER NOT NULL DEFAULT 0")):
            if col not in dcols:
                self._db.execute(f"ALTER TABLE documents ADD COLUMN {col} {ddl}")
        old = self._db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='document'").fetchone()
        if not old:
            self._adopt_orphans()
            self._backfill_leads()
            return
        row = self._db.execute(
            "SELECT name, kind, chars, chunks_json, warnings, loaded_at FROM document WHERE id = 1"
        ).fetchone()
        if row:
            chunks = _load_list(row["chunks_json"])
            cur = self._db.execute(
                "INSERT INTO documents (name, kind, chars, chunks_json, warnings, digest, loaded_at) VALUES (?,?,?,?,?,?,?)",
                (row["name"], row["kind"], row["chars"], row["chunks_json"], row["warnings"], _digest(chunks), row["loaded_at"]),
            )
            self._db.execute("UPDATE sessions SET document_id = ? WHERE document_id IS NULL", (cur.lastrowid,))
        self._db.execute("DROP TABLE document")
        self._adopt_orphans()
        self._backfill_leads()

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
            "pinned": bool(row["pinned"]),
        }

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(_SESSION_SQL + " ORDER BY s.pinned DESC, s.created_at DESC").fetchall()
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
        title = shorten(title, 80) or DEFAULT_TITLE
        with self._lock:
            self._db.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?", (title, time.time(), session_id)
            )
            self._db.commit()
        return self.get_session(session_id)

    def set_pinned(self, session_id: str, pinned: bool) -> dict[str, Any] | None:
        with self._lock:
            self._db.execute("UPDATE sessions SET pinned = ? WHERE id = ?", (1 if pinned else 0, session_id))
            self._db.commit()
        return self.get_session(session_id)

    def delete_session(self, session_id: str) -> None:
        """Move the session to the in-memory trash (restorable until the app closes)."""
        with self._lock:
            row = self._db.execute(_SESSION_SQL + " WHERE s.id = ?", (session_id,)).fetchone()
            if row:
                messages = [dict(m) for m in self._db.execute(
                    "SELECT id, role, payload, created_at FROM messages WHERE session_id = ? ORDER BY id",
                    (session_id,)).fetchall()]
                marks = {m["message_id"]: dict(m) for m in self._db.execute(
                    "SELECT mk.* FROM marks mk JOIN messages msg ON msg.id = mk.message_id WHERE msg.session_id = ?",
                    (session_id,)).fetchall()}
                closed = [r["folder_id"] for r in self._db.execute(
                    "SELECT folder_id FROM session_closed WHERE session_id = ?", (session_id,)).fetchall()]
                tags = [r["name"] for r in self._db.execute(
                    "SELECT t.name FROM tags t JOIN session_tags st ON st.tag_id = t.id WHERE st.session_id = ?",
                    (session_id,)).fetchall()]
                self._trash[session_id] = {"session": self._session_row(row), "messages": messages,
                                           "marks": marks, "closed": closed, "tags": tags}
            self._db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self._prune_tags()                 # a collection that just lost its last chat must not linger
            self._db.commit()

    def list_trash(self) -> list[dict[str, Any]]:
        return [{"id": s["session"]["id"], "title": s["session"]["title"], "count": s["session"]["count"]}
                for s in reversed(list(self._trash.values()))]

    def restore_session(self, session_id: str) -> dict[str, Any] | None:
        snap = self._trash.pop(session_id, None)
        if not snap:
            return None
        s = snap["session"]
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO sessions (id, title, created_at, updated_at, document_id, pinned) VALUES (?,?,?,?,?,?)",
                (s["id"], s["title"], s["created_at"], s["updated_at"], s["document_id"], 1 if s["pinned"] else 0),
            )
            idmap: dict[int, int] = {}
            for m in snap["messages"]:
                cur = self._db.execute(
                    "INSERT INTO messages (session_id, role, payload, created_at) VALUES (?,?,?,?)",
                    (s["id"], m["role"], m["payload"], m["created_at"]),
                )
                idmap[m["id"]] = cur.lastrowid
            for old_id, mark in snap["marks"].items():
                new_id = idmap.get(old_id)
                if new_id:
                    self._db.execute(
                        "INSERT OR REPLACE INTO marks (message_id, bookmarked, note, updated_at) VALUES (?,?,?,?)",
                        (new_id, mark["bookmarked"], mark["note"], mark["updated_at"]),
                    )
            for fid in snap["closed"]:
                self._db.execute("INSERT OR IGNORE INTO session_closed (session_id, folder_id) VALUES (?,?)",
                                 (s["id"], fid))
            self._db.commit()
        if snap.get("tags"):
            self.set_session_tags(s["id"], snap["tags"])     # the chat comes back with its collections
        return self.get_session(s["id"])

    def set_session_document(self, session_id: str, document_id: int | None) -> dict[str, Any] | None:
        with self._lock:
            self._db.execute("UPDATE sessions SET document_id = ? WHERE id = ?", (document_id, session_id))
            self._db.commit()
        return self.get_session(session_id)

    # ---- messages ----------------------------------------------------
    def add_exchange(self, session_id: str, question: dict[str, Any], answer: dict[str, Any]) -> int:
        """Store question and answer together, so history never holds a dangling question.
        Returns the id of the stored answer (used for bookmarks and notes)."""
        now = time.time()
        with self._lock:
            if not self._db.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone():
                raise KeyError("session was deleted")
            self._db.execute(
                "INSERT INTO messages (session_id, role, payload, created_at) VALUES (?,?,?,?)",
                (session_id, "user", json.dumps(question, ensure_ascii=False), now),
            )
            cur = self._db.execute(
                "INSERT INTO messages (session_id, role, payload, created_at) VALUES (?,?,?,?)",
                (session_id, "assistant", json.dumps(answer, ensure_ascii=False), now + 0.001),
            )
            self._db.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
            self._db.commit()
            return int(cur.lastrowid)

    def get_messages(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                """SELECT m.id, m.role, m.payload, m.created_at, k.bookmarked AS bm, k.note AS note
                   FROM messages m LEFT JOIN marks k ON k.message_id = m.id
                   WHERE m.session_id = ? ORDER BY m.id""",
                (session_id,),
            ).fetchall()
        out = []
        for r in rows:
            try:
                payload = json.loads(r["payload"])
            except ValueError:
                payload = {}
            item = {"id": r["id"], "role": r["role"], "created_at": r["created_at"], **payload}
            if r["role"] == "assistant":
                item["bookmarked"] = bool(r["bm"])
                item["note"] = r["note"] or ""
            out.append(item)
        return out

    # ---- bookmarks and notes --------------------------------------------
    def set_mark(self, message_id: int, bookmarked: bool | None = None, note: str | None = None) -> dict[str, Any]:
        """Bookmark and/or note on an answer. A row with neither is removed."""
        with self._lock:
            row = self._db.execute("SELECT role FROM messages WHERE id = ?", (message_id,)).fetchone()
            if not row or row["role"] != "assistant":
                raise KeyError("no such answer")
            cur = self._db.execute("SELECT bookmarked, note FROM marks WHERE message_id = ?", (message_id,)).fetchone()
            bm = bool(cur["bookmarked"]) if cur else False
            text = cur["note"] if cur else ""
            if bookmarked is not None:
                bm = bool(bookmarked)
            if note is not None:
                text = note.strip()[:2000]
            if not bm and not text:
                self._db.execute("DELETE FROM marks WHERE message_id = ?", (message_id,))
            else:
                self._db.execute(
                    """INSERT INTO marks (message_id, bookmarked, note, updated_at) VALUES (?,?,?,?)
                       ON CONFLICT(message_id) DO UPDATE SET bookmarked = excluded.bookmarked,
                       note = excluded.note, updated_at = excluded.updated_at""",
                    (message_id, 1 if bm else 0, text, time.time()),
                )
            self._db.commit()
        return {"message_id": message_id, "bookmarked": bm, "note": text}

    def list_bookmarks(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                """SELECT k.message_id, k.note, k.updated_at, m.session_id, m.payload, s.title
                   FROM marks k JOIN messages m ON m.id = k.message_id JOIN sessions s ON s.id = m.session_id
                   WHERE k.bookmarked = 1 ORDER BY k.updated_at DESC"""
            ).fetchall()
            out = []
            for r in rows:
                q = self._db.execute(
                    "SELECT payload FROM messages WHERE session_id = ? AND role = 'user' AND id < ? ORDER BY id DESC LIMIT 1",
                    (r["session_id"], r["message_id"]),
                ).fetchone()
                out.append({"message_id": r["message_id"], "session_id": r["session_id"],
                            "session_title": r["title"], "note": r["note"],
                            "question": _load(q["payload"]).get("text", "") if q else "",
                            "answer": _load(r["payload"]), "updated_at": r["updated_at"]})
        return out

    # ---- search ---------------------------------------------------------
    def search(self, query: str, limit: int = 50) -> list[dict[str, Any]]:
        """Find questions, answers, quotes and notes. Every word of the query must be present."""
        words = [w for w in (query or "").casefold().split() if w]
        if not words:
            return []
        with self._lock:
            rows = self._db.execute(
                """SELECT m.id, m.role, m.payload, m.created_at, m.session_id, s.title, k.note AS note
                   FROM messages m JOIN sessions s ON s.id = m.session_id LEFT JOIN marks k ON k.message_id = m.id
                   ORDER BY m.id DESC"""
            ).fetchall()
        hits: list[dict[str, Any]] = []
        for r in rows:
            text = _flatten(_load(r["payload"]), r["note"] or "")
            low = text.casefold()
            if all(w in low for w in words):
                pos = low.find(words[0])
                start = max(0, pos - 50)
                snippet = text[start:start + 160].strip()
                hits.append({"message_id": r["id"], "session_id": r["session_id"], "session_title": r["title"],
                             "role": r["role"], "snippet": ("…" if start else "") + snippet,
                             "created_at": r["created_at"]})
                if len(hits) >= limit:
                    break
        return hits

    # ---- statistics -----------------------------------------------------
    def stats(self, days: int = 14) -> dict[str, Any]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, session_id, role, payload, created_at FROM messages ORDER BY id"
            ).fetchall()
            sessions = self._db.execute("SELECT COUNT(*) AS n FROM sessions").fetchone()["n"]
            documents = self._db.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"]
        counts = {"yes": 0, "no": 0, "unclear": 0}
        excluded = {"error": 0, "skipped": 0}
        explain = 0
        per_day: dict[str, int] = {}
        places: dict[str, int] = {}
        review: dict[str, dict[str, Any]] = {}     # normalized claim -> info (cleared when it later gets a "yes")
        last_q: dict[str, str] = {}

        def day_of(ts: float) -> str:
            return time.strftime("%Y-%m-%d", time.localtime(ts))

        def record(claim: str, verdict: str, ts: float, doc: str | None, place: str | None) -> None:
            if verdict in excluded:
                excluded[verdict] += 1
                return
            if verdict in counts:
                counts[verdict] += 1
                d = day_of(ts)
                per_day[d] = per_day.get(d, 0) + 1
            if verdict == "yes" and place:
                places[place] = places.get(place, 0) + 1
            key = " ".join(claim.split()).casefold()
            if not key:
                return
            if verdict == "yes":
                review.pop(key, None)
            elif verdict in ("no", "unclear"):
                info = review.setdefault(key, {"text": claim, "times": 0, "document": doc, "last": ts})
                info["times"] += 1
                info["last"] = ts
                info["document"] = doc

        for r in rows:
            payload = _load(r["payload"])
            if r["role"] == "user":
                last_q[r["session_id"]] = payload.get("text", "")
                continue
            kind = payload.get("kind")
            if kind == "explain":
                explain += 1
            elif kind == "batch":
                for it in payload.get("items") or []:
                    record(str(it.get("claim") or ""), str(it.get("verdict") or ""), r["created_at"],
                           payload.get("document"), it.get("source_location"))
            else:
                record(last_q.get(r["session_id"], ""), str(payload.get("verdict") or ""), r["created_at"],
                       payload.get("document"), payload.get("source_location"))

        decided = counts["yes"] + counts["no"]
        today = time.time()
        timeline = []
        for back in range(days - 1, -1, -1):
            d = day_of(today - back * 86400)
            timeline.append({"date": d, "count": per_day.get(d, 0)})
        top_places = sorted(places.items(), key=lambda kv: -kv[1])[:8]
        weak = sorted(review.values(), key=lambda i: (-i["times"], -i["last"]))[:20]
        return {
            "checks": counts["yes"] + counts["no"] + counts["unclear"],
            "yes": counts["yes"], "no": counts["no"], "unclear": counts["unclear"],
            "errors": excluded["error"], "skipped": excluded["skipped"],
            "yes_share": round(100 * counts["yes"] / decided) if decided else None,
            "explain": explain, "sessions": sessions, "documents": documents,
            "timeline": timeline,
            "places": [{"place": k, "count": v} for k, v in top_places],
            "review": [{"text": i["text"], "times": i["times"], "document": i["document"]} for i in weak],
        }

    # ---- documents (library) -----------------------------------------
    DEFAULT_FOLDER = "Без папки"

    def _adopt_orphans(self) -> None:
        """Documents that sit outside any folder (older versions) go into a folder called «Без папки»."""
        orphans = self._db.execute("SELECT COUNT(*) AS n FROM documents WHERE folder_id IS NULL").fetchone()["n"]
        if orphans:
            fid = self._default_folder_id()
            self._db.execute("UPDATE documents SET folder_id = ? WHERE folder_id IS NULL", (fid,))

    def _backfill_leads(self) -> None:
        """Files stored before 1.2 have no short opening yet: take it from their text."""
        rows = self._db.execute("SELECT id, name, chunks_json FROM documents WHERE lead = ''").fetchall()
        for r in rows:
            try:
                lead = self._lead(r["name"], json.loads(r["chunks_json"]))
            except ValueError:
                continue
            self._db.execute("UPDATE documents SET lead = ? WHERE id = ?", (lead, r["id"]))

    def _default_folder_id(self) -> int:
        row = self._db.execute("SELECT id FROM folders WHERE name = ? ORDER BY id LIMIT 1", (self.DEFAULT_FOLDER,)).fetchone()
        if row:
            return int(row["id"])
        cur = self._db.execute("INSERT INTO folders (name, created_at) VALUES (?, ?)", (self.DEFAULT_FOLDER, time.time()))
        return int(cur.lastrowid)

    @staticmethod
    def _lead(name: str, chunks: list[dict[str, str]]) -> str:
        """A short opening of the file (its first heading and first words) shown under the name."""
        for c in chunks:
            text = " ".join(str(c.get("text") or "").split())
            if len(text) >= 20:
                return text[:180]
        return " ".join(str(chunks[0].get("label") or name).split())[:180] if chunks else ""

    def save_document(self, name: str, kind: str, chunks: list[dict[str, str]], warnings: list[str],
                      folder_id: int | None = None) -> int:
        """Add a document to a folder. The same content is stored once per folder (the name is refreshed)."""
        return self.save_document_status(name, kind, chunks, warnings, folder_id)[0]

    def save_document_status(self, name: str, kind: str, chunks: list[dict[str, str]], warnings: list[str],
                             folder_id: int | None = None) -> tuple[int, bool]:
        """Return (id, duplicate) in the same critical section as the content check."""
        digest = _digest(chunks)
        chars = sum(len(c["text"]) for c in chunks)
        with self._lock:
            if folder_id is None:
                folder_id = self._default_folder_id()
            elif not self._db.execute("SELECT 1 FROM folders WHERE id = ?", (folder_id,)).fetchone():
                raise KeyError("no such folder")
            row = self._db.execute(
                "SELECT id FROM documents WHERE digest = ? AND folder_id = ?", (digest, folder_id)
            ).fetchone()
            if row:
                self._db.execute(
                    "UPDATE documents SET name = ?, loaded_at = ?, warnings = ? WHERE id = ?",
                    (name, time.time(), json.dumps(warnings, ensure_ascii=False), row["id"]),
                )
                self._db.commit()
                return row["id"], True
            cur = self._db.execute(
                """INSERT INTO documents (name, kind, chars, chunks_json, warnings, digest, loaded_at, folder_id, lead)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (name, kind, chars, json.dumps(chunks, ensure_ascii=False),
                 json.dumps(warnings, ensure_ascii=False), digest, time.time(), folder_id, self._lead(name, chunks)),
            )
            self._db.commit()
            return int(cur.lastrowid), False

    @staticmethod
    def _doc_row(row: sqlite3.Row) -> dict[str, Any]:
        shown = str(row["display_name"] or "").strip()
        return {
            "id": row["id"],
            "name": shown or row["name"],          # what the person sees: the Russian name when the file has one
            "orig_name": row["name"],               # the file name as it was loaded
            "display_name": shown,
            "ai_name": str(row["ai_name"] or "").strip(),   # the English name the model sees in the labels
            "names_src": int(row["names_src"] or 0),        # 0 none, 1 given by the model, 2 set by hand
            "kind": row["kind"],
            "chars": row["chars"],
            "chunks": row["chunks"],
            "warnings": _load_list(row["warnings"]),
            "loaded_at": row["loaded_at"],
            "folder_id": row["folder_id"],
            "lead": row["lead"],
            "description": row["description"],
            "keywords": row["keywords"],
            "described": int(row["described"]),
        }

    _DOC_SQL = ("SELECT id, name, kind, chars, warnings, loaded_at, folder_id, lead, description, keywords, described, "
                "display_name, ai_name, names_src, json_array_length(chunks_json) AS chunks FROM documents")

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
        return _load_list(row["chunks_json"]), row["loaded_at"]

    def delete_document(self, document_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM documents WHERE id = ?", (document_id,))
            self._db.commit()

    # ---- folders ---------------------------------------------------------
    @staticmethod
    def _clean_folder_name(name: str) -> str:
        name = " ".join((name or "").split())[:60]
        if not name:
            raise ValueError("empty folder name")
        return name

    def create_folder(self, name: str) -> dict[str, Any]:
        name = self._clean_folder_name(name)
        with self._lock:
            cur = self._db.execute("INSERT INTO folders (name, created_at) VALUES (?, ?)", (name, time.time()))
            self._db.commit()
            return {"id": int(cur.lastrowid), "name": name}

    def rename_folder(self, folder_id: int, name: str) -> bool:
        name = self._clean_folder_name(name)
        with self._lock:
            cur = self._db.execute("UPDATE folders SET name = ? WHERE id = ?", (name, folder_id))
            self._db.commit()
            return cur.rowcount > 0

    def delete_folder(self, folder_id: int) -> None:
        """Deletes the folder together with the files inside it."""
        with self._lock:
            self._db.execute("DELETE FROM documents WHERE folder_id = ?", (folder_id,))
            self._db.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
            self._db.commit()

    def folder_exists(self, folder_id: int) -> bool:
        with self._lock:
            return bool(self._db.execute("SELECT 1 FROM folders WHERE id = ?", (folder_id,)).fetchone())

    def set_folder_visible(self, session_id: str, folder_id: int, visible: bool) -> None:
        """The «eye»: a closed folder is invisible to the model in this session. New folders are open."""
        with self._lock:
            if visible:
                self._db.execute("DELETE FROM session_closed WHERE session_id = ? AND folder_id = ?", (session_id, folder_id))
            else:
                self._db.execute("INSERT OR IGNORE INTO session_closed (session_id, folder_id) VALUES (?, ?)", (session_id, folder_id))
            self._db.commit()

    def closed_folders(self, session_id: str) -> set[int]:
        with self._lock:
            rows = self._db.execute("SELECT folder_id FROM session_closed WHERE session_id = ?", (session_id,)).fetchall()
        return {int(r["folder_id"]) for r in rows}

    def copy_closed_folders(self, from_session: str, to_session: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR IGNORE INTO session_closed (session_id, folder_id) SELECT ?, folder_id FROM session_closed WHERE session_id = ?",
                (to_session, from_session),
            )
            self._db.commit()

    def visible_documents(self, session_id: str) -> list[dict[str, Any]]:
        """Documents in the folders the model may see in this session, oldest folder first."""
        with self._lock:
            rows = self._db.execute(
                self._DOC_SQL + """ WHERE folder_id IS NOT NULL AND folder_id NOT IN
                   (SELECT folder_id FROM session_closed WHERE session_id = ?) ORDER BY folder_id, id""",
                (session_id,),
            ).fetchall()
        return [self._doc_row(r) for r in rows]

    def list_library(self, session_id: str | None = None) -> list[dict[str, Any]]:
        """Folders with their files and, for the given session, whether each folder is open."""
        closed = self.closed_folders(session_id) if session_id else set()
        with self._lock:
            folders = self._db.execute("SELECT id, name, created_at FROM folders ORDER BY id").fetchall()
            docs = self._db.execute(self._DOC_SQL + " WHERE folder_id IS NOT NULL ORDER BY id").fetchall()
        by_folder: dict[int, list[dict[str, Any]]] = {}
        for r in docs:
            by_folder.setdefault(int(r["folder_id"]), []).append(self._doc_row(r))
        return [{"id": f["id"], "name": f["name"], "visible": f["id"] not in closed,
                 "documents": by_folder.get(f["id"], [])} for f in folders]

    def set_document_meta(self, document_id: int, description: str, keywords: str, source: int) -> None:
        """source: 1 = written by the model, 2 = edited by hand (never overwritten by the model)."""
        with self._lock:
            self._db.execute(
                "UPDATE documents SET description = ?, keywords = ?, described = ? WHERE id = ?",
                (description.strip()[:400], keywords.strip()[:300], source, document_id),
            )
            self._db.commit()

    def set_document_names(self, document_id: int, display_name: str, ai_name: str, source: int) -> None:
        """display_name: the name for the person (Russian), ai_name: the name the model sees (English).
        source: 1 = given by the model, 2 = set by hand (never overwritten by the model)."""
        with self._lock:
            self._db.execute(
                "UPDATE documents SET display_name = ?, ai_name = ?, names_src = ? WHERE id = ?",
                (display_name.strip()[:120], ai_name.strip()[:120], source, document_id),
            )
            self._db.commit()

    # ---- tags (collections of chats) ---------------------------------
    @staticmethod
    def _clean_tags(tags: Any) -> list[str]:
        """Normalized tag names: no duplicates by case, short, at most eight per chat."""
        out: list[str] = []
        seen: set[str] = set()
        for raw in tags if isinstance(tags, list) else []:
            name = " ".join(str(raw or "").split())[:24]
            if not name:
                continue
            key = name.casefold()
            if key in seen:
                continue
            seen.add(key)
            out.append(name)
            if len(out) >= 8:
                break
        return out

    @staticmethod
    def _tag_key(name: str) -> str:
        return " ".join(str(name or "").split()).casefold()[:64]

    def _prune_tags(self) -> None:
        """Collections that no chat uses are removed (the language model of trash keeps names, not ids)."""
        self._db.execute("DELETE FROM tags WHERE id NOT IN (SELECT tag_id FROM session_tags)")

    def session_tags(self, session_id: str) -> list[str]:
        with self._lock:
            rows = self._db.execute(
                "SELECT t.name FROM tags t JOIN session_tags st ON st.tag_id = t.id "
                "WHERE st.session_id = ? ORDER BY t.name COLLATE NOCASE", (session_id,)).fetchall()
        return [r["name"] for r in rows]

    def all_session_tags(self) -> dict[str, list[str]]:
        """Every chat with tags, as one map: {session_id: [tag, ...]}."""
        with self._lock:
            rows = self._db.execute(
                "SELECT st.session_id, t.name FROM session_tags st "
                "JOIN tags t ON t.id = st.tag_id JOIN sessions s ON s.id = st.session_id "
                "ORDER BY t.name COLLATE NOCASE").fetchall()
        out: dict[str, list[str]] = {}
        for r in rows:
            out.setdefault(r["session_id"], []).append(r["name"])
        return out

    def list_tags(self) -> list[dict[str, Any]]:
        """Tags of the visible chats with how many chats use each one (collections in the sidebar)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT t.name AS name, COUNT(st.session_id) AS cnt FROM tags t "
                "JOIN session_tags st ON st.tag_id = t.id "
                "JOIN sessions s ON s.id = st.session_id "
                "GROUP BY t.id HAVING cnt > 0 ORDER BY t.name COLLATE NOCASE").fetchall()
        return [{"name": r["name"], "count": r["cnt"]} for r in rows]

    def set_session_tags(self, session_id: str, tags: Any) -> list[str]:
        """Replace the tags of one chat. Empty tags are removed, so the sidebar lists only real ones."""
        names = self._clean_tags(tags)
        with self._lock:
            if not self._db.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone():
                return []
            self._db.execute("DELETE FROM session_tags WHERE session_id = ?", (session_id,))
            for name in names:
                key = self._tag_key(name)
                row = self._db.execute("SELECT id FROM tags WHERE key = ?", (key,)).fetchone()
                if not row:                       # a new collection: insert once, case-insensitively unique
                    self._db.execute("INSERT INTO tags (name, key) VALUES (?,?)", (name, key))
                    row = self._db.execute("SELECT id FROM tags WHERE key = ?", (key,)).fetchone()
                self._db.execute("INSERT OR IGNORE INTO session_tags (session_id, tag_id) VALUES (?,?)",
                                 (session_id, row["id"]))
            self._prune_tags()
            self._db.commit()
        return self.session_tags(session_id)

    def rename_tag(self, old: str, new: str) -> None:
        """Rename a collection everywhere; if the new name exists, both become one."""
        target = self._clean_tags([new])
        if not target or self._tag_key(new) == self._tag_key(old):
            return
        name = target[0]
        with self._lock:
            src = self._db.execute("SELECT id FROM tags WHERE key = ?", (self._tag_key(old),)).fetchone()
            if not src:
                return
            dst = self._db.execute("SELECT id FROM tags WHERE key = ?", (self._tag_key(name),)).fetchone()
            if dst and dst["id"] == src["id"]:
                return
            if dst:
                self._db.execute(
                    "INSERT OR IGNORE INTO session_tags (session_id, tag_id) "
                    "SELECT session_id, ? FROM session_tags WHERE tag_id = ?", (dst["id"], src["id"]))
                self._db.execute("DELETE FROM tags WHERE id = ?", (src["id"],))
            else:
                self._db.execute("UPDATE tags SET name = ?, key = ? WHERE id = ?",
                                 (name, self._tag_key(name), src["id"]))
            self._db.commit()

    def delete_tag(self, name: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM tags WHERE key = ?", (self._tag_key(name),))
            self._db.commit()
