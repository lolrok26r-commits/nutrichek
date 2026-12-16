"""Settings stored in config.json (see paths.app_data_dir)."""
from __future__ import annotations

import json
import os
import threading
from typing import Any

from . import prompts
from .errors import err
from .paths import app_data_dir
from .vault import Vault, default_vault

_DEFAULT_VAULT: Any = object()   # "use the Windows vault when there is one"

DEFAULTS: dict[str, Any] = {
    "api_key": "",
    "base_url": "https://api.zveno.ai/v1",
    # Display label shown in the UI. The exact API model id below is editable in Settings.
    "model_label": "DeepSeek V4.1 Flash",
    "model_id": "deepseek/deepseek-v4.1-flash",
    "theme": "light",
    "scale": 1.0,                # interface zoom: 0.85 .. 1.5
    # Advanced values (config.json only, not shown in the UI):
    "context_chars": 100_000,    # documents up to this size are sent in full
    "retrieval_chars": 36_000,   # larger documents: budget for locally selected chunks
    "request_timeout": 120,
    "explain": True,             # short plain-language explanation under each Да/Нет (switch in Settings)
    "memory_turns": 3,           # how many earlier exchanges the model sees, so follow-ups are understood (0 = none)
    "price_in": 0.0,             # rubles per 1M input tokens (used to record the cost of each call)
    "price_out": 0.0,            # rubles per 1M output tokens
    "whats_new": None,           # {version, notes} saved when an update is installed, shown once after restart
    # Extra keys. One slot today, «service»: its own key, address, model and prices for the small
    # service jobs (naming sessions and files, describing files). Empty address/model mean «same as the main key».
    "extra_keys": [],
    "prompt_session_title": "",  # custom instruction for naming a session ("" = the built-in one)
    "prompt_file_name": "",      # custom instruction for naming a file ("" = the built-in one)
    "name_files": True,          # give files a Russian name (for the person) and an English one (for the model)
    # Reading aloud. The model id lives in the «voice» slot (model_id); without it the system voice is used.
    # The slot's own key and address are used only when the slot is on, otherwise the main key and address speak.
    "tts_voice": "",             # a voice of that model ("" = the model's usual one)
    "tts_price": 0.0,            # rubles per 1M characters of speech (0 = unknown: only characters are counted)
    "tts_confirm": True,         # ask before every paid reading, showing the price
    "tts_daily_limit": 0.0,      # roubles of speech per day, 0 = no limit
    "tts_read_quote": True,      # read the quote after the explanation
}

SLOT_IDS = ("service", "voice")  # the extra key slots the app knows. «voice»: the service that reads answers aloud

# Settings shared by every profile on this computer: access to the service (the key, its address, the model
# and prices) and the look of the window. Everything else belongs to one person and lives in their folder.
SHARED_KEYS = frozenset({"api_key", "api_key_enc", "extra_keys", "base_url", "model_id", "model_label",
                         "price_in", "price_out", "theme", "scale"})


def _blank_slot(slot_id: str) -> dict[str, Any]:
    return {"id": slot_id, "enabled": False, "api_key": "", "base_url": "", "model_id": "",
            "price_in": 0.0, "price_out": 0.0}


def _num(value: Any) -> float:
    try:
        return max(0.0, float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        return 0.0


SCALE_MIN, SCALE_MAX = 0.85, 1.5


class Settings:
    """config.json. With a vault (Windows) the API key is stored encrypted under "api_key_enc".

    With `shared`, the file is split in two: the shared one (`shared`) keeps the service access and the
    window look, the profile's own file keeps everything personal. Loading reads the shared file first,
    so a profile always inherits the common key even when its own file has none.
    """

    def __init__(self, path: str | os.PathLike | None = None, vault: Any = _DEFAULT_VAULT,
                 shared: str | os.PathLike | None = None, only_shared: bool = False):
        self.path = str(path or (app_data_dir() / "config.json"))
        self.shared_path = str(shared) if shared else None
        self.only_shared = only_shared       # a later profile: take only the common keys from the shared file
        self._lock = threading.RLock()
        self._vault: Vault | None = default_vault() if vault is _DEFAULT_VAULT else vault
        self._data: dict[str, Any] = dict(DEFAULTS)
        self._load()

    # ---- persistence -------------------------------------------------
    @staticmethod
    def _read(path: str) -> dict[str, Any]:
        try:
            with open(path, "r", encoding="utf-8") as fh:
                stored = json.load(fh)
        except (OSError, ValueError):
            return {}
        return stored if isinstance(stored, dict) else {}

    def _load(self) -> None:
        migrate = False
        stored: dict[str, Any] = {}
        if self.shared_path and os.path.abspath(self.shared_path) != os.path.abspath(self.path):
            shared = self._read(self.shared_path)
            if self.only_shared:     # the first profile's own preferences must not leak into the new one
                shared = {k: v for k, v in shared.items() if k in SHARED_KEYS}
            stored.update(shared)
        stored.update(self._read(self.path))
        if stored:
            for key, value in stored.items():
                if key in DEFAULTS:
                    self._data[key] = value
            token = stored.get("api_key_enc")
            if token and self._vault:
                # Not decryptable (file copied from another PC or user): behave as "no key".
                self._data["api_key"] = self._vault.unprotect(str(token)) or ""
            elif self._data.get("api_key") and self._vault:
                migrate = True      # an older plain-text key: encrypt it right away
            self._data["extra_keys"] = self._slots_from_disk(stored.get("extra_keys"))
        if migrate:
            try:
                self._save()
            except OSError:
                pass

    def _slots_from_disk(self, raw: Any) -> list[dict[str, Any]]:
        slots: list[dict[str, Any]] = []
        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict) or item.get("id") not in SLOT_IDS:
                continue
            slot = _blank_slot(item["id"])
            slot.update({
                "enabled": bool(item.get("enabled")),
                "base_url": str(item.get("base_url") or "").strip().rstrip("/"),
                "model_id": str(item.get("model_id") or "").strip(),
                "price_in": _num(item.get("price_in")),
                "price_out": _num(item.get("price_out")),
            })
            token = item.get("key_enc")
            if token and self._vault:
                slot["api_key"] = self._vault.unprotect(str(token)) or ""      # not decryptable here: no key
            else:
                slot["api_key"] = str(item.get("api_key") or "")
            slots.append(slot)
        return slots

    def _slots_to_disk(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for slot in self._data.get("extra_keys") or []:
            item = {k: v for k, v in slot.items() if k != "api_key"}
            key = str(slot.get("api_key") or "")
            if key and self._vault:
                try:
                    item["key_enc"] = self._vault.protect(key)
                except Exception:
                    item["api_key"] = key
            elif key:
                item["api_key"] = key
            out.append(item)
        return out

    def _payload(self) -> dict[str, Any]:
        out = {k: v for k, v in self._data.items() if k not in ("api_key", "extra_keys")}
        out["extra_keys"] = self._slots_to_disk()
        key = str(self._data.get("api_key") or "")
        if key and self._vault:
            try:
                out["api_key_enc"] = self._vault.protect(key)
            except Exception:
                out["api_key"] = key    # the vault failed: keep the key rather than lose it
        elif key:
            out["api_key"] = key
        return out

    @staticmethod
    def _write(path: str, payload: dict[str, Any]) -> None:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

    def _save(self) -> None:
        payload = self._payload()
        if not self.shared_path or os.path.abspath(self.shared_path) == os.path.abspath(self.path):
            self._write(self.path, payload)
            return
        self._write(self.shared_path, {k: v for k, v in payload.items() if k in SHARED_KEYS})
        self._write(self.path, {k: v for k, v in payload.items() if k not in SHARED_KEYS})

    # ---- access ------------------------------------------------------
    def get(self, key: str) -> Any:
        with self._lock:
            return self._data.get(key, DEFAULTS.get(key))

    @property
    def api_key(self) -> str:
        return str(self.get("api_key") or "")

    def update(self, values: dict[str, Any]) -> None:
        with self._lock:
            if "base_url" in values:
                url = str(values["base_url"] or "").strip().rstrip("/")
                if not url.lower().startswith(("http://", "https://")):
                    raise err("bad_settings")
                self._data["base_url"] = url
            if "model_id" in values:
                model_id = str(values["model_id"] or "").strip()
                if model_id:
                    if model_id != self._data["model_id"]:
                        self._data["model_label"] = model_id.rsplit("/", 1)[-1] or model_id
                    self._data["model_id"] = model_id
            if "theme" in values and values["theme"] in ("light", "dark"):
                self._data["theme"] = values["theme"]
            if "explain" in values:
                self._data["explain"] = bool(values["explain"])
            if "memory_turns" in values:
                try:
                    turns = int(values["memory_turns"])
                except (TypeError, ValueError):
                    raise err("bad_settings")
                self._data["memory_turns"] = min(6, max(0, turns))
            if "scale" in values:
                try:
                    scale = float(values["scale"])
                except (TypeError, ValueError):
                    raise err("bad_settings")
                self._data["scale"] = round(min(SCALE_MAX, max(SCALE_MIN, scale)), 2)
            key = values.get("api_key")
            if isinstance(key, str) and key.strip():
                self._data["api_key"] = key.strip()
            for pk in ("price_in", "price_out"):
                if pk in values:
                    try:
                        pv = float(values[pk])
                    except (TypeError, ValueError):
                        pv = 0.0
                    self._data[pk] = max(0.0, pv)
            if isinstance(values.get("extra_keys"), list):
                self._update_slots(values["extra_keys"])
            for tk in ("prompt_session_title", "prompt_file_name"):
                if tk in values:
                    self._data[tk] = str(values[tk] or "").strip()[:2000]
            if "name_files" in values:
                self._data["name_files"] = bool(values["name_files"])
            if "tts_voice" in values:
                self._data["tts_voice"] = str(values["tts_voice"] or "").strip()[:120]
            for nk in ("tts_price", "tts_daily_limit"):
                if nk in values:
                    self._data[nk] = min(_num(values[nk]), 10_000_000.0)
            for bk in ("tts_confirm", "tts_read_quote"):
                if bk in values:
                    self._data[bk] = bool(values[bk])
            self._save()

    def _update_slots(self, items: list[Any]) -> None:
        """Apply the slot cards from the settings page. A key is replaced only when a new one is sent."""
        by_id = {s["id"]: s for s in self._data.get("extra_keys") or []}
        for item in items:
            if not isinstance(item, dict) or item.get("id") not in SLOT_IDS:
                continue
            slot = by_id.get(item["id"]) or _blank_slot(item["id"])
            if "base_url" in item:
                url = str(item["base_url"] or "").strip().rstrip("/")
                if url and not url.lower().startswith(("http://", "https://")):
                    raise err("bad_settings")
                slot["base_url"] = url
            if "model_id" in item:
                slot["model_id"] = str(item["model_id"] or "").strip()
            for pk in ("price_in", "price_out"):
                if pk in item:
                    slot[pk] = _num(item[pk])
            if "enabled" in item:
                slot["enabled"] = bool(item["enabled"])
            key = item.get("api_key")
            if isinstance(key, str) and key.strip():
                slot["api_key"] = key.strip()
            elif item.get("clear_key"):
                slot["api_key"] = ""
                slot["enabled"] = False
            by_id[slot["id"]] = slot
        self._data["extra_keys"] = [by_id[i] for i in SLOT_IDS if i in by_id]

    # ---- extra key slots ---------------------------------------------
    def slot(self, slot_id: str) -> dict[str, Any]:
        """A copy of the slot (a blank one if it was never saved). It holds the key: keep it on the Python side."""
        with self._lock:
            for s in self._data.get("extra_keys") or []:
                if s["id"] == slot_id:
                    return dict(s)
        return _blank_slot(slot_id)

    def service_profile(self) -> dict[str, Any]:
        """Key, address, model and prices for the service jobs: the service slot when it is on and has a key,
        otherwise the main ones. `source` says which."""
        with self._lock:
            main = {"api_key": self.api_key, "base_url": self._data["base_url"], "model_id": self._data["model_id"],
                    "price_in": float(self._data.get("price_in") or 0), "price_out": float(self._data.get("price_out") or 0),
                    "source": "main"}
            slot = self.slot("service")
            if slot["enabled"] and slot["api_key"]:
                return {"api_key": slot["api_key"], "base_url": slot["base_url"] or main["base_url"],
                        "model_id": slot["model_id"] or main["model_id"],
                        "price_in": slot["price_in"], "price_out": slot["price_out"], "source": "service"}
            return main

    def voice_profile(self) -> dict[str, Any]:
        """Key, address, model and voice for reading aloud. The «voice» slot brings its own key and address
        when it is switched on; otherwise the main key and address are used. `model_id` is always the slot's."""
        with self._lock:
            slot = self.slot("voice")
            own = bool(slot["enabled"] and slot["api_key"])
            main_url = str(self._data["base_url"])
            return {
                "api_key": slot["api_key"] if own else self.api_key,
                "base_url": (slot["base_url"] or main_url) if own else main_url,
                "model_id": str(slot["model_id"] or ""),
                "voice": str(self._data.get("tts_voice") or ""),
                "source": "voice" if own else "main",
            }

    # ---- UI view (the key is never sent in full) ----------------------
    def public(self) -> dict[str, Any]:
        with self._lock:
            key = self.api_key
            return {
                "base_url": self._data["base_url"],
                "model_id": self._data["model_id"],
                "model_label": self._data["model_label"],
                "theme": self._data["theme"],
                "explain": bool(self._data["explain"]),
                "memory_turns": int(self._data.get("memory_turns", 3)),
                "scale": float(self._data.get("scale") or 1.0),
                "price_in": float(self._data.get("price_in") or 0.0),
                "price_out": float(self._data.get("price_out") or 0.0),
                "key_protected": bool(self._vault),
                "has_key": bool(key),
                "key_mask": mask_key(key),
                "extra_keys": [self._slot_public(i) for i in SLOT_IDS],
                "prompt_session_title": str(self._data.get("prompt_session_title") or ""),
                "prompt_file_name": str(self._data.get("prompt_file_name") or ""),
                "name_files": bool(self._data.get("name_files", True)),
                "tts_voice": str(self._data.get("tts_voice") or ""),
                "tts_model": str(self.slot("voice")["model_id"] or ""),
                "tts_price": float(self._data.get("tts_price") or 0.0),
                "tts_confirm": bool(self._data.get("tts_confirm", True)),
                "tts_daily_limit": float(self._data.get("tts_daily_limit") or 0.0),
                "tts_read_quote": bool(self._data.get("tts_read_quote", True)),
                "tts_ready": bool(self.slot("voice")["model_id"] and self.voice_profile()["api_key"]),
                "prompt_defaults": {"session_title": prompts.DEFAULT_TITLE_INSTRUCTION,
                                    "file_name": prompts.DEFAULT_FILE_NAME_INSTRUCTION},
            }

    def _slot_public(self, slot_id: str) -> dict[str, Any]:
        s = self.slot(slot_id)
        return {"id": slot_id, "enabled": bool(s["enabled"]), "base_url": s["base_url"], "model_id": s["model_id"],
                "price_in": float(s["price_in"]), "price_out": float(s["price_out"]),
                "has_key": bool(s["api_key"]), "key_mask": mask_key(s["api_key"])}


def mask_key(key: str) -> str:
    if not key:
        return ""
    tail = key[-4:] if len(key) > 8 else ""
    return "*" * 16 + tail
