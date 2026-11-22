"""Python API exposed to JavaScript through pywebview (window.pywebview.api.*).

Every public method returns {"ok": True, "data": ...} or {"ok": False, "code": ..., "error": "<Russian text>"}.
Names starting with an underscore are not exposed to JS.
"""
from __future__ import annotations

import base64
import functools
import json
import os
import threading
import uuid
from typing import Any, Callable

from . import __version__
from .ai_client import AiClient, Usage
from .batch import MAX_CLAIMS, answer_many, items_to_csv, items_to_docx, parse_claims, summarize
from .documents import DocumentIndex, build_chunks, parse_document
from .engine import answer_open, answer_question
from .errors import AppError, err
from .log import setup_logging
from .paths import app_data_dir
from .settings import Settings
from .storage import DEFAULT_TITLE, Storage

MAX_QUESTION = 2000
MAX_PARALLEL_CALLS = 3     # simultaneous model calls across all sessions
INDEX_CACHE = 3            # documents kept ready for search


def _safe(fn: Callable) -> Callable:
    @functools.wraps(fn)
    def wrapper(self: "Api", *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return {"ok": True, "data": fn(self, *args, **kwargs)}
        except AppError as exc:
            return {"ok": False, "code": exc.code, "error": exc.message}
        except Exception:
            self._log.exception("Unhandled error in %s", fn.__name__)
            err_ = err("internal")
            return {"ok": False, "code": err_.code, "error": err_.message}

    return wrapper


class _Job:
    """A running or finished batch check (kept in memory; the result is saved to history when it ends)."""

    def __init__(self, session_id: str, claims: list[str], document: str, reasoning: bool):
        self.id = uuid.uuid4().hex
        self.session_id = session_id
        self.claims = claims
        self.document = document
        self.reasoning = reasoning
        self.usage = Usage()
        self.items: list[dict[str, Any]] = [{"n": i + 1, "claim": c, "verdict": "pending"} for i, c in enumerate(claims)]
        self.state = "running"          # running | done | cancelled | failed
        self.error: str | None = None
        self.cancel = threading.Event()
        self.session: dict[str, Any] | None = None
        self.summary: dict[str, int] | None = None


class Api:
    def __init__(self, data_dir: str | None = None):
        base = data_dir or str(app_data_dir())
        self._settings = Settings(os.path.join(base, "config.json"))
        self._log = setup_logging(lambda: self._settings.api_key)
        self._storage = Storage(os.path.join(base, "nutrichek.db"))
        self._ai = AiClient(self._settings)
        self._window: Any = None
        self._gate = threading.BoundedSemaphore(MAX_PARALLEL_CALLS)
        self._indexes: dict[int, tuple[float, DocumentIndex]] = {}
        self._index_lock = threading.Lock()
        self._jobs: dict[str, _Job] = {}
        self._jobs_lock = threading.Lock()

    # ------------------------------------------------------------ plumbing
    def attach_window(self, window: Any) -> None:
        self._window = window

    def _emit(self, event: str, **payload: Any) -> None:
        """Push a progress event to the page (best effort)."""
        if self._window is None:
            return
        try:
            body = json.dumps({"event": event, **payload}, ensure_ascii=False)
            self._window.evaluate_js(f"window.NutriChek && window.NutriChek.onEvent({body})")
        except Exception:
            pass

    def _index_for(self, document_id: int | None) -> DocumentIndex:
        if not document_id:
            raise err("no_document")
        with self._index_lock:
            loaded = self._storage.load_chunks(document_id)
            if not loaded:
                raise err("no_document")
            chunks, stamp = loaded
            cached = self._indexes.get(document_id)
            if cached and cached[0] == stamp:
                return cached[1]
            index = DocumentIndex(chunks)
            self._indexes.pop(document_id, None)
            self._indexes[document_id] = (stamp, index)
            while len(self._indexes) > INDEX_CACHE:
                self._indexes.pop(next(iter(self._indexes)))
            return index

    def _chat(self, options: dict[str, Any] | None, usage: Usage) -> Callable[..., str]:
        reasoning = bool((options or {}).get("reasoning"))
        return self._ai.bound(reasoning=reasoning, usage=usage, gate=self._gate)

    def _latest_document_id(self) -> int | None:
        docs = self._storage.list_documents()
        return docs[0]["id"] if docs else None

    def _new_session(self, inherit_from: str | None = None) -> dict[str, Any]:
        doc_id = None
        if inherit_from:
            src = self._storage.get_session(inherit_from)
            doc_id = src["document_id"] if src else None
        if doc_id is None:
            doc_id = self._latest_document_id()
        return self._storage.create_session(document_id=doc_id)

    # ------------------------------------------------------------- startup
    @_safe
    def bootstrap(self) -> dict[str, Any]:
        sessions = self._storage.list_sessions()
        if not sessions:
            sessions = [self._new_session()]
        return {
            "version": __version__,
            "settings": self._settings.public(),
            "sessions": sessions,
            "documents": self._storage.list_documents(),
        }

    # ------------------------------------------------------------ settings
    @_safe
    def get_settings(self) -> dict[str, Any]:
        return self._settings.public()

    @_safe
    def save_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        self._settings.update(values or {})
        return self._settings.public()

    @_safe
    def set_theme(self, theme: str) -> bool:
        self._settings.update({"theme": theme})
        return True

    @_safe
    def test_connection(self, values: dict[str, Any] | None = None) -> str:
        values = values or {}
        base_url = str(values.get("base_url") or "").strip().rstrip("/") or None
        if base_url and not base_url.lower().startswith(("http://", "https://")):
            raise err("bad_settings")
        return self._ai.test_connection(
            str(values.get("api_key") or "").strip() or None,
            base_url,
            str(values.get("model_id") or "").strip() or None,
        )

    # ------------------------------------------------------------ sessions
    @_safe
    def create_session(self, inherit_from: str | None = None) -> dict[str, Any]:
        """A new session; it starts with the same document as `inherit_from` (or the latest one)."""
        return self._new_session(inherit_from)

    @_safe
    def rename_session(self, session_id: str, title: str) -> dict[str, Any] | None:
        return self._storage.rename_session(session_id, title)

    @_safe
    def delete_session(self, session_id: str) -> list[dict[str, Any]]:
        with self._jobs_lock:
            for job in self._jobs.values():
                if job.session_id == session_id:
                    job.cancel.set()
        self._storage.delete_session(session_id)
        sessions = self._storage.list_sessions()
        if not sessions:
            sessions = [self._new_session()]
        return sessions

    @_safe
    def get_messages(self, session_id: str) -> list[dict[str, Any]]:
        return self._storage.get_messages(session_id)

    # ------------------------------------------------------ document library
    @_safe
    def list_documents(self) -> list[dict[str, Any]]:
        return self._storage.list_documents()

    @_safe
    def select_document(self, session_id: str, document_id: int) -> dict[str, Any] | None:
        if not self._storage.document_info(document_id):
            raise err("no_document")
        return self._storage.set_session_document(session_id, document_id)

    @_safe
    def remove_document(self, document_id: int) -> dict[str, Any]:
        self._storage.delete_document(document_id)
        with self._index_lock:
            self._indexes.pop(document_id, None)
        return {"documents": self._storage.list_documents(), "sessions": self._storage.list_sessions()}

    @_safe
    def pick_document(self, session_id: str | None = None) -> dict[str, Any]:
        """Open the native file dialog and load the chosen file into the library."""
        if self._window is None:
            raise err("internal")
        import webview  # imported lazily so the backend can be tested without pywebview

        dialog_type = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        chosen = self._window.create_file_dialog(
            dialog_type,
            allow_multiple=False,
            file_types=("Документы (*.txt;*.docx;*.pdf)",),
        )
        if not chosen:
            return {"cancelled": True}
        path = chosen[0] if isinstance(chosen, (list, tuple)) else chosen
        return self._load_path(str(path), session_id)

    @_safe
    def load_document_path(self, path: str, session_id: str | None = None) -> dict[str, Any]:
        """Used for drag-and-drop when the webview reports the real file path."""
        if not path or not os.path.isfile(path):
            raise err("parse_failed")
        return self._load_path(path, session_id)

    def _load_path(self, path: str, session_id: str | None) -> dict[str, Any]:
        name = os.path.basename(path)
        self._emit("doc_start", name=name)
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            raise err("parse_failed")
        return {"cancelled": False, **self._load(name, data, session_id)}

    @_safe
    def load_document_bytes(self, name: str, b64: str, session_id: str | None = None) -> dict[str, Any]:
        """Used for drag-and-drop: the page sends the file content as base64."""
        try:
            data = base64.b64decode(b64.split(",", 1)[-1])
        except Exception:
            raise err("parse_failed")
        self._emit("doc_start", name=name)
        return {"cancelled": False, **self._load(name, data, session_id)}

    def _load(self, name: str, data: bytes, session_id: str | None) -> dict[str, Any]:
        self._log.info("Loading document %r (%d bytes)", name, len(data))
        last = [0.0]

        def progress(value: float) -> None:
            if value - last[0] >= 0.04:
                last[0] = value
                self._emit("doc_progress", value=round(value, 3))

        try:
            parsed = parse_document(name, data, progress)
        except AppError as exc:
            self._log.warning("Document %r rejected: %s (%s)", name, exc.code, exc.message)
            raise
        chunks = build_chunks(parsed.segments)
        if not chunks:
            self._log.warning("Document %r produced no chunks", name)
            raise err("empty_document")
        self._log.info(
            "Document %r parsed: kind=%s chars=%d chunks=%d warnings=%d",
            name, parsed.kind, sum(len(s.text) for s in parsed.segments), len(chunks), len(parsed.warnings),
        )
        doc_id = self._storage.save_document(name, parsed.kind, chunks, parsed.warnings)
        session = self._storage.set_session_document(session_id, doc_id) if session_id else None
        self._emit("doc_progress", value=1.0)
        return {
            "document": self._storage.document_info(doc_id),
            "documents": self._storage.list_documents(),
            "session": session,
        }

    # -------------------------------------------------------- shared checks
    def _prepare(self, session_id: str, question: str | None = None) -> tuple[dict[str, Any], DocumentIndex, dict[str, Any]]:
        session = self._storage.get_session(session_id)
        if not session:
            raise err("session_gone")
        index = self._index_for(session["document_id"])  # a missing document is reported before a missing key
        if not self._settings.api_key:
            raise err("no_key")
        doc = self._storage.document_info(session["document_id"]) or {}
        return session, index, doc

    @staticmethod
    def _clean_question(question: str) -> str:
        question = " ".join((question or "").split())[:MAX_QUESTION]
        if not question:
            raise err("empty_question")
        return question

    def _store(self, session_id: str, question: dict[str, Any], answer: dict[str, Any], title_hint: str) -> dict[str, Any] | None:
        try:
            self._storage.add_exchange(session_id, question, answer)
        except KeyError:
            raise err("session_gone")
        session = self._storage.get_session(session_id)
        if session and session["title"] == DEFAULT_TITLE and session["count"] <= 1:
            session = self._storage.rename_session(session_id, title_hint[:48])
        return session

    # ----------------------------------------------------------------- Q&A
    @_safe
    def ask(self, session_id: str, question: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._ask(session_id, question, None, options)

    @_safe
    def ask_clarified(self, session_id: str, question: str, choice: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
        choice = " ".join((choice or "").split())
        if not choice:
            raise err("empty_question")
        return self._ask(session_id, question, choice[:500], options)

    def _ask(self, session_id: str, question: str, clarification: str | None, options: dict[str, Any] | None) -> dict[str, Any]:
        question = self._clean_question(question)
        _, index, doc = self._prepare(session_id)
        usage = Usage()
        result = answer_question(question, clarification, index, self._settings, self._chat(options, usage))
        if result["status"] == "clarify":
            return result  # nothing is stored until the question is actually answered

        answer = {
            "status": "answer",
            "verdict": result["verdict"],
            "quote": result["quote"],
            "source_location": result["source_location"],
            "explanation": result.get("explanation"),
            "partial": bool(result.get("partial")),
            "clarified_as": clarification,
            "document": doc.get("name"),
            "reasoning": bool((options or {}).get("reasoning")),
            "usage": usage.as_dict(),
        }
        session = self._store(session_id, {"text": question}, answer, question)
        return {**answer, "session": session}

    @_safe
    def explain_question(self, session_id: str, question: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
        """Free-form question about the document: an explanation with verified quotes."""
        question = self._clean_question(question)
        _, index, doc = self._prepare(session_id)
        usage = Usage()
        result = answer_open(question, index, self._settings, self._chat(options, usage))
        answer = {
            "kind": "explain",
            "status": result["status"],
            "text": result["text"],
            "citations": result["citations"],
            "cited": result["cited"],
            "partial": bool(result.get("partial")),
            "document": doc.get("name"),
            "reasoning": bool((options or {}).get("reasoning")),
            "usage": usage.as_dict(),
        }
        session = self._store(session_id, {"text": question, "kind": "explain"}, answer, question)
        return {**answer, "session": session}

    # ------------------------------------------------------- batch check
    @_safe
    def start_batch(self, session_id: str, text: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
        """Start checking a list of claims (one per line) in a background thread."""
        claims = parse_claims(text)
        if not claims:
            raise err("batch_empty")
        if len(claims) > MAX_CLAIMS:
            raise err("batch_too_many")
        _, index, doc = self._prepare(session_id)
        with self._jobs_lock:
            if any(j.state == "running" for j in self._jobs.values()):
                raise err("batch_busy")
            for old in [k for k, j in self._jobs.items() if j.state != "running"][:-3]:
                del self._jobs[old]  # keep only the last few finished jobs
            job = _Job(session_id, claims, doc.get("name") or "", bool((options or {}).get("reasoning")))
            self._jobs[job.id] = job
        self._log.info("Batch %s started: %d claims, reasoning=%s", job.id[:8], len(claims), job.reasoning)
        threading.Thread(target=self._run_job, args=(job, index, options), daemon=True).start()
        return {"job_id": job.id, "total": len(claims)}

    def _run_job(self, job: _Job, index: DocumentIndex, options: dict[str, Any] | None) -> None:
        def on_items(updates: list[tuple[int, dict[str, Any]]]) -> None:
            with self._jobs_lock:
                for i, item in updates:
                    job.items[i] = item

        try:
            answer_many(job.claims, index, self._settings, self._chat(options, job.usage), on_items, job.cancel.is_set)
        except AppError as exc:
            job.error = exc.message
            self._log.warning("Batch %s stopped: %s", job.id[:8], exc.code)
        except Exception:
            self._log.exception("Batch %s crashed", job.id[:8])
            job.error = err("internal").message
        try:
            self._finish_job(job)
        except Exception:
            self._log.exception("Batch %s could not be saved", job.id[:8])
            job.error = job.error or err("internal").message
            job.state = "failed"

    def _finish_job(self, job: _Job) -> None:
        with self._jobs_lock:
            for i, item in enumerate(job.items):
                if item.get("verdict") == "pending":
                    job.items[i] = {"n": i + 1, "claim": item["claim"], "verdict": "skipped", "quote": None,
                                    "source_location": None, "explanation": None, "error": None}
            items = [dict(it) for it in job.items]
        job.summary = summarize(items)
        worked = job.summary["total"] - job.summary["skipped"]
        if worked > 0:
            question = {"text": f"Проверка списка: {len(items)}", "kind": "batch", "claims": job.claims}
            answer = {"kind": "batch", "items": items, "summary": job.summary,
                      "cancelled": job.cancel.is_set(), "note": job.error, "document": job.document,
                      "reasoning": job.reasoning, "usage": job.usage.as_dict()}
            try:
                job.session = self._store(job.session_id, question, answer, "Список: " + job.claims[0][:40])
            except AppError:
                job.error = job.error or err("session_gone").message  # the session was deleted meanwhile
        job.state = "cancelled" if job.cancel.is_set() else ("failed" if job.error else "done")
        self._log.info("Batch %s finished: %s %s", job.id[:8], job.state, job.summary)

    @_safe
    def batch_status(self, job_id: str) -> dict[str, Any]:
        with self._jobs_lock:
            job = self._jobs.get(job_id)
            if not job:
                raise err("internal")
            items = [dict(it) for it in job.items]
            state, error, session, summary = job.state, job.error, job.session, job.summary
        done = sum(1 for it in items if it.get("verdict") != "pending")
        return {"state": state, "items": items, "done": done, "total": len(items), "error": error,
                "session": session, "summary": summary, "usage": job.usage.as_dict(),
                "document": job.document, "reasoning": job.reasoning}

    @_safe
    def running_batch(self, session_id: str) -> dict[str, Any] | None:
        """The running batch of a session (to resume the live view after switching sessions)."""
        with self._jobs_lock:
            for job in self._jobs.values():
                if job.session_id == session_id and job.state == "running":
                    return {"job_id": job.id, "claims": job.claims}
        return None

    @_safe
    def cancel_batch(self, job_id: str) -> bool:
        with self._jobs_lock:
            job = self._jobs.get(job_id)
        if job:
            job.cancel.set()
        return True

    # ------------------------------------------------------------- export
    def _save_path(self, default_name: str, label: str, ext: str) -> str | None:
        if self._window is None:
            raise err("internal")
        import webview

        dialog_type = webview.FileDialog.SAVE if hasattr(webview, "FileDialog") else webview.SAVE_DIALOG
        chosen = self._window.create_file_dialog(
            dialog_type, save_filename=default_name, file_types=(f"{label} (*.{ext})",)
        )
        if not chosen:
            return None
        path = str(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
        return path if path.lower().endswith(f".{ext}") else f"{path}.{ext}"

    @staticmethod
    def _write(path: str, data: bytes) -> None:
        try:
            with open(path, "wb") as fh:
                fh.write(data)
        except OSError:
            raise err("internal", "Не удалось сохранить файл. Выберите другую папку.")

    @_safe
    def export_csv(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        """CSV with a UTF-8 BOM and semicolons: opens correctly in Excel."""
        if not isinstance(items, list) or not items:
            raise err("internal")
        path = self._save_path("NutriChek-проверка.csv", "Таблица CSV", "csv")
        if not path:
            return {"cancelled": True}
        self._write(path, items_to_csv(items).encode("utf-8-sig"))
        return {"cancelled": False, "path": path}

    @_safe
    def export_docx(self, items: list[dict[str, Any]], document_name: str | None = None) -> dict[str, Any]:
        if not isinstance(items, list) or not items:
            raise err("internal")
        path = self._save_path("NutriChek-проверка.docx", "Документ Word", "docx")
        if not path:
            return {"cancelled": True}
        self._write(path, items_to_docx(items, document_name))
        return {"cancelled": False, "path": path}
