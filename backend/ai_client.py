"""Thin OpenAI-compatible client (ZvenoAI by default) with friendly Russian errors."""
from __future__ import annotations

import contextlib
import logging
import threading
from typing import Any, Callable
from urllib.parse import urlparse

from .errors import AppError, err
from .settings import Settings

log = logging.getLogger("nutrichek")


def map_api_error(exc: Exception) -> AppError:
    """Translate SDK exceptions to short Russian messages. Works by name, so it is SDK-version proof."""
    if isinstance(exc, AppError):
        return exc
    name = type(exc).__name__
    status = getattr(exc, "status_code", None)
    text = str(exc).lower()
    if name in ("APIConnectionError", "APITimeoutError", "ConnectError", "ReadTimeout", "TimeoutError"):
        return err("network")
    if status in (401, 403) or name in ("AuthenticationError", "PermissionDeniedError"):
        return err("invalid_key")
    if status == 429 or name == "RateLimitError":
        return err("rate_limit")
    if status == 402:
        return err("insufficient_funds")
    if status == 404 or name == "NotFoundError":
        return err("model_not_found")
    if status in (400, 413, 422) and any(
        s in text for s in ("context", "too long", "too large", "maximum", "token", "length")
    ):
        return err("context_too_large")
    if status and status >= 500:
        return err("server")
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return err("network")
    log.warning("Unmapped API error: %s status=%s", name, status)
    return err("server")


class Usage:
    """Token counts collected over the model calls of one answer (thread-safe)."""

    def __init__(self) -> None:
        self.prompt = 0
        self.completion = 0
        self.reasoning = 0
        self._lock = threading.Lock()

    def add(self, prompt: int = 0, completion: int = 0, reasoning: int = 0) -> None:
        with self._lock:
            self.prompt += int(prompt or 0)
            self.completion += int(completion or 0)
            self.reasoning += int(reasoning or 0)

    def as_dict(self) -> dict[str, int]:
        with self._lock:
            return {
                "prompt": self.prompt,
                "completion": self.completion,
                "reasoning": self.reasoning,
                "total": self.prompt + self.completion,
            }


def _read_usage(response: Any) -> tuple[int, int, int]:
    u = getattr(response, "usage", None)
    if u is None:
        return 0, 0, 0
    details = getattr(u, "completion_tokens_details", None)
    reasoning = getattr(details, "reasoning_tokens", 0) if details is not None else 0

    def num(v: Any) -> int:
        return v if isinstance(v, int) and not isinstance(v, bool) else 0

    return num(getattr(u, "prompt_tokens", 0)), num(getattr(u, "completion_tokens", 0)), num(reasoning)


class AiClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._cache: tuple[tuple[str, str], Any] | None = None
        self._no_effort = False  # set when the service rejects the reasoning_effort parameter
        self.on_usage: Any = None  # optional callback(prompt, completion, reasoning) for the global ledger

    def _client(self, api_key: str | None = None, base_url: str | None = None):
        key = api_key if api_key is not None else self.settings.api_key
        url = base_url or self.settings.get("base_url")
        if not key:
            raise err("no_key")
        sig = (key, url)
        if self._cache and self._cache[0] == sig:
            return self._cache[1]
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover
            raise err("internal") from exc
        client = OpenAI(
            api_key=key,
            base_url=url,
            timeout=float(self.settings.get("request_timeout") or 120),
            max_retries=1,
        )
        self._cache = (sig, client)
        return client

    def _native_reasoning(self) -> bool:
        """polza.ai takes a `reasoning: {effort}` object instead of OpenAI's `reasoning_effort`."""
        try:
            host = (urlparse(str(self.settings.get("base_url") or "")).hostname or "").lower()
        except Exception:
            return False
        return host == "polza.ai" or host.endswith(".polza.ai")

    def _create(self, client: Any, kwargs: dict[str, Any]) -> Any:
        try:
            return client.chat.completions.create(**kwargs)
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            if "extra_body" in kwargs and status in (400, 422) and "reasoning" in str(exc).lower():
                log.info("The service does not accept reasoning_effort; continuing without it")
                self._no_effort = True
                kwargs = {k: v for k, v in kwargs.items() if k != "extra_body"}
                try:
                    return client.chat.completions.create(**kwargs)
                except Exception as exc2:
                    raise map_api_error(exc2) from exc2
            raise map_api_error(exc) from exc

    def chat(
        self,
        messages: list[dict[str, str]],
        max_tokens: int = 3000,
        reasoning: bool = False,
        usage: Usage | None = None,
    ) -> str:
        """One model call. `reasoning` asks for deeper thinking (slower, more tokens)."""
        client = self._client()
        kwargs: dict[str, Any] = dict(
            model=self.settings.get("model_id"),
            messages=messages,
            temperature=0,
            max_tokens=max_tokens,
        )
        if not self._no_effort:
            effort = "high" if reasoning else "low"
            if self._native_reasoning():
                kwargs["extra_body"] = {"reasoning": {"effort": effort}}
            else:
                kwargs["extra_body"] = {"reasoning_effort": effort}
        response = self._create(client, kwargs)
        info = _read_usage(response)
        if usage is not None:
            usage.add(*info)
        if self.on_usage is not None:
            try:
                self.on_usage(*info)
            except Exception:
                pass
        choice = response.choices[0]
        text = choice.message.content or ""
        # Reasoning models can spend the whole token budget on thinking and return nothing.
        if not text.strip() and getattr(choice, "finish_reason", None) == "length":
            raise err("truncated")
        return text

    def bound(
        self, reasoning: bool = False, usage: Usage | None = None, gate: Any = None
    ) -> Callable[..., str]:
        """A chat(messages, max_tokens=None) function for the engine, with options baked in.

        `gate` (a semaphore) limits simultaneous model calls across sessions.
        """
        gate = gate if gate is not None else contextlib.nullcontext()

        def chat(messages: list[dict[str, str]], max_tokens: int | None = None) -> str:
            limit = max_tokens or 3000
            if reasoning:
                limit *= 3  # thinking spends tokens before the answer starts
            with gate:
                return self.chat(messages, max_tokens=limit, reasoning=reasoning, usage=usage)

        return chat

    def test_connection(self, api_key: str | None, base_url: str | None, model_id: str | None) -> str:
        client = self._client(api_key or None, base_url or None)
        try:
            client.chat.completions.create(
                model=model_id or self.settings.get("model_id"),
                messages=[{"role": "user", "content": "Reply with one word: ok"}],
                temperature=0,
                max_tokens=16,
            )
        except Exception as exc:
            raise map_api_error(exc) from exc
        return "Соединение работает."
