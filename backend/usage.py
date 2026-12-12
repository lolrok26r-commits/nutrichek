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
            d = self._data.get(key) or self._blank()
            d["inn"] += int(prompt or 0)
            d["out"] += int(completion or 0)
            d["total"] += total
            d["rub"] = float(d.get("rub") or 0) + rub
            self._data[key] = d
            self._save()

    @staticmethod
    def _blank() -> dict[str, Any]:
        return {"inn": 0, "out": 0, "unsplit": 0, "total": 0, "rub": 0.0}

    def add_voice(self, chars: int, rub: float, model: str, cached: bool = False) -> None:
        """One piece of speech. A piece made by the service adds its characters and roubles (and a call);
        a piece taken from the disk cache only adds to `hit`, the characters that did not have to be paid for.

        Speech is kept in its own `v` block of the day, apart from the tokens, so the token figures stay as they were.
        """
        chars = max(0, int(chars or 0))
        if chars <= 0:
            return
        with self._lock:
            d = self._data.get(_day()) or self._blank()
            v = d.get("v") or {"chars": 0, "rub": 0.0, "calls": 0, "hit": 0, "models": {}}
            if cached:
                v["hit"] = int(v.get("hit", 0)) + chars
            else:
                v["chars"] = int(v.get("chars", 0)) + chars
                v["rub"] = float(v.get("rub", 0.0)) + max(0.0, float(rub or 0.0))
                v["calls"] = int(v.get("calls", 0)) + 1
                m = v.setdefault("models", {}).setdefault(model or "?", {"chars": 0, "rub": 0.0, "calls": 0})
                m["chars"] += chars
                m["rub"] += max(0.0, float(rub or 0.0))
                m["calls"] += 1
            d["v"] = v
            self._data[_day()] = d
            self._save()

    def voice_today(self) -> float:
        """Roubles of speech spent today (for the daily limit)."""
        with self._lock:
            return float(((self._data.get(_day()) or {}).get("v") or {}).get("rub", 0.0))

    def voice_stats(self, days: int = 14, price_per_m: float = 0.0) -> dict[str, Any]:
        """Speech spending: totals, the last `days` days, a split by model and what the cache saved."""
        import datetime as _dt
        with self._lock:
            data = json.loads(json.dumps(self._data))
        total = {"chars": 0, "rub": 0.0, "calls": 0, "hit": 0}
        models: dict[str, dict[str, Any]] = {}
        for d in data.values():
            v = d.get("v") or {}
            total["chars"] += int(v.get("chars", 0))
            total["rub"] += float(v.get("rub", 0.0))
            total["calls"] += int(v.get("calls", 0))
            total["hit"] += int(v.get("hit", 0))
            for name, mv in (v.get("models") or {}).items():
                m = models.setdefault(name, {"model": name, "chars": 0, "rub": 0.0, "calls": 0})
                m["chars"] += int(mv.get("chars", 0))
                m["rub"] += float(mv.get("rub", 0.0))
                m["calls"] += int(mv.get("calls", 0))
        today = _dt.date.today()
        series = []
        for back in range(days - 1, -1, -1):
            key = (today - _dt.timedelta(days=back)).isoformat()
            v = (data.get(key) or {}).get("v") or {}
            series.append({"date": key, "chars": int(v.get("chars", 0)), "rub": float(v.get("rub", 0.0)),
                           "hit": int(v.get("hit", 0))})
        served = total["chars"] + total["hit"]
        return {
            "total": {**total, "saved_rub": total["hit"] * float(price_per_m or 0) / 1_000_000,
                      "hit_share": round(100 * total["hit"] / served) if served else 0,
                      "per_1k": (total["rub"] / total["chars"] * 1000) if total["chars"] else 0.0},
            "days": series,
            "models": sorted(models.values(), key=lambda m: (-m["rub"], -m["chars"])),
        }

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
