"""Reading answers aloud: what it will cost, making the sound, remembering it, counting the spending.

`Api` (the bridge to the page) stays thin and calls this service. Everything that touches money lives here:

* `estimate` — the price of reading a text, before anything is bought (pieces already on disk are free);
* `chunk` / `render` — the sound itself, paid once per piece and then served from the disk cache;
* the daily limit is enforced here, not on the page, so no code path can overspend it;
* every paid piece and every cache hit is written to the usage ledger, which feeds the statistics.
"""
from __future__ import annotations

import base64
import logging
import threading
from typing import Any

from . import tts, voices
from .errors import err
from .settings import Settings
from .usage import UsageLedger

log = logging.getLogger("nutrichek")

CHARS_PER_MINUTE = 900           # Russian speech at normal speed, for the «≈ N мин» figure
MAX_PARALLEL = 2                 # requests to the voice service at the same time


class SpeechService:
    def __init__(self, settings: Settings, usage: UsageLedger, cache: tts.SpeechCache) -> None:
        self._settings = settings
        self._usage = usage
        self._cache = cache
        self._slots = threading.BoundedSemaphore(MAX_PARALLEL)
        self._lock = threading.Lock()
        self._pending = 0.0           # roubles of requests in flight: they count against the daily limit at once

    # ------------------------------------------------------------ settings
    def price(self) -> float:
        return max(0.0, float(self._settings.get("tts_price") or 0.0))

    def limit(self) -> float:
        return max(0.0, float(self._settings.get("tts_daily_limit") or 0.0))

    def profile(self, values: dict[str, Any] | None = None) -> dict[str, Any]:
        """The saved voice profile. Values typed on the settings page (`own`, key, address, model, voice) win,
        so «Проверить озвучку» tries what is on the screen before it is saved."""
        profile = self._settings.voice_profile()
        if not values:
            return profile
        slot = self._settings.slot("voice")
        main_url = str(self._settings.get("base_url") or "")
        model = str(values.get("model_id") or "").strip() or profile["model_id"]
        voice = str(values.get("voice") if values.get("voice") is not None else profile["voice"]).strip()
        own = bool(values.get("own", slot["enabled"]))
        if own:
            key = str(values.get("api_key") or "").strip() or slot["api_key"]
            base = str(values.get("base_url") or "").strip().rstrip("/") or slot["base_url"] or main_url
        else:
            key, base = self._settings.api_key, main_url
        if base and not base.lower().startswith(("http://", "https://")):
            raise err("bad_settings")
        return {"api_key": key, "base_url": base, "model_id": model, "voice": voice, "source": "voice" if own else "main"}

    @staticmethod
    def cloud(profile: dict[str, Any]) -> bool:
        return bool(profile["model_id"] and profile["api_key"])

    def _key(self, profile: dict[str, Any], text: str) -> str:
        return tts.SpeechCache.key(profile["model_id"], profile["voice"] or tts.default_voice(profile["model_id"]), text)

    def _cost(self, chars: int) -> float:
        return chars * self.price() / 1_000_000

    # ------------------------------------------------------------ before: what it costs
    def estimate(self, text: str) -> dict[str, Any]:
        """Everything the confirmation window shows. Nothing is bought here."""
        text = str(text or "")
        if len(text) > tts.MAX_TEXT_CHARS:
            raise err("tts_too_long")
        chunks = tts.split_text(text)
        chars = sum(len(c) for c in chunks)
        profile = self.profile()
        base = {"chars": chars, "pieces": len(chunks), "chunks": chunks, "cloud": self.cloud(profile),
                "minutes": round(chars / CHARS_PER_MINUTE, 1), "model": profile["model_id"], "voice": profile["voice"],
                "price": self.price(), "has_price": self.price() > 0, "confirm": bool(self._settings.get("tts_confirm")),
                "limit": self.limit(), "today": self._usage.voice_today()}
        if not base["cloud"]:
            return {**base, "cached_chars": 0, "cached_pieces": 0, "billable_chars": 0, "cost": 0.0, "over_limit": False}
        cached = [c for c in chunks if self._cache.has(self._key(profile, c))]
        cached_chars = sum(len(c) for c in cached)
        cost = self._cost(chars - cached_chars)
        over = base["limit"] > 0 and base["today"] + cost > base["limit"] + 1e-9
        return {**base, "cached_chars": cached_chars, "cached_pieces": len(cached), "billable_chars": chars - cached_chars,
                "cost": cost, "over_limit": over}

    # ------------------------------------------------------------ the sound
    def _piece(self, profile: dict[str, Any], text: str, use_cache: bool = True) -> tuple[bytes, str, float, bool]:
        """One piece of text as sound: (audio, mime, roubles paid, from the cache)."""
        chars = len(text)
        key = self._key(profile, text)
        data = self._cache.get(key) if use_cache else None
        if data is not None:
            self._usage.add_voice(chars, 0.0, profile["model_id"], cached=True)
            return data, tts.sniff_mime(data), 0.0, True
        cost = self._cost(chars)
        limit = self.limit()
        with self._lock:                                   # check and reserve together, so two pieces cannot both slip under the limit
            if limit > 0 and self._usage.voice_today() + self._pending + cost > limit + 1e-9:
                raise err("tts_limit")
            self._pending += cost
        try:
            with self._slots:
                data, mime = tts.synthesize(profile, text)
            self._usage.add_voice(chars, cost, profile["model_id"])
        finally:
            with self._lock:
                self._pending -= cost
        if use_cache:
            self._cache.put(key, data)
        return data, mime, cost, False

    def chunk(self, text: str) -> dict[str, Any]:
        """One piece for the player: {audio: base64, mime, chars, cost, cached}."""
        text = str(text or "").strip()
        if not text:
            raise err("empty_question")
        text = text[: tts.CHUNK_CHARS * 2]
        data, mime, cost, cached = self._piece(self.profile(), text)
        return {"audio": base64.b64encode(data).decode("ascii"), "mime": mime, "chars": len(text),
                "cost": cost, "cached": cached}

    def sample(self, values: dict[str, Any] | None) -> dict[str, Any]:
        """A short sample with the voice settings typed on the page. It is paid like any other piece
        (and counted), but not cached: the person is still choosing."""
        data, mime, cost, _ = self._piece(self.profile(values or {}), tts.SAMPLE_TEXT, use_cache=False)
        return {"audio": base64.b64encode(data).decode("ascii"), "mime": mime, "chars": len(tts.SAMPLE_TEXT), "cost": cost}

    def render(self, text: str) -> tuple[bytes, str, float, int]:
        """The whole text as one file for saving: (audio, extension, roubles paid, characters)."""
        text = str(text or "")
        if len(text) > tts.MAX_TEXT_CHARS:
            raise err("tts_too_long")
        profile = self.profile()
        if not self.cloud(profile):
            raise err("tts_no_model")
        parts, total, chars = [], 0.0, 0
        for piece in tts.split_text(text):
            data, mime, cost, _cached = self._piece(profile, piece)
            parts.append((data, mime))
            total += cost
            chars += len(piece)
        audio, ext = tts.merge_audio(parts)
        return audio, ext, total, chars

    # ------------------------------------------------------------ after: the numbers
    def stats(self) -> dict[str, Any]:
        out = self._usage.voice_stats(14, self.price())
        out["today"] = self._usage.voice_today()
        out["limit"] = self.limit()
        out["price"] = self.price()
        out["model"] = self.profile()["model_id"]
        return out

    def clear_cache(self) -> int:
        return self._cache.clear()

    @staticmethod
    def catalog() -> dict[str, Any]:
        return voices.catalog()
