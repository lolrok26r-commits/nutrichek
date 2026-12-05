"""A small persistent ledger of every model call, grouped by day (tokens in/out).

It is kept apart from the sessions on purpose: deleting a session, or using the model outside a
session (naming a chat, describing files, batch checks), still counts here.
"""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Any


def _day(ts: float | None = None) -> str:
    t = time.localtime(ts if ts is not None else time.time())
    return f"{t.tm_year:04d}-{t.tm_mon:02d}-{t.tm_mday:02d}"


class UsageLedger:
    def __init__(self, path: str) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._data: dict[str, dict[str, int]] = self._load()

    def _load(self) -> dict[str, dict[str, int]]:
        try:
            with open(self._path, encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save(self) -> None:
        try:
            tmp = self._path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False)
            os.replace(tmp, self._path)
        except Exception:
            pass

    def add(self, prompt: int = 0, completion: int = 0, reasoning: int = 0) -> None:
        """One model call: add its tokens to today's bucket."""
        total = int(prompt or 0) + int(completion or 0)
        if total <= 0:
            return
        with self._lock:
            d = self._data.get(_day()) or {"inn": 0, "out": 0, "unsplit": 0, "total": 0}
            d["inn"] += int(prompt or 0)
            d["out"] += int(completion or 0)
            d["total"] += total
            self._data[_day()] = d
            self._save()

    def data(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._data))
