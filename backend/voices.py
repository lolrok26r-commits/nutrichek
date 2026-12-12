"""Voice models the app knows, with their voices and (approximate) prices, so the settings page offers a choice
instead of an empty field.

Prices are in roubles per 1 million characters, taken from the polza.ai catalog on 2026-11-06. They are only a
starting point: the person can edit the price, and the real bill is the service's.

polza.ai insists on a non-empty ``voice`` and expects ElevenLabs **voice ids** (not names), so the lists below
hold exactly what that service accepts. Russian is read well by ElevenLabs (any voice, the language is set to
``ru``) and is worth checking on a MiniMax sample; Microsoft and Deepgram have no Russian voice at all.
"""
from __future__ import annotations

from typing import Any

PRICE_DATE = "2026-11-06"

# ElevenLabs voices: polza.ai wants the id; the label is what the person sees.
_ELEVEN = [
    ("EXAVITQu4vr4xnSDxMaL", "Sarah", "мягкий женский"),
    ("JBFqnCBsd6RMkjVDRZzb", "George", "тёплый мужской"),
    ("Xb7hH8MSUJpSbSDYk0k2", "Alice", "женский, чёткий"),
    ("hpp4J3VqNfWAUOO0d1Us", "Bella", "выразительный женский"),
    ("cgSgspJ2msm6clMCkdW9", "Jessica", "живой женский"),
    ("FGY2WhTYpPnrIDTdsKH5", "Laura", "бодрый женский"),
    ("pFZP5JQG7iQjIQuC4Bku", "Lily", "тёплый женский"),
    ("XrExE9yKIg1WjnnlVkGX", "Matilda", "дружелюбный женский"),
    ("pNInz6obpgDQGcFmaJgB", "Adam", "уверенный мужской"),
    ("nPczCjzI2devNBz1zQrb", "Brian", "глубокий мужской"),
    ("onwK4e9ZLuTAKqWW03F9", "Daniel", "диктор, мужской"),
    ("iP95p4xoKVk53GoZ742B", "Chris", "обычный мужской"),
    ("cjVigY5qzO86Huf0OWal", "Eric", "ровный мужской"),
    ("N2lVS1w4EtoT3dr4eOWO", "Callum", "хрипловатый мужской"),
    ("SOYHLrjzK2X1ezoPC6cr", "Harry", "молодой мужской"),
    ("TX3LPaxmHKxFdv7VOQHJ", "Liam", "молодой мужской"),
    ("bIHbv24MWmeRgasZH58o", "Will", "расслабленный мужской"),
    ("pqHfZKP75CvOlQylNhV4", "Bill", "зрелый мужской"),
    ("CwhRBWXzGAHq8TQ4Fs17", "Roger", "спокойный мужской"),
    ("SAz9YHcvj6GT2YYXdXww", "River", "нейтральный"),
    ("IKne3meq5aSn9XLyUdCD", "Charlie", "непринуждённый мужской"),
]
_OPENAI = [
    ("alloy", "alloy", "нейтральный"), ("echo", "echo", "мужской"), ("fable", "fable", "выразительный"),
    ("onyx", "onyx", "низкий мужской"), ("nova", "nova", "женский, энергичный"),
    ("shimmer", "shimmer", "мягкий женский"),
]
_MS = [
    ("en-US-Harper:MAI-Voice-2", "Harper", "англ. — русского голоса нет"),
    ("es-MX-Valeria:MAI-Voice-2", "Valeria", "исп. — русского голоса нет"),
    ("fr-FR-Soleil:MAI-Voice-2", "Soleil", "фр. — русского голоса нет"),
    ("de-DE-Klaus:MAI-Voice-2", "Klaus", "нем. — русского голоса нет"),
]
_MINIMAX = [
    ("English_expressive_narrator", "Narrator", "нейтральный"),
    ("English_CalmWoman", "Calm woman", "спокойный женский"),
    ("English_radiant_girl", "Radiant girl", "молодой женский"),
    ("English_magnetic_voiced_man", "Magnetic man", "мужской"),
    ("English_Upbeat_Woman", "Upbeat woman", "бодрый женский"),
    ("English_Trustworth_Man", "Trustworthy man", "мужской"),
]
_DEEPGRAM = [
    ("aura-2-thalia-en", "Thalia", "англ. — русского голоса нет"),
    ("aura-2-andromeda-en", "Andromeda", "англ. — русского голоса нет"),
    ("aura-2-apollo-en", "Apollo", "англ. — русского голоса нет"),
    ("aura-2-aurora-en", "Aurora", "англ. — русского голоса нет"),
]


def _voices(pairs: list[tuple[str, str, str]]) -> list[dict[str, str]]:
    return [{"id": i, "name": n, "hint": h} for i, n, h in pairs]


MODELS: list[dict[str, Any]] = [
    {"id": "elevenlabs/eleven-v4", "label": "ElevenLabs v4", "price": 9663.0,
     "note": "Русский язык — да, любой голос (язык ставится автоматически). Самый выразительный.",
     "voices": _voices(_ELEVEN)},
    {"id": "microsoft/mai-voice-2-flash", "label": "Microsoft MAI-Voice-2 Flash", "price": 1812.0,
     "note": "Самая недорогая и быстрая, но русского голоса нет (только англ./исп./фр./нем.).",
     "voices": _voices(_MS)},
    {"id": "microsoft/mai-voice-2", "label": "Microsoft MAI-Voice-2", "price": 2657.0,
     "note": "Для длинной непрерывной озвучки, но русского голоса нет (только англ./исп./фр./нем.).",
     "voices": _voices(_MS)},
    {"id": "deepgram/aura-2", "label": "Deepgram Aura-2", "price": 3624.0,
     "note": "Низкая задержка, но русского голоса нет.",
     "voices": _voices(_DEEPGRAM)},
    {"id": "minimax/speech-2.8-turbo", "label": "MiniMax Speech 2.8 Turbo", "price": 7247.0,
     "note": "Живой голос по средней цене. Русский язык стоит проверить на образце.",
     "voices": _voices(_MINIMAX)},
    {"id": "minimax/speech-2.8-hd", "label": "MiniMax Speech 2.8 HD", "price": 12079.0,
     "note": "Самый естественный голос, но и самый дорогой.",
     "voices": _voices(_MINIMAX)},
    {"id": "elevenlabs/text-to-speech-turbo-2-5", "label": "ElevenLabs Turbo 2.5", "price": None,
     "note": "Русский язык — да. Цену смотрите в каталоге polza.ai.",
     "voices": _voices(_ELEVEN)},
    {"id": "openai/tts-1", "label": "OpenAI TTS-1", "price": None,
     "note": "Есть не у всех сервисов. Цену смотрите в каталоге.",
     "voices": _voices(_OPENAI)},
]


def find(model_id: str) -> dict[str, Any] | None:
    mid = (model_id or "").strip().lower()
    return next((m for m in MODELS if m["id"].lower() == mid), None)


def voices_for(model_id: str) -> list[dict[str, str]]:
    """The voices to offer for a model: its own list, or the family's list for a model not in the catalog."""
    known = find(model_id)
    if known:
        return list(known["voices"])
    mid = (model_id or "").lower()
    if "elevenlabs" in mid:
        return _voices(_ELEVEN)
    if mid.startswith("openai/") or "/tts-" in mid:
        return _voices(_OPENAI)
    if "mai-voice" in mid:
        return _voices(_MS)
    if "minimax" in mid or "speech-2" in mid:
        return _voices(_MINIMAX)
    if "deepgram" in mid or "aura-2" in mid:
        return _voices(_DEEPGRAM)
    return []


def catalog() -> dict[str, Any]:
    return {"models": MODELS, "price_date": PRICE_DATE}
