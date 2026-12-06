"""Settings stored in config.json (see paths.app_data_dir)."""
from __future__ import annotations

import json
import os
import threading
from typing import Any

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
}


SCALE_MIN, SCALE_MAX = 0.85, 1.5


class Settings:
    """config.json. With a vault (Windows) the API key is stored encrypted under "api_key_enc"."""

    def __init__(self, path: str | os.PathLike | None = None, vault: Any = _DEFAULT_VAULT):
        self.path = str(path or (app_data_dir() / "config.json"))
        self._lock = threading.RLock()
        self._vault: Vault | None = default_vault() if vault is _DEFAULT_VAULT else vault
        self._data: dict[str, Any] = dict(DEFAULTS)
        self._load()

    # ---- persistence -------------------------------------------------
    def _load(self) -> None:
        migrate = False
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                stored = json.load(fh)
            if isinstance(stored, dict):
                for key, value in stored.items():
                    if key in DEFAULTS:
                        self._data[key] = value
                token = stored.get("api_key_enc")
                if token and self._vault:
                    # Not decryptable (file copied from another PC or user): behave as "no key".
                    self._data["api_key"] = self._vault.unprotect(str(token)) or ""
                elif self._data.get("api_key") and self._vault:
                    migrate = True      # an older plain-text key: encrypt it right away
        except (OSError, ValueError):
            pass
        if migrate:
            try:
                self._save()
            except OSError:
                pass

    def _save(self) -> None:
        out = {k: v for k, v in self._data.items() if k != "api_key"}
        key = str(self._data.get("api_key") or "")
        if key and self._vault:
            try:
                out["api_key_enc"] = self._vault.protect(key)
            except Exception:
                out["api_key"] = key    # the vault failed: keep the key rather than lose it
        elif key:
            out["api_key"] = key
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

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
            self._save()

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
            }


def mask_key(key: str) -> str:
    if not key:
        return ""
    tail = key[-4:] if len(key) > 8 else ""
    return "*" * 16 + tail
