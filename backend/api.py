"""Python API exposed to JavaScript through pywebview (window.pywebview.api.*).

Every public method returns {"ok": True, "data": ...} or {"ok": False, "code": ..., "error": "<Russian text>"}.
Names starting with an underscore are not exposed to JS.
"""
from __future__ import annotations

import base64
import functools
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import sys
import threading
import time
import uuid
import webbrowser
from typing import Any, Callable

from . import __version__, describe, downloader, exporters, ocr, prompts, tts, updater
from .accounts import DEFAULT_ID, AccountError, Accounts
from .speech import SpeechService
from .textutil import shorten
from .history import build_history
from .ai_client import AiClient, Usage
from .batch import MAX_CLAIMS, answer_many, items_to_csv, items_to_docx, parse_claims, summarize
from .claims_file import read_claims_file
from .documents import DocumentIndex, LibraryIndex, build_chunks, locate_quote, parse_document
from .engine import retrieval_query, answer_chat, answer_open, answer_question
from .errors import AppError, err
from .log import setup_logging
from .paths import app_data_dir
from .settings import SLOT_IDS, Settings
from .storage import DEFAULT_TITLE, Storage
from .usage import UsageLedger

MAX_QUESTION = 2000
MAX_PARALLEL_CALLS = 3     # simultaneous model calls across all sessions
INDEX_CACHE = 3            # file sets kept ready for search
DOC_EXT = (".txt", ".docx", ".pdf")
SUPPORTED_IMPORT_EXT = (".txt", ".docx", ".pdf")   # formats the knowledge base can index
MAX_FOLDER_FILES = 2000    # files taken from one folder of the disk

# Methods that work before anyone is signed in (the login screen itself, the theme, the shared key).
NO_PROFILE_METHODS = frozenset({
    "bootstrap", "accounts_state", "register", "login", "logout", "change_password", "delete_account",
    "get_settings", "save_settings", "set_theme", "set_scale",
})


def _safe(fn: Callable) -> Callable:
    @functools.wraps(fn)
    def wrapper(self: "Api", *args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            if self._storage is None and fn.__name__ not in NO_PROFILE_METHODS:
                raise err("auth_required")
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
        self.message_id: int | None = None
        self.document_id: int | None = None


class _ImportJob:
    """Files being added to a folder in the background."""

    def __init__(self, items: list[tuple[str, int | None]]):
        self.id = uuid.uuid4().hex
        self.items = items                       # [(path, library folder id)]
        self.folder_id = items[0][1] if items else None
        self.state = "running"      # running | done
        self.done = 0
        self.added = 0
        self.current = ""
        self.failed: list[dict[str, str]] = []


class _DescribeJob:
    """The model writing short descriptions of files in the background."""

    def __init__(self, ids: list[int]):
        self.id = uuid.uuid4().hex
        self.ids = ids
        self.state = "running"      # running | done | cancelled
        self.done = 0
        self.added = 0
        self.failed: list[str] = []
        self.stopped: str | None = None
        self.cancel = threading.Event()


class Api:
    def __init__(self, data_dir: str | None = None):
        self._base = data_dir or str(app_data_dir())
        self._accounts = Accounts(self._base)
        self._settings: Settings = Settings(os.path.join(self._base, "config.json"))
        self._log = setup_logging(lambda: self._settings.api_key)
        self._storage: Storage | None = None
        self._profile_id: str | None = None
        self._implicit = False          # an existing installation before its first password: no login yet
        self._usage: UsageLedger | None = None
        self._voice: SpeechService | None = None
        self._ai: AiClient | None = None
        self._window: Any = None
        self._gate = threading.BoundedSemaphore(MAX_PARALLEL_CALLS)
        self._indexes: dict[tuple, LibraryIndex] = {}
        self._imports: dict[str, _ImportJob] = {}
        self._describes: dict[str, _DescribeJob] = {}
        self._index_lock = threading.Lock()
        self._jobs: dict[str, _Job] = {}
        self._jobs_lock = threading.Lock()
        self._login_window: Any = None
        self._dl_cookies: list[dict] = []
        self._dl_tasks: list[Any] = []
        self._dl_job: dict[str, Any] | None = None
        self._dl_thread: threading.Thread | None = None
        self._pending_download: str | None = None
        self._pending_only: bool = True        # «только конспекты» remembered while the login window is open
        self._watching = False
        self._dl_course_title: str = ""
        # An installation that already has chats and no accounts yet keeps opening as before:
        # the first profile is then made on top of the same folder, nothing is moved or lost.
        if self._accounts.empty() and (data_dir is not None or self._accounts.has_legacy_data()):
            self._open_profile(None)
            self._implicit = True

    # ------------------------------------------------------------ profiles
    def _open_profile(self, account_id: str | None) -> None:
        """Point every service at the personal folder of the account (None = the old, shared folder)."""
        self._close_profile()
        base = str(self._accounts.profile_dir(account_id)) if account_id else self._base
        os.makedirs(base, exist_ok=True)
        shared = os.path.join(self._base, "config.json")
        later = bool(account_id) and account_id != DEFAULT_ID
        self._settings = Settings(os.path.join(base, "config.json"), shared=shared, only_shared=later)
        self._storage = Storage(os.path.join(base, "nutrichek.db"))
        self._ai = AiClient(self._settings)
        self._usage = UsageLedger(os.path.join(base, "usage.json"))
        self._voice = SpeechService(self._settings, self._usage, tts.SpeechCache(os.path.join(base, "tts_cache")))
        self._ai.on_usage = self._record_usage
        pin, pout = self._settings.get("price_in") or 0, self._settings.get("price_out") or 0
        if pin or pout:
            self._usage.stamp(pin, pout)    # freeze the already-counted days at the current prices
        self._profile_id = account_id
        self._indexes = {}
        with self._jobs_lock:
            self._jobs = {}

    def _close_profile(self) -> None:
        if self._storage is not None:
            try:
                self._storage.close()
            except Exception:
                pass
        self._storage = None

    @staticmethod
    def _account_error(exc: AccountError) -> AppError:
        return err(exc.code)

    @property
    def _account(self) -> dict[str, Any] | None:
        return self._accounts.get(self._profile_id) if self._profile_id else None

    @_safe
    def accounts_state(self) -> dict[str, Any]:
        account = self._account
        return {"profiles": self._accounts.list(),
                "signed_in": self._storage is not None,
                "implicit": self._implicit,
                "email": (account or {}).get("email") or "",
                "name": (account or {}).get("name") or ""}

    @_safe
    def register(self, email: str, password: str, name: str = "") -> dict[str, Any]:
        try:
            account = self._accounts.register(email, password, name)
        except AccountError as exc:
            raise self._account_error(exc)
        self._open_profile(account["id"])
        self._implicit = False
        return {"account": account, "state": self.bootstrap()["data"]}

    @_safe
    def login(self, email: str, password: str) -> dict[str, Any]:
        try:
            account = self._accounts.login(email, password)
        except AccountError as exc:
            raise self._account_error(exc)
        self._open_profile(account["id"])
        self._implicit = False
        return {"account": account, "state": self.bootstrap()["data"]}

    @_safe
    def logout(self) -> dict[str, Any]:
        self._close_profile()
        self._profile_id = None
        return self.bootstrap()["data"]

    @_safe
    def change_password(self, old: str, new: str) -> bool:
        if not self._profile_id:
            raise err("auth_required")
        try:
            self._accounts.change_password(self._profile_id, old, new)
        except AccountError as exc:
            raise self._account_error(exc)
        return True

    @_safe
    def delete_account(self, password: str) -> dict[str, Any]:
        if not self._profile_id:
            raise err("auth_required")
        try:
            self._accounts.remove(self._profile_id, password)
        except AccountError as exc:
            raise self._account_error(exc)
        self._close_profile()
        self._profile_id = None
        return self.bootstrap()["data"]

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

    def _index_for_session(self, session_id: str) -> LibraryIndex:
        """One index over the files of every folder that is open (the «eye») in this session."""
        docs = self._storage.visible_documents(session_id)
        if not docs:
            raise err("no_open_folder" if self._storage.list_documents() else "no_document")
        key = tuple((d["id"], d["loaded_at"], d["name"], d["ai_name"]) for d in docs)
        with self._index_lock:
            cached = self._indexes.get(key)
        if cached:
            return cached
        # Reading and parsing the chunks is the expensive part: do it without holding the lock,
        # so a parallel session is not stuck waiting for this one.
        lists, used = [], []
        for d in docs:
            loaded = self._storage.load_chunks(d["id"])
            if loaded:
                lists.append(loaded[0])
                used.append({"id": d["id"], "name": d["name"], "ai_name": d["ai_name"]})
        if not used:
            raise err("no_document")
        index = LibraryIndex(used, lists)
        with self._index_lock:
            index = self._indexes.setdefault(key, index)
            while len(self._indexes) > INDEX_CACHE:
                self._indexes.pop(next(iter(self._indexes)))
            return index

    @staticmethod
    def _doc_ref(index: LibraryIndex, quote: str | None = None) -> tuple[str, int | None]:
        """Name and id to show for an answer: the file the quote comes from, else the only open file."""
        if quote:
            did = index.doc_for_quote(quote)
            for d in index.docs:
                if d["id"] == did:
                    return d["name"], did
        if len(index.docs) == 1:
            return index.docs[0]["name"], index.docs[0]["id"]
        return f"{len(index.docs)} файлов", None

    def _history(self, session_id: str) -> list[dict[str, Any]]:
        """The last few exchanges of this session, so «сложи» or «а для детей?» is understood."""
        turns = int(self._settings.get("memory_turns") or 0)
        if turns <= 0:
            return []
        return build_history(self._storage.get_messages(session_id), turns)

    def _scan(self, index: LibraryIndex, query: str, session_id: str) -> dict[str, Any]:
        """Which files the question touched. Sent to the page at once so the «eye» can run over them."""
        marks = index.scan(query, int(self._settings.get("context_chars")), int(self._settings.get("retrieval_chars")))
        scan = {"hit": [i for i, m in marks.items() if m == "hit"],
                "weak": [i for i, m in marks.items() if m == "weak"],
                "seen": [d["id"] for d in index.docs]}
        self._emit("scan", session_id=session_id, **scan)
        return scan

    def _chat(self, options: dict[str, Any] | None, usage: Usage) -> Callable[..., str]:
        reasoning = bool((options or {}).get("reasoning"))
        return self._ai.bound(reasoning=reasoning, usage=usage, gate=self._gate)

    def _service_chat(self, usage: Usage) -> Callable[..., str]:
        """The model call for small service jobs (names, descriptions): the service key when it is on, else the main one.

        No reasoning hint: these answers are a few dozen tokens, and on a reasoning model the hint made the
        model spend the whole budget on thinking and return nothing (a session kept the raw first question)."""
        profile = self._settings.service_profile()
        return self._ai.bound(reasoning=None, usage=usage, gate=self._gate,
                              profile=profile if profile["source"] == "service" else None)

    def _creds(self, values: dict[str, Any] | None) -> tuple[str, str, str]:
        """(key, address, model) typed on the settings page. With `slot` the saved key of that slot and
        the main address/model fill what was left empty; a slot never borrows the main key."""
        values = values or {}
        key = str(values.get("api_key") or "").strip()
        base = str(values.get("base_url") or "").strip().rstrip("/")
        model = str(values.get("model_id") or "").strip()
        slot_id = str(values.get("slot") or "")
        if slot_id:
            if slot_id not in SLOT_IDS:
                raise err("bad_settings")
            slot = self._settings.slot(slot_id)
            key = key or slot["api_key"]
            base = base or slot["base_url"] or str(self._settings.get("base_url") or "")
            model = model or slot["model_id"] or str(self._settings.get("model_id") or "")
            if not key:
                raise err("no_key")
        if base and not base.lower().startswith(("http://", "https://")):
            raise err("bad_settings")
        return key, base, model

    def _new_session(self, inherit_from: str | None = None) -> dict[str, Any]:
        session = self._storage.create_session()
        if inherit_from:
            self._storage.copy_closed_folders(inherit_from, session["id"])    # same eyes open and closed
        return session

    # ------------------------------------------------------------- startup
    @_safe
    def bootstrap(self) -> dict[str, Any]:
        state = {"version": __version__,
                 "accounts": {"profiles": self._accounts.list(), "signed_in": self._storage is not None,
                              "implicit": self._implicit, "email": (self._account or {}).get("email") or ""},
                 "settings": self._settings.public()}
        if self._storage is None:
            return state
        sessions = self._storage.list_sessions()
        if not sessions:
            sessions = [self._new_session()]
        return {
            **state,
            "sessions": sessions,
            "documents": self._storage.list_documents(),
            "folders": self._storage.list_library(None),
            "features": {"ocr": ocr.available(), "windows": sys.platform == "win32", "mac": sys.platform == "darwin"},
        }

    # ------------------------------------------------------------ settings
    @_safe
    def get_settings(self) -> dict[str, Any]:
        return self._settings.public()

    @_safe
    def save_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        values = values or {}
        if values.get("price_in") is not None or values.get("price_out") is not None:
            # Freeze the days counted so far at the prices being saved, so a later provider change
            # does not rewrite the money already spent.
            self._usage.stamp(float(values.get("price_in") or 0), float(values.get("price_out") or 0))
        self._settings.update(values)
        return self._settings.public()

    @_safe
    def set_theme(self, theme: str) -> bool:
        self._settings.update({"theme": theme})
        return True

    @_safe
    def set_scale(self, scale: float) -> float:
        self._settings.update({"scale": scale})
        return self._settings.public()["scale"]

    @_safe
    def test_connection(self, values: dict[str, Any] | None = None) -> str:
        key, base, model = self._creds(values)
        return self._ai.test_connection(key or None, base or None, model or None)

    @_safe
    def model_prices(self, values: dict[str, Any] | None = None) -> dict[str, Any]:
        """Auto-fill the price fields: ask the service for this model's per-million prices."""
        key, base, model = self._creds(values)
        return self._ai.model_prices(key if values and values.get("slot") else (key or None), base or None, model or None)

    @_safe
    def detect_provider(self, values: dict[str, Any] | None = None) -> dict[str, Any]:
        """Find the service address from the API key (prefix, then probing the known services)."""
        values = values or {}
        if values.get("slot"):
            key = self._creds(values)[0]                  # a slot is checked with its own key only
        else:
            key = str(values.get("api_key") or "").strip() or self._settings.api_key
        return self._ai.detect_base_url(key)

    @_safe
    def extra_key_reveal(self, slot: str) -> str:
        """The saved key of an extra slot, for the «eye» on the settings page (the main key is never sent)."""
        if slot not in SLOT_IDS:
            raise err("bad_settings")
        return self._settings.slot(slot)["api_key"]

    # ------------------------------------------------------- reading aloud
    # The work is done by `SpeechService`; these are the calls the page makes.
    @_safe
    def tts_estimate(self, text: str) -> dict[str, Any]:
        """The price of reading a text aloud (nothing is bought): characters, cost, what is already on disk, limits."""
        return self._voice.estimate(text)

    @_safe
    def tts_prepare(self, text: str) -> dict[str, Any]:
        """Cut an answer into pieces for reading. `cloud` is false when no voice model is chosen:
        the page then reads with the system voice (free)."""
        est = self._voice.estimate(text)
        return {"chunks": est["chunks"], "cloud": est["cloud"]}

    @_safe
    def tts_chunk(self, text: str) -> dict[str, Any]:
        """One piece of text as sound ({audio: base64, mime, chars, cost, cached})."""
        return self._voice.chunk(text)

    @_safe
    def tts_test(self, values: dict[str, Any] | None = None) -> dict[str, Any]:
        """A short sample with the voice settings typed on the page."""
        return self._voice.sample(values)

    @_safe
    def tts_download(self, text: str, name: str = "") -> dict[str, Any]:
        """Save the spoken text as one audio file. The place is asked first, so cancelling costs nothing."""
        safe = re.sub(r'[\\/:*?"<>|]+', " ", name or "").strip()[:60] or "NutriChek-озвучка"
        path = self._save_path(f"{safe}.mp3", "Звук MP3", "mp3")
        if not path:
            return {"cancelled": True}
        audio, ext, cost, chars = self._voice.render(text)
        if ext != "mp3":
            path = path[: -len(".mp3")] + "." + ext
        self._write(path, audio)
        return {"cancelled": False, "path": path, "cost": cost, "chars": chars}

    @_safe
    def tts_stats(self) -> dict[str, Any]:
        return self._voice.stats()

    @_safe
    def tts_catalog(self) -> dict[str, Any]:
        return self._voice.catalog()

    @_safe
    def tts_clear_cache(self) -> int:
        return self._voice.clear_cache()

    @_safe
    def balance(self) -> dict[str, Any] | None:
        """The account balance at the model service (None when the service does not expose it)."""
        return self._ai.balance()

    # ------------------------------------------------------------ sessions
    @_safe
    def create_session(self, inherit_from: str | None = None) -> dict[str, Any]:
        """A new session; it starts with the same document as `inherit_from` (or the latest one)."""
        return self._new_session(inherit_from)

    @_safe
    def rename_session(self, session_id: str, title: str) -> dict[str, Any] | None:
        return self._storage.rename_session(session_id, title)

    @_safe
    def name_session(self, session_id: str, question: str = "") -> dict[str, Any] | None:
        """Ask the model for a short session title.

        The UI calls this after the first message in every mode. Without `question` (the person just said
        «переименуй сессию») the last question of the session is used as the topic.
        """
        session = self._storage.get_session(session_id)
        if not session:
            raise err("session_gone")
        topic = " ".join((question or "").split())
        if not topic:
            for message in reversed(self._storage.get_messages(session_id)):
                if message.get("role") == "user" and message.get("text"):
                    topic = " ".join(str(message["text"]).split())
                    break
        if not topic:
            return None
        usage = Usage()
        chat = self._service_chat(usage)
        instruction = str(self._settings.get("prompt_session_title") or "")
        # A generous cap: some reasoning models spend visible tokens thinking before the title.
        raw = chat([{"role": "user", "content": prompts.title_request(topic, instruction)}], max_tokens=1000)
        title = self._clean_title(raw or "")
        if not title:
            self._log.warning("The model returned no session title for %r", topic[:200])
            return None
        return self._apply_title(session_id, title)

    @_safe
    def pin_session(self, session_id: str, pinned: bool) -> list[dict[str, Any]]:
        self._storage.set_pinned(session_id, bool(pinned))
        return self._storage.list_sessions()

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
    def list_trash(self) -> list[dict[str, Any]]:
        """Sessions deleted in this run; they are gone for good once the app closes."""
        return self._storage.list_trash()

    @_safe
    def restore_session(self, session_id: str) -> list[dict[str, Any]]:
        self._storage.restore_session(session_id)
        sessions = self._storage.list_sessions()
        if not sessions:
            sessions = [self._new_session()]
        return sessions

    @_safe
    def get_messages(self, session_id: str) -> list[dict[str, Any]]:
        return self._storage.get_messages(session_id)

    # ------------------------------------------- bookmarks, notes, search, stats
    @_safe
    def set_mark(self, message_id: int, bookmarked: bool | None = None, note: str | None = None) -> dict[str, Any]:
        try:
            return self._storage.set_mark(int(message_id), bookmarked, note)
        except (KeyError, ValueError, TypeError):
            raise err("internal")

    @_safe
    def list_bookmarks(self) -> list[dict[str, Any]]:
        return self._storage.list_bookmarks()

    @_safe
    def search_history(self, query: str) -> list[dict[str, Any]]:
        return self._storage.search(str(query or "")[:200])

    @_safe
    def get_stats(self) -> dict[str, Any]:
        return self._storage.stats()

    def _record_usage(self, prompt: int = 0, completion: int = 0, reasoning: int = 0,
                      cost: float = 0.0, price_in: float | None = None,
                      price_out: float | None = None) -> None:
        """Every model call: count its tokens and its rouble cost (the service's own price when given).
        Calls made with an extra key use that key's own prices instead of the main ones."""
        self._usage.add(prompt, completion, reasoning,
                        (self._settings.get("price_in") if price_in is None else price_in) or 0,
                        (self._settings.get("price_out") if price_out is None else price_out) or 0,
                        cost)

    @_safe
    def usage_stats(self) -> dict[str, Any]:
        """Tokens spent by the model, by day, across everything (not tied to sessions)."""
        return self._usage.data()

    # ------------------------------------------------------ document library
    @_safe
    def list_documents(self) -> list[dict[str, Any]]:
        return self._storage.list_documents()

    def _library(self, session_id: str | None) -> dict[str, Any]:
        return {"folders": self._storage.list_library(session_id), "documents": self._storage.list_documents()}

    @_safe
    def get_library(self, session_id: str | None = None) -> dict[str, Any]:
        return self._library(session_id)

    @_safe
    def create_folder(self, name: str, session_id: str | None = None) -> dict[str, Any]:
        try:
            folder = self._storage.create_folder(name)
        except ValueError:
            raise err("folder_name")
        return {"folder": folder, **self._library(session_id)}

    @_safe
    def ensure_folder(self, name: str, session_id: str | None = None) -> dict[str, Any]:
        """Find or create a library folder with this exact name (used when a whole folder is dropped)."""
        name = " ".join((name or "").split())[:120] or "Папка"
        for f in self._storage.list_library(None):
            if f["name"] == name:
                return {"folder_id": int(f["id"]), **self._library(session_id)}
        folder = self._storage.create_folder(name)
        return {"folder_id": int(folder["id"]), **self._library(session_id)}

    @_safe
    def rename_folder(self, folder_id: int, name: str, session_id: str | None = None) -> dict[str, Any]:
        try:
            ok = self._storage.rename_folder(int(folder_id), name)
        except ValueError:
            raise err("folder_name")
        if not ok:
            raise err("no_folder")
        return self._library(session_id)

    @_safe
    def delete_folder(self, folder_id: int, session_id: str | None = None) -> dict[str, Any]:
        self._storage.delete_folder(int(folder_id))
        with self._index_lock:
            self._indexes.clear()
        return self._library(session_id)

    @_safe
    def set_folder_visible(self, session_id: str, folder_id: int, visible: bool) -> dict[str, Any]:
        """The eye on a folder: open = the model sees its files in this session."""
        if not self._storage.get_session(session_id):
            raise err("session_gone")
        if not self._storage.folder_exists(int(folder_id)):
            raise err("no_folder")
        self._storage.set_folder_visible(session_id, int(folder_id), bool(visible))
        return self._library(session_id)

    @_safe
    def set_document_meta(self, document_id: int, description: str, keywords: str, session_id: str | None = None) -> dict[str, Any]:
        """The user edits a file's description by hand; the model never overwrites it afterwards."""
        if not self._storage.document_info(int(document_id)):
            raise err("no_document")
        self._storage.set_document_meta(int(document_id), description or "", keywords or "", 2)
        return self._library(session_id)

    @_safe
    def document_view(self, document_id: int, quote: str | None = None, start: int | None = None,
                      count: int = 12) -> dict[str, Any]:
        """A window of the document for the in-app viewer, with the quote located for highlighting."""
        info = self._storage.document_info(document_id)
        loaded = self._storage.load_chunks(document_id) if info else None
        if not info or not loaded:
            raise err("no_document")
        chunks, _ = loaded
        hit = locate_quote(chunks, quote) if quote else None
        count = max(4, min(int(count or 12), 40))
        if start is None:
            start = max(0, (hit["chunk"] - count // 3) if hit else 0)
        start = max(0, min(int(start), max(0, len(chunks) - 1)))
        end = min(len(chunks), start + count)
        return {
            "name": info["name"], "total": len(chunks), "start": start, "end": end,
            "chunks": [{"i": i, "label": chunks[i]["label"], "text": chunks[i]["text"]} for i in range(start, end)],
            "highlight": hit,
        }

    @_safe
    def remove_document(self, document_id: int) -> dict[str, Any]:
        self._storage.delete_document(document_id)
        with self._index_lock:
            # Cached indexes are keyed by the whole set of open files: drop every set holding this one.
            for key in [k for k in self._indexes if any(d[0] == document_id for d in k)]:
                self._indexes.pop(key, None)
        return {"documents": self._storage.list_documents(), "sessions": self._storage.list_sessions(),
                "folders": self._storage.list_library(None)}

    # ------------------------------------------------------------ importing
    def _target_folder(self, folder_id: int | None) -> int | None:
        if folder_id is None:
            return None            # the storage then uses the folder «Без папки»
        if not self._storage.folder_exists(int(folder_id)):
            raise err("no_folder")
        return int(folder_id)

    def _dialog(self, kind: str, **kwargs: Any) -> Any:
        if self._window is None:
            raise err("internal")
        import webview  # imported lazily so the backend can be tested without pywebview

        if kind == "open":
            kind_value = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        else:
            kind_value = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        return self._window.create_file_dialog(kind_value, **kwargs)

    @_safe
    def pick_files(self, folder_id: int | None = None, session_id: str | None = None) -> dict[str, Any]:
        """Choose one or many files in the native dialog and put them into a folder."""
        folder = self._target_folder(folder_id)
        chosen = self._dialog("open", allow_multiple=True, file_types=("Документы (*.txt;*.docx;*.pdf)",))
        if not chosen:
            return {"cancelled": True}
        paths = [str(p) for p in (chosen if isinstance(chosen, (list, tuple)) else [chosen])]
        return {"cancelled": False, "job_id": self._start_import([(p, folder) for p in paths], session_id)}

    @_safe
    def pick_disk_folder(self, folder_id: int | None = None, session_id: str | None = None) -> dict[str, Any]:
        """Choose a folder on the computer: its files keep their subfolder structure as library folders.
        Without folder_id a new library folder with the same name is created."""
        chosen = self._dialog("folder")
        if not chosen:
            return {"cancelled": True}
        root = str(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
        if not os.path.isdir(root):
            raise err("parse_failed")
        items = self._collect_disk_items(root, folder_id)
        if not items[1]:
            raise err("parse_failed", "В этой папке нет файлов .txt, .docx или .pdf.")
        return {"cancelled": False, "folder_id": items[0], "job_id": self._start_import(items[1], session_id)}

    def _collect_disk_items(self, root: str, folder_id: int | None) -> tuple[int | None, list[tuple[str, int | None]]]:
        """(base folder id, [(path, folder id)]) — all files go into ONE library folder."""
        base_name = os.path.basename(root.rstrip("\\/")) or "Папка"
        if folder_id is None:
            base_id = self._storage.create_folder(base_name)["id"]
        else:
            base_id = self._target_folder(folder_id)
        items: list[tuple[str, int | None]] = []
        for base, dirs, files in os.walk(root):
            dirs.sort()
            for f in sorted(files):
                if f.lower().endswith(DOC_EXT) and not f.startswith("~$"):
                    items.append((os.path.join(base, f), base_id))
                    if len(items) >= MAX_FOLDER_FILES:
                        return base_id, items
        return base_id, items

    def _start_import(self, items: list[tuple[str, int | None]], session_id: str | None) -> str:
        with self._jobs_lock:
            if any(isinstance(j, _ImportJob) and j.state == "running" for j in self._imports.values()):
                raise err("import_busy")
            job = _ImportJob(items)
            self._imports[job.id] = job
            for old in [k for k, j in self._imports.items() if j.state != "running"][:-3]:
                del self._imports[old]
        threading.Thread(target=self._run_import, args=(job, session_id), daemon=True).start()
        return job.id

    def _run_import(self, job: "_ImportJob", session_id: str | None) -> None:
        for path, folder_id in job.items:
            name = os.path.basename(path)
            job.current = name
            try:
                with open(path, "rb") as fh:
                    data = fh.read()
                self._load(name, data, session_id, folder_id)
                job.added += 1
            except AppError as exc:
                job.failed.append({"name": name, "error": exc.message})
            except Exception:
                self._log.exception("Import of %r failed", name)
                job.failed.append({"name": name, "error": err("parse_failed").message})
            job.done += 1
        job.current = ""
        job.state = "done"

    @_safe
    def import_status(self, job_id: str, session_id: str | None = None) -> dict[str, Any]:
        job = self._imports.get(job_id)
        if not job:
            raise err("internal")
        out = {"state": job.state, "total": len(job.items), "done": job.done, "added": job.added,
               "current": job.current, "failed": job.failed, "folder_id": job.folder_id}
        if job.state != "running":
            out.update(self._library(session_id))
        return out

    @_safe
    def load_document_path(self, path: str, folder_id: int | None = None, session_id: str | None = None) -> dict[str, Any]:
        """Used for drag-and-drop when the webview reports the real file path."""
        if not path or not os.path.isfile(path):
            raise err("parse_failed")
        name = os.path.basename(path)
        with open(path, "rb") as fh:
            data = fh.read()
        return {"cancelled": False, **self._load(name, data, session_id, self._target_folder(folder_id))}

    @_safe
    def load_document_bytes(self, name: str, b64: str, folder_id: int | None = None,
                            session_id: str | None = None) -> dict[str, Any]:
        """Used for drag-and-drop: the page sends the file content as base64."""
        try:
            data = base64.b64decode(b64.split(",", 1)[-1])
        except Exception:
            raise err("parse_failed")
        self._emit("doc_start", name=name)
        return {"cancelled": False, **self._load(name, data, session_id, self._target_folder(folder_id))}

    def _load(self, name: str, data: bytes, session_id: str | None, folder_id: int | None = None) -> dict[str, Any]:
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
        doc_id = self._storage.save_document(name, parsed.kind, chunks, parsed.warnings, folder_id)
        session = self._storage.set_session_document(session_id, doc_id) if session_id else None
        self._emit("doc_progress", value=1.0)
        return {
            "document": self._storage.document_info(doc_id),
            "documents": self._storage.list_documents(),
            "session": session,
            **self._library(session_id),
        }

    # ---------------------------------------------------- file descriptions
    @_safe
    def describe_folder(self, folder_id: int, session_id: str | None = None, options: dict[str, Any] | None = None) -> dict[str, Any]:
        """Ask the model for a short description and keywords of every file that has none yet."""
        folder = next((f for f in self._storage.list_library(None) if f["id"] == int(folder_id)), None)
        if not folder:
            raise err("no_folder")
        naming = bool(self._settings.get("name_files"))
        todo = [d["id"] for d in folder["documents"] if d["described"] == 0 or (naming and d["names_src"] == 0)]
        if not self._settings.service_profile()["api_key"]:
            raise err("no_key")
        with self._jobs_lock:
            if any(isinstance(j, _DescribeJob) and j.state == "running" for j in self._describes.values()):
                raise err("describe_busy")
            job = _DescribeJob(todo)
            self._describes[job.id] = job
            for old in [k for k, j in self._describes.items() if j.state != "running"][:-3]:
                del self._describes[old]
        threading.Thread(target=self._run_describe, args=(job, options), daemon=True).start()
        return {"job_id": job.id, "total": len(todo)}

    def _run_describe(self, job: "_DescribeJob", options: dict[str, Any] | None) -> None:
        usage = Usage()
        chat = self._service_chat(usage)
        naming = bool(self._settings.get("name_files"))
        instruction = str(self._settings.get("prompt_file_name") or "")

        def one(doc_id: int) -> None:
            if job.cancel.is_set():
                return
            try:
                loaded = self._storage.load_chunks(doc_id)
                info = self._storage.document_info(doc_id)
                if not loaded or not info:
                    return
                changed = False
                if info["described"] == 0:                      # a hand-written description (2) is never overwritten
                    description, keywords = describe.describe_document(info["orig_name"], loaded[0], chat)
                    self._storage.set_document_meta(doc_id, description, keywords, 1)
                    changed = True
                if naming and info["names_src"] == 0:           # Russian name for the person, English one for the model
                    ru, en = describe.name_document(info["orig_name"], loaded[0], chat, instruction)
                    self._storage.set_document_names(doc_id, ru, en, 1)
                    changed = True
                if changed:
                    job.added += 1
            except AppError as exc:
                job.failed.append(exc.message)
                if exc.code in ("invalid_key", "no_key", "rate_limit", "network"):
                    job.cancel.set()      # no point in trying the rest
                    job.stopped = exc.message
            except Exception:
                self._log.exception("Describing %s failed", doc_id)
                job.failed.append(err("internal").message)
            finally:
                job.done += 1

        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(one, job.ids))
        job.state = "cancelled" if job.cancel.is_set() else "done"

    @_safe
    def describe_status(self, job_id: str, session_id: str | None = None) -> dict[str, Any]:
        job = self._describes.get(job_id)
        if not job:
            raise err("internal")
        out = {"state": job.state, "total": len(job.ids), "done": job.done, "added": job.added,
               "failed": len(job.failed), "stopped": job.stopped}
        if job.state != "running":
            out.update(self._library(session_id))
        return out

    @_safe
    def cancel_describe(self, job_id: str) -> bool:
        job = self._describes.get(job_id)
        if job:
            job.cancel.set()
        return True

    # -------------------------------------------------------- shared checks
    def _prepare(self, session_id: str) -> tuple[dict[str, Any], LibraryIndex, dict[str, Any]]:
        session = self._storage.get_session(session_id)
        if not session:
            raise err("session_gone")
        index = self._index_for_session(session_id)  # a missing file is reported before a missing key
        if not self._settings.api_key:
            raise err("no_key")
        name, did = self._doc_ref(index)
        return session, index, {"name": name, "id": did}

    @staticmethod
    def _clean_question(question: str) -> str:
        question = " ".join((question or "").split())[:MAX_QUESTION]
        if not question:
            raise err("empty_question")
        return question

    def _store(self, session_id: str, question: dict[str, Any], answer: dict[str, Any], title_hint: str) -> tuple[dict[str, Any] | None, int]:
        try:
            message_id = self._storage.add_exchange(session_id, question, answer)
        except KeyError:
            raise err("session_gone")
        session = self._storage.get_session(session_id)
        if session and session["title"] == DEFAULT_TITLE and session["count"] <= 1:
            # A quick name from the first message; the chat can refine it with the model's [[TITLE: …]].
            session = self._storage.rename_session(session_id, shorten(title_hint, 48))
        return session, message_id

    @staticmethod
    def _clean_title(raw: str) -> str:
        title = " ".join((raw or "").split()).strip(' "\'«»“”').strip()
        title = shorten(title, 60, ellipsis=False)
        return re.sub(r"[.!?;:,]+\s*$", "", title).strip()

    _TITLE_DIRECTIVE = re.compile(r"\[\[\s*TITLE:\s*(.+?)\]\]", re.I | re.S)

    def _extract_title(self, text: str) -> tuple[str, str]:
        """Pull a [[TITLE: ...]] directive out of a chat reply. Returns (clean text, title or '')."""
        m = self._TITLE_DIRECTIVE.search(text or "")
        if not m:
            return text, ""
        title = self._clean_title(m.group(1))
        clean = (text[:m.start()] + text[m.end():]).strip()
        return (clean or text), title

    def _apply_title(self, session_id: str, title: str | None) -> dict[str, Any] | None:
        """Rename the session from a model answer and tell the page. Empty titles are ignored."""
        clean = self._clean_title(title or "")
        if not clean:
            return None
        renamed = self._storage.rename_session(session_id, clean)
        if renamed:
            self._emit("session_title", session_id=session_id, title=clean)
        return renamed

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
        session, index, doc = self._prepare(session_id)
        name_it = int(session.get("count") or 0) == 0    # the model names the session on its first reply
        history = self._history(session_id)
        scan = self._scan(index, retrieval_query(question, history, clarification), session_id)
        usage = Usage()
        result = answer_question(question, clarification, index, self._settings, self._chat(options, usage),
                                 history, ask_title=name_it)
        if result["status"] == "clarify":
            return result  # nothing is stored until the question is actually answered
        doc_name, doc_id = self._doc_ref(index, result.get("quote"))

        answer = {
            "status": "answer",
            "verdict": result["verdict"],
            "quote": result["quote"],
            "source_location": result["source_location"],
            "explanation": result.get("explanation"),
            "partial": bool(result.get("partial")),
            "clarified_as": clarification,
            "document": doc_name,
            "document_id": doc_id,
            "scan": scan,
            "reasoning": bool((options or {}).get("reasoning")),
            "usage": usage.as_dict(),
        }
        session, message_id = self._store(session_id, {"text": question}, answer, question)
        if result.get("title"):              # the model was asked to rename the session
            renamed = self._apply_title(session_id, result["title"])
            if renamed:
                session = renamed
                answer["title_applied"] = True
        return {**answer, "session": session, "id": message_id}

    @_safe
    def explain_question(self, session_id: str, question: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
        """Free-form question about the document: an explanation with verified quotes."""
        question = self._clean_question(question)
        session, index, doc = self._prepare(session_id)
        name_it = int(session.get("count") or 0) == 0    # the model names the session on its first reply
        history = self._history(session_id)
        scan = self._scan(index, retrieval_query(question, history), session_id)
        usage = Usage()
        result = answer_open(question, index, self._settings, self._chat(options, usage), history,
                             ask_title=name_it)
        first = next((c["quote"] for c in result["citations"] if c.get("quote")), None)
        doc_name, doc_id = self._doc_ref(index, first)
        answer = {
            "kind": "explain",
            "status": result["status"],
            "text": result["text"],
            "citations": result["citations"],
            "cited": result["cited"],
            "partial": bool(result.get("partial")),
            "document": doc_name,
            "document_id": doc_id,
            "scan": scan,
            "reasoning": bool((options or {}).get("reasoning")),
            "usage": usage.as_dict(),
        }
        session, message_id = self._store(session_id, {"text": question, "kind": "explain"}, answer, question)
        if result.get("title"):              # the model was asked to rename the session
            renamed = self._apply_title(session_id, result["title"])
            if renamed:
                session = renamed
                answer["title_applied"] = True
        return {**answer, "session": session, "id": message_id}

    @_safe
    def chat_question(self, session_id: str, question: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
        """Free-form chat answer that needs no files at all."""
        question = self._clean_question(question)
        session = self._storage.get_session(session_id)
        if not session:
            raise err("session_gone")
        if not self._settings.api_key:
            raise err("no_key")
        history = self._history(session_id)
        first = int(session.get("count") or 0) == 0     # ask the model to name the session on its first reply
        usage = Usage()
        result = answer_chat(question, self._settings, self._chat(options, usage), history, ask_title=first)
        text, new_title = self._extract_title(result["text"])
        new_title = result.get("title") or new_title
        answer = {
            "kind": "chat",
            "status": result.get("status", "answer"),
            "text": text,
            "reasoning": bool((options or {}).get("reasoning")),
            "usage": usage.as_dict(),
        }
        session, message_id = self._store(session_id, {"text": question, "kind": "chat"}, answer, question)
        if new_title:                        # the model named the chat (first message or a rename request)
            try:
                renamed = self._apply_title(session_id, new_title)
                if renamed:
                    session = renamed
            except Exception:
                pass
        return {**answer, "session": session, "id": message_id}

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
            job.document_id = doc.get("id")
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
                      "document_id": job.document_id, "reasoning": job.reasoning, "usage": job.usage.as_dict()}
            try:
                job.session, job.message_id = self._store(job.session_id, question, answer, "Список: " + shorten(job.claims[0], 40))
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
            message_id = job.message_id
        done = sum(1 for it in items if it.get("verdict") != "pending")
        return {"state": state, "items": items, "done": done, "total": len(items), "error": error,
                "session": session, "summary": summary, "usage": job.usage.as_dict(),
                "document": job.document, "document_id": job.document_id, "message_id": message_id,
                "reasoning": job.reasoning}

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

    @_safe
    def pick_claims_file(self) -> dict[str, Any]:
        """Choose a .txt/.csv/.docx/.xlsx file; returns its claims as text (one per line)."""
        if self._window is None:
            raise err("internal")
        import webview

        dialog_type = webview.FileDialog.OPEN if hasattr(webview, "FileDialog") else webview.OPEN_DIALOG
        chosen = self._window.create_file_dialog(
            dialog_type, allow_multiple=False,
            file_types=("Списки (*.txt;*.csv;*.docx;*.xlsx)",),
        )
        if not chosen:
            return {"cancelled": True}
        path = str(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            raise err("parse_failed")
        text = read_claims_file(os.path.basename(path), data)
        return {"cancelled": False, "name": os.path.basename(path), "text": text, "count": len(text.splitlines())}

    @_safe
    def export_session(self, session_id: str, fmt: str, message_id: int | None = None) -> dict[str, Any]:
        """Save a whole session (or one answer, when message_id is given) as Word or PDF."""
        if fmt not in ("docx", "pdf"):
            raise err("export_failed")
        session = self._storage.get_session(session_id)
        if not session:
            raise err("session_gone")
        entries = exporters.entries_from_messages(self._storage.get_messages(session_id), message_id)
        doc = self._storage.document_info(session["document_id"]) if session["document_id"] else None
        title = session["title"] if message_id is None else "Ответ NutriChek"
        safe = re.sub(r'[\\/:*?"<>|]+', " ", title).strip()[:60] or "NutriChek"
        label = "Документ Word" if fmt == "docx" else "Документ PDF"
        path = self._save_path(f"{safe}.{fmt}", label, fmt)
        if not path:
            return {"cancelled": True}
        name = doc["name"] if doc else None
        data = exporters.to_docx(entries, title, name) if fmt == "docx" else exporters.to_pdf(entries, title, name)
        self._write(path, data)
        return {"cancelled": False, "path": path}

    # ------------------------------------------------------------- updates
    @_safe
    def check_update(self) -> dict[str, Any]:
        return updater.check()

    @_safe
    def changelog(self) -> dict[str, Any]:
        """The release notes of the running version, for the «Что нового» dialog."""
        return updater.release_notes()

    @_safe
    def whats_new(self) -> dict[str, Any] | None:
        """The changelog saved when the app was updated, shown once right after it restarts."""
        saved = self._settings.get("whats_new")
        if not isinstance(saved, dict):
            return None
        self._settings.update({"whats_new": None})
        if str(saved.get("version") or "").lstrip("vV") != __version__:
            return None
        return saved

    @_safe
    def install_update(self) -> dict[str, Any]:
        """Download the new build and replace this app's own file, then restart it (Windows)."""
        info = updater.check()
        if not info["available"]:
            return {"started": False, **info}
        if sys.platform == "win32" and (info.get("install_url") or info.get("asset_url")) and getattr(sys, "frozen", False):
            url = info.get("install_url") or info["asset_url"]
            path = updater.download(url, lambda v: self._emit("update_progress", value=round(v, 3)),
                                    alternatives=(info.get("asset_url"),), sha256=info.get("install_sha256", ""))
            self._log.info("Replacing the app with %s", path)
            notes = info["notes"] or updater.LOCAL_NOTES.get(info["latest"], "")
            self._settings.update({"whats_new": {"version": info["latest"], "notes": notes}})
            updater.self_replace(path, sys.executable)
            if self._window is not None:        # exit so the helper can overwrite the running exe
                threading.Timer(2.5, self._window.destroy).start()
            # PyInstaller keeps the exe locked until the process is really gone; close the window is not
            # always enough (WebView2 + helper threads), so force the exit like we do on macOS.
            threading.Timer(6.0, lambda: os._exit(0)).start()
            return {"started": True, **info}
        if sys.platform == "darwin" and (info.get("install_url") or info.get("dmg_url")) and getattr(sys, "frozen", False):
            # macOS: download the .dmg, then a helper swaps the whole .app bundle after we quit
            url = info.get("install_url") or info["dmg_url"]
            path = updater.download(url, lambda v: self._emit("update_progress", value=round(v, 3)),
                                    alternatives=(info.get("dmg_url"),), sha256=info.get("install_sha256", ""))
            bundle = os.path.abspath(os.path.join(os.path.dirname(sys.executable), "..", ".."))
            if not bundle.endswith(".app"):
                raise err("update_failed")
            self._log.info("Replacing the app bundle %s with %s", bundle, path)
            notes = info["notes"] or updater.LOCAL_NOTES.get(info["latest"], "")
            self._settings.update({"whats_new": {"version": info["latest"], "notes": notes}})
            updater.self_replace_mac(path, bundle, log=self._log.info)
            if self._window is not None:        # exit so the helper can swap the bundle
                threading.Timer(1.2, self._window.destroy).start()
            threading.Timer(6.0, lambda: os._exit(0)).start()   # make sure the process really exits
            return {"started": True, **info}
        if info["page"]:
            webbrowser.open(info["page"])
        return {"started": False, "opened_page": True, **info}

    # ------------------------------------------------------------ downloads
    def attach_login_window(self, window: Any) -> None:
        self._login_window = window

    @_safe
    def open_login(self) -> dict[str, Any]:
        """Open (or focus) a separate window with the course site so the user can sign in."""
        def _open() -> None:
            import webview

            try:
                if self._login_window is None:
                    self._login_window = webview.create_window(
                        "Вход на edpro", downloader.LOGIN_URL, width=1120, height=820,
                        min_size=(800, 600), background_color="#FFFFFF", text_select=True,
                    )
                else:
                    try:
                        self._login_window.load_url(downloader.LOGIN_URL)
                    except Exception:
                        pass
                    self._login_window.show()
            except Exception as exc:
                self._emit("dl_error", message=f"Не удалось открыть окно входа: {exc}")

        threading.Thread(target=_open, daemon=True).start()
        return {"opened": True}

    @_safe
    def login_done(self) -> dict[str, Any]:
        """Read the session cookies from the login window and remember them."""
        win = self._login_window
        if win is None:
            raise err("internal", "Сначала откройте окно входа.")
        try:
            cookies = win.get_cookies() or []
        except Exception as exc:
            raise err("internal", "Не удалось прочитать сессию. Убедитесь, что вы вошли.") from exc
        self._dl_cookies = list(cookies or [])
        if not self._dl_cookies:
            raise err("internal", "Сессия пуста. Войдите на сайте и нажмите «Я вошёл».")
        try:
            win.hide()
        except Exception:
            pass
        pending = self._pending_download
        if pending:
            only = self._pending_only
            self._pending_download = None
            self._start_course_download(pending, only)
        return {"cookies": len(self._dl_cookies)}

    def _grab_cookies(self, refresh: bool = False) -> bool:
        """Read the session cookies from the login window.

        `refresh=True` reads them again even when some cookies are already cached: the window gets
        guest cookies the moment it opens, and without a refresh the signed-in cookies set later
        would never be picked up and the automatic download after login would never start.
        """
        if self._dl_cookies and not refresh:
            return True
        win = self._login_window
        if win is None:
            return bool(self._dl_cookies)
        try:
            cookies = win.get_cookies() or []
        except Exception:
            return False
        got = list(cookies or [])
        if got:
            self._dl_cookies = got
        return bool(got)

    def _logged_in(self, url: str | None = None) -> bool:
        """True when the stored cookies really open a course page (not the login page)."""
        if not self._dl_cookies:
            return False
        try:
            opener = downloader.make_opener(self._dl_cookies)
            html = downloader.fetch(opener, url or downloader.DEFAULT_COURSE)
        except Exception:
            return False
        return "/lesson/view/" in html or "module-" in html

    def _watch_login(self) -> None:
        """While the login window is open, wait until the sign-in really finishes, then continue."""
        if self._watching:
            return
        self._watching = True

        def loop() -> None:
            try:
                for _ in range(600):            # ~20 minutes
                    time.sleep(2)
                    pending = self._pending_download
                    if not pending:
                        return
                    # Always re-read: before the sign-in the webview may already hold guest cookies,
                    # and a cached copy would keep the automatic download waiting forever.
                    if self._grab_cookies(refresh=True) and self._logged_in(pending):
                        url, self._pending_download = pending, None
                        only = self._pending_only
                        self._emit("dl_logged")
                        if not self._dl_busy():
                            self._start_course_download(url, only)
                        return
            finally:
                self._watching = False

        threading.Thread(target=loop, daemon=True).start()

    @_safe
    def chat_download(self, course_url: str = "", only_konspekt: bool = True) -> dict[str, Any]:
        """Start downloading a course right away (used by the chat command)."""
        if self._dl_busy():
            raise err("dl_busy")
        url = (course_url or "").strip() or downloader.DEFAULT_COURSE
        if not url.lower().startswith("http"):
            url = downloader.BASE + ("/" + url.lstrip("/") if url else "")
        self._grab_cookies()
        if self._logged_in(url):
            self._start_course_download(url, only_konspekt)
            return {"started": True}
        self._pending_download = url
        self._pending_only = bool(only_konspekt)
        self.open_login()
        self._watch_login()
        return {"need_login": True}

    def _dl_busy(self) -> bool:
        """True while a scan or download thread is still working."""
        return bool(self._dl_thread is not None and self._dl_thread.is_alive())

    def _start_course_download(self, url: str, only_konspekt: bool = True) -> None:
        if self._dl_busy():
            self._emit("dl_error", message=err("dl_busy").message)
            return
        job = {"stop": threading.Event()}
        self._dl_job = job
        th = threading.Thread(target=self._dl_course_worker, args=(url, job, only_konspekt), daemon=True)
        self._dl_thread = th
        th.start()

    def _dl_course_worker(self, url: str, job: dict[str, Any], only_konspekt: bool = True) -> None:
        try:
            opener = downloader.make_opener(self._dl_cookies)
            course = downloader.fetch(opener, url)
            self._dl_course_title = downloader.parse_course_title(course) or "edpro"
            tasks = downloader.collect_course(
                opener, url,
                lambda i, n, title: self._emit("dl_scan", done=i, total=n, lesson=title),
                only_konspekt=only_konspekt, should_stop=job["stop"].is_set,
            )
            self._dl_tasks = tasks
            self._emit("dl_tasks", tasks=[self._dl_task(t) for t in tasks])
            if job["stop"].is_set():
                self._emit("dl_done", done=0, total=len(tasks), folder_id=None, cancelled=True)
                return
        except Exception as exc:
            self._emit("dl_error", message=str(exc))
            return
        self._dl_download_worker(job)

    @_safe
    def dl_scan(self, course_url: str, only_konspekt: bool = True) -> dict[str, Any]:
        """Walk the course and collect its files (background; progress arrives as events)."""
        if self._dl_busy():
            raise err("dl_busy")
        self._grab_cookies()
        if not self._dl_cookies:
            raise err("internal", "Сначала войдите на сайт.")
        url = (course_url or "").strip() or downloader.DEFAULT_COURSE
        if not url.lower().startswith("http"):
            url = downloader.BASE + ("/" + url.lstrip("/") if url else "")
        job = {"stop": threading.Event()}
        self._dl_job = job
        th = threading.Thread(target=self._dl_scan_worker, args=(url, job, only_konspekt), daemon=True)
        self._dl_thread = th
        th.start()
        return {"started": True}

    def _dl_scan_worker(self, url: str, job: dict[str, Any], only_konspekt: bool = True) -> None:
        try:
            opener = downloader.make_opener(self._dl_cookies)
            course = downloader.fetch(opener, url)
            self._dl_course_title = downloader.parse_course_title(course) or "edpro"
            tasks = downloader.collect_course(
                opener, url,
                lambda i, n, title: self._emit("dl_scan", done=i, total=n, lesson=title),
                only_konspekt=only_konspekt, should_stop=job["stop"].is_set,
            )
            self._dl_tasks = tasks
            self._emit("dl_tasks", tasks=[self._dl_task(t) for t in tasks])
            if job["stop"].is_set():
                self._emit("dl_done", done=0, total=len(tasks), folder_id=None, cancelled=True)
        except Exception as exc:
            self._emit("dl_error", message=str(exc))

    @staticmethod
    def _dl_task(t: Any) -> dict[str, Any]:
        return {"url": t.url, "name": t.name, "lesson": t.lesson, "kind": t.kind, "status": t.status,
                "konspekt": bool(getattr(t, "konspekt", False))}

    @_safe
    def dl_start(self) -> dict[str, Any]:
        """Import the found files into a library folder named after the course."""
        if self._dl_busy():
            raise err("dl_busy")
        if not self._dl_tasks:
            raise err("internal", "Сначала найдите файлы кнопкой «Найти файлы».")
        job = {"stop": threading.Event()}
        self._dl_job = job
        th = threading.Thread(target=self._dl_download_worker, args=(job,), daemon=True)
        self._dl_thread = th
        th.start()
        return {"started": True}

    def _dl_folder_id(self, title: str) -> int:
        """A library folder for the course, reused if it already exists."""
        name = (f"edpro · {title}" if title else "edpro").strip()
        for f in self._storage.list_library(None):
            if f["name"] == name:
                return int(f["id"])
        return int(self._storage.create_folder(name)["id"])

    def _dl_download_worker(self, job: dict[str, Any]) -> None:
        try:
            self._run_download(job)
        except Exception as exc:
            self._log.exception("Download worker failed")
            self._emit("dl_error", message=str(exc))

    def _run_download(self, job: dict[str, Any]) -> None:
        opener = downloader.make_opener(self._dl_cookies)
        folder_id = self._dl_folder_id(self._dl_course_title or "edpro")
        tasks = [t for t in self._dl_tasks if t.kind == "file"]
        total = len(tasks)
        # File sizes for the remaining-time estimate (queried up front, in parallel).
        sizes: list[int] = []
        if tasks:
            with ThreadPoolExecutor(max_workers=8) as pool:
                sizes = list(pool.map(lambda t: downloader.content_length(opener, t.url), tasks))
        total_bytes = sum(sizes)
        started = time.time()
        done = 0
        done_bytes = 0
        cancelled = False
        for i, t in enumerate(tasks):
            if job["stop"].is_set():
                cancelled = True
                break
            base = done_bytes
            last = {"t": 0.0}

            def report(b: int, ft: int, base: int = base, i: int = i, t: Any = t) -> None:
                now = time.time()
                if b < ft and now - last["t"] < 0.2:          # at most ~5 events a second
                    return
                last["t"] = now
                self._emit("dl_progress", name=t.name, index=i, count=total, file_done=b,
                           file_total=ft, done_bytes=base + b, total_bytes=total_bytes,
                           elapsed=now - started)

            try:
                ext = os.path.splitext(t.name)[1].lower()
                if ext not in SUPPORTED_IMPORT_EXT:
                    raise err("parse_failed", "Формат файла пока не поддерживается приложением")
                data = downloader.fetch_bytes_stream(opener, t.url, report,
                                                     should_stop=job["stop"].is_set)
                done_bytes = base + len(data)
                self._load(t.name, data, None, folder_id)
                t.status = "done"
            except downloader.DownloadCancelled:
                cancelled = True
                done_bytes = base
                break
            except AppError as exc:
                t.status, t.error = "error", exc.message
                done_bytes = base
            except Exception as exc:
                t.status, t.error = "error", str(exc)
                done_bytes = base
            done += 1
            self._emit("dl_item", url=t.url, name=t.name, status=t.status, path="",
                       done=done, total=total, done_bytes=done_bytes, total_bytes=total_bytes,
                       elapsed=time.time() - started)
        self._emit("dl_done", done=done, total=total, folder_id=folder_id, cancelled=cancelled)

    @_safe
    def dl_cancel(self) -> dict[str, Any]:
        if self._dl_job:
            self._dl_job["stop"].set()
        return {"cancelled": True}

    @_safe
    def pick_folder(self) -> dict[str, Any]:
        """Choose the folder to save downloads into."""
        if self._window is None:
            raise err("internal")
        import webview

        dialog_type = webview.FileDialog.FOLDER if hasattr(webview, "FileDialog") else webview.FOLDER_DIALOG
        chosen = self._window.create_file_dialog(dialog_type)
        if not chosen:
            return {"cancelled": True}
        return {"cancelled": False, "path": str(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)}

