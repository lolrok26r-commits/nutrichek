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

    def add(self, prompt: int = 0, completion: int = 0, reasoning: int = 0,
            price_in: float = 0.0, price_out: float = 0.0, cost: float | None = None) -> None:
        """One model call: add its tokens and its rouble cost to today's bucket.

        When the service reports the real price of the call (`cost`), that price is used as is; otherwise
        it is computed from the token counts and the prices in effect right now.
        """
        total = int(prompt or 0) + int(completion or 0)
        if total <= 0:
            return
        if cost and float(cost) > 0:
            rub = float(cost)
        else:
            rub = (int(prompt or 0) * float(price_in or 0) + int(completion or 0) * float(price_out or 0)) / 1_000_000
        with self._lock:
            key = _day()
            d = self._data.get(key) or {"inn": 0, "out": 0, "unsplit": 0, "total": 0, "rub": 0.0}
            d["inn"] += int(prompt or 0)
            d["out"] += int(completion or 0)
            d["total"] += total
            d["rub"] = float(d.get("rub") or 0) + rub
            self._data[key] = d
            self._save()

    def data(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._data))

    def stamp(self, price_in: float = 0.0, price_out: float = 0.0) -> None:
        """Give every day that has no rouble figure one, at the given prices. Fills the past once,
        so changing the provider later adds the new spending instead of repricing the old."""
        with self._lock:
            changed = False
            for d in self._data.values():
                if "rub" not in d:
                    d["rub"] = (int(d.get("inn", 0)) * float(price_in or 0)
                                + int(d.get("out", 0)) * float(price_out or 0)) / 1_000_000
                    changed = True
            if changed:
                self._save()
