"""Settings stored in config.json (see paths.app_data_dir)."""
from __future__ import annotations

import json
import os
import threading
from typing import Any

from .errors import err
from .paths import app_data_dir

DEFAULTS: dict[str, Any] = {
    "api_key": "",
    "base_url": "https://api.zveno.ai/v1",
    # Display label shown in the UI. The exact API model id below is editable in Settings.
    "model_label": "DeepSeek V4.1 Flash",
    "model_id": "deepseek/deepseek-v4.1-flash",
    "theme": "light",
    # Advanced values (config.json only, not shown in the UI):
    "context_chars": 100_000,    # documents up to this size are sent in full
    "retrieval_chars": 36_000,   # larger documents: budget for locally selected chunks
    "request_timeout": 120,
    "explain": True,             # short plain-language explanation under each Да/Нет (switch in Settings)
}


class Settings:
    def __init__(self, path: str | os.PathLike | None = None):
        self.path = str(path or (app_data_dir() / "config.json"))
        self._lock = threading.RLock()
        self._data: dict[str, Any] = dict(DEFAULTS)
        self._load()

    # ---- persistence -------------------------------------------------
    def _load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                stored = json.load(fh)
            if isinstance(stored, dict):
                for key, value in stored.items():
                    if key in DEFAULTS:
                        self._data[key] = value
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, ensure_ascii=False, indent=2)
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
                    self._data["model_id"] = model_id
            if "theme" in values and values["theme"] in ("light", "dark"):
                self._data["theme"] = values["theme"]
            if "explain" in values:
                self._data["explain"] = bool(values["explain"])
            key = values.get("api_key")
            if isinstance(key, str) and key.strip():
                self._data["api_key"] = key.strip()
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
                "has_key": bool(key),
                "key_mask": mask_key(key),
            }


def mask_key(key: str) -> str:
    if not key:
        return ""
    tail = key[-4:] if len(key) > 8 else ""
    return "*" * 16 + tail
