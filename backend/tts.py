"""Reading answers aloud with a neural voice from an OpenAI-compatible service (POST {base_url}/audio/speech).

The settings page decides which service and model speak. Nothing here talks to the UI: `Api` calls
`split_text` to cut an answer into pieces, then `synthesize` for each piece. Finished pieces are cached
on disk, so listening to the same answer again costs nothing.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import struct
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from .errors import err
from .net import urlopen

log = logging.getLogger("nutrichek")

CHUNK_CHARS = 800            # one request: short enough for the first sound to come quickly
MAX_TEXT_CHARS = 30_000      # one answer, upper bound (a safety net against reading a whole book by mistake)
CACHE_LIMIT = 150 * 1024 * 1024
SAMPLE_TEXT = "Витамин C участвует в синтезе коллагена."
PCM_DEFAULT_RATE = 24_000     # polza.ai answers with header-less 16-bit PCM; 24 kHz is its usual rate
PCM_CHANNELS = 1
PCM_BITS = 16

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|\n+")
_SOFT_BREAK = re.compile(r"(?<=[,;:])\s+")


def default_voice(model_id: str) -> str:
    """The voice to send when the person chose none. polza.ai (and some other services) reject an empty voice,
    so known model families get a valid one; otherwise the field is left out for the service to decide."""
    m = (model_id or "").lower()
    if m.startswith("openai/") or "/tts-" in m:
        return "alloy"
    if "elevenlabs" in m:
        return "JBFqnCBsd6RMkjVDRZzb"           # ElevenLabs «George» — polza.ai expects a voice id, not a name
    if "mai-voice" in m:
        return "en-US-Harper:MAI-Voice-2"        # Microsoft MAI-Voice-2 (it has no Russian voice)
    if "minimax" in m or "speech-2" in m:
        return "English_expressive_narrator"
    if "deepgram" in m or "aura-2" in m:
        return "aura-2-thalia-en"
    if "gemini" in m and "tts" in m:
        return "Kore"
    return ""


def split_text(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Cut a text into pieces of at most `limit` characters, only at the ends of sentences where possible."""
    text = re.sub(r"[ \t\u00a0]+", " ", str(text or "")).strip()
    if not text:
        return []
    text = text[:MAX_TEXT_CHARS]
    pieces: list[str] = []
    for sentence in _SENTENCE_END.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        while len(sentence) > limit:                       # a very long sentence: break at a comma, then at a space
            cut = -1
            for m in _SOFT_BREAK.finditer(sentence[:limit]):
                cut = m.end()
            if cut < limit // 3:
                cut = sentence.rfind(" ", 0, limit)
            if cut < limit // 3:
                cut = limit
            pieces.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if sentence:
            pieces.append(sentence)
    chunks: list[str] = []
    current = ""
    for piece in pieces:                                   # glue short sentences together up to the limit
        if current and len(current) + 1 + len(piece) > limit:
            chunks.append(current)
            current = piece
        else:
            current = f"{current} {piece}".strip()
    if current:
        chunks.append(current)
    return chunks


def sniff_mime(data: bytes, header: str = "") -> str:
    """The audio type by the first bytes (the service's header is a fallback)."""
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return "audio/mpeg"
    if data[:4] == b"RIFF":
        return "audio/wav"
    if data[:4] == b"OggS":
        return "audio/ogg"
    if data[:4] == b"fLaC":
        return "audio/flac"
    if data[4:8] == b"ftyp":
        return "audio/mp4"
    header = (header or "").split(";")[0].strip().lower()
    return header if header.startswith("audio/") else "audio/mpeg"


def _looks_like_audio(data: bytes) -> bool:
    return (data[:3] == b"ID3" or data[:4] in (b"RIFF", b"OggS", b"fLaC") or data[4:8] == b"ftyp"
            or (len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0))


def pcm_rate(duration: float, nbytes: int, channels: int = PCM_CHANNELS, bits: int = PCM_BITS) -> int:
    """The sample rate of header-less PCM, taken from the service's duration (falls back to 24 kHz)."""
    if duration and duration > 0:
        rate = round(nbytes / (duration * channels * (bits // 8)))
        if 8000 <= rate <= 96000:
            return rate
    return PCM_DEFAULT_RATE


def pcm_to_wav(pcm: bytes, rate: int, channels: int = PCM_CHANNELS, bits: int = PCM_BITS) -> bytes:
    """Wrap header-less PCM in a WAV container so a browser can play it."""
    block = channels * (bits // 8)
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE"
            + b"fmt " + struct.pack("<IHHIIHH", 16, 1, channels, rate, rate * block, block, bits)
            + b"data" + struct.pack("<I", len(pcm)) + pcm)


class SpeechCache:
    """Finished audio on disk, keyed by model, voice and text. The oldest files go first when it grows."""

    def __init__(self, folder: str | os.PathLike, limit: int = CACHE_LIMIT):
        self.folder = Path(folder)
        self.limit = limit
        self._lock = threading.Lock()

    @staticmethod
    def key(model: str, voice: str, text: str) -> str:
        return hashlib.sha256(f"{model}\x00{voice}\x00{text}".encode("utf-8")).hexdigest()

    def has(self, key: str) -> bool:
        return (self.folder / (key + ".audio")).is_file()

    def get(self, key: str) -> bytes | None:
        path = self.folder / (key + ".audio")
        try:
            data = path.read_bytes()
            os.utime(path, None)                           # a recently heard piece stays
            return data or None
        except OSError:
            return None

    def put(self, key: str, data: bytes) -> None:
        if not data:
            return
        with self._lock:
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                tmp = self.folder / (key + ".tmp")
                tmp.write_bytes(data)
                os.replace(tmp, self.folder / (key + ".audio"))
                self._trim()
            except OSError:
                log.warning("Could not cache speech audio", exc_info=True)

    def _trim(self) -> None:
        files = []
        total = 0
        for p in self.folder.glob("*.audio"):
            try:
                st = p.stat()
            except OSError:
                continue
            files.append((st.st_mtime, st.st_size, p))
            total += st.st_size
        for _mtime, size, p in sorted(files):
            if total <= self.limit:
                break
            try:
                p.unlink()
                total -= size
            except OSError:
                pass

    def clear(self) -> int:
        n = 0
        for p in self.folder.glob("*.audio"):
            try:
                p.unlink()
                n += 1
            except OSError:
                pass
        return n


def _http_error(code: int, body: str) -> Exception:
    text = (body or "").lower()
    if code in (401, 403):
        return err("invalid_key")
    if code == 402:
        return err("insufficient_funds")
    if code == 429:
        return err("rate_limit")
    if code == 404:
        return err("tts_not_found")
    if code in (400, 413, 415, 422):
        if "voice" in text:
            return err("tts_bad_voice")
        return err("tts_bad_request")
    if code >= 500:
        return err("server")
    return err("tts_bad_request")


def _audio_from_json(raw: bytes) -> tuple[bytes, str, float] | None:
    """Some services wrap the sound in JSON as base64. polza.ai answers like
    {"audio": "<base64 16-bit PCM>", "contentType": "audio/pcm", "duration": 1.8}.
    Returns (audio, content_type, duration) or None."""
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    ctype = str(obj.get("contentType") or obj.get("content_type") or "").lower()
    try:
        duration = float(obj.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    for key in ("audio", "audio_base64", "b64_json", "data"):
        val = obj.get(key)
        if isinstance(val, str) and len(val) > 100:
            try:
                data = base64.b64decode(val, validate=False)
            except ValueError:
                continue
            if data:
                return data, ctype, duration
    return None


def synthesize(profile: dict[str, Any], text: str, timeout: float = 90,
               opener: Callable[..., Any] | None = None) -> tuple[bytes, str]:
    """One piece of text into sound. `profile` = {api_key, base_url, model_id, voice}. Returns (audio, mime)."""
    key = str(profile.get("api_key") or "")
    base = str(profile.get("base_url") or "").rstrip("/")
    model = str(profile.get("model_id") or "").strip()
    if not key:
        raise err("no_key")
    if not model:
        raise err("tts_no_model")
    voice = str(profile.get("voice") or "").strip() or default_voice(model)
    body: dict[str, Any] = {"model": model, "input": text}
    if voice:
        body["voice"] = voice
    if "elevenlabs" in model.lower():
        body["language_code"] = "ru"                       # read Russian, whatever the voice's native language
    req = urllib.request.Request(
        base + "/audio/speech",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                 "Accept": "audio/*, application/json"},
        method="POST",
    )
    try:
        resp = (opener or urlopen)(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8", "replace")[:500]
        except Exception:
            detail = ""
        log.warning("TTS HTTP %s: %s", exc.code, detail)
        raise _http_error(exc.code, detail) from exc
    except Exception as exc:
        log.warning("TTS request failed: %s", exc)
        raise err("network") from exc
    try:
        with resp:
            data = resp.read()
            header = resp.headers.get("Content-Type", "") if getattr(resp, "headers", None) else ""
    except Exception as exc:
        raise err("network") from exc
    if not data:
        raise err("tts_empty")
    if not _looks_like_audio(data):
        wrapped = _audio_from_json(data)
        if wrapped is None:
            log.warning("TTS answer is not audio: %r", data[:200])
            raise err("tts_empty")
        data, _ctype, duration = wrapped
        if not _looks_like_audio(data):
            # Header-less PCM (polza.ai answers like this): wrap it in a WAV so it can be played.
            rate = pcm_rate(duration, len(data))
            log.info("Wrapping %d bytes of header-less PCM as WAV at %d Hz", len(data), rate)
            data = pcm_to_wav(data, rate)
    return data, sniff_mime(data, header)


def _strip_id3(data: bytes) -> bytes:
    """Remove a leading ID3v2 tag (it is only wanted once, at the start of a joined file)."""
    if data[:3] == b"ID3" and len(data) >= 10:
        size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        return data[10 + size:]
    return data


def merge_audio(parts: list[tuple[bytes, str]]) -> tuple[bytes, str]:
    """Join the pieces of one answer into a single file. Returns (audio, extension).

    MP3 pieces are simply laid one after another (players handle that); WAV pieces are joined properly.
    Other formats cannot be joined safely, so a single piece is returned as it is and several are refused.
    """
    if not parts:
        raise err("tts_empty")
    mimes = {m for _d, m in parts}
    if len(parts) == 1:
        data, mime = parts[0]
        return data, {"audio/mpeg": "mp3", "audio/wav": "wav", "audio/ogg": "ogg", "audio/flac": "flac", "audio/mp4": "m4a"}.get(mime, "mp3")
    if mimes == {"audio/mpeg"}:
        return parts[0][0] + b"".join(_strip_id3(d) for d, _m in parts[1:]), "mp3"
    if mimes == {"audio/wav"}:
        import io
        import wave
        out = io.BytesIO()
        try:
            with wave.open(out, "wb") as dst:
                for i, (d, _m) in enumerate(parts):
                    with wave.open(io.BytesIO(d), "rb") as src:
                        if i == 0:
                            dst.setparams(src.getparams())
                        dst.writeframes(src.readframes(src.getnframes()))
        except (wave.Error, EOFError):
            raise err("tts_merge") from None
        return out.getvalue(), "wav"
    raise err("tts_merge")
