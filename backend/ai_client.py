"""Thin OpenAI-compatible client (ZvenoAI by default) with friendly Russian errors."""
from __future__ import annotations

import contextlib
import json
import logging
import threading
import urllib.request
from typing import Any, Callable
from urllib.parse import urlparse

from .errors import AppError, err
from .net import ssl_context, urlopen
from .settings import Settings

log = logging.getLogger("nutrichek")

# Known OpenAI-compatible services: a key prefix that is unique is trusted right away; the rest are
# probed in parallel (the endpoint must exist and accept the key).
_PROVIDERS: list[tuple[str, str, str]] = [
    ("polza.ai", "pza_", "https://polza.ai/api/v1"),
    ("OpenRouter", "sk-or-", "https://openrouter.ai/api/v1"),
    ("Groq", "gsk_", "https://api.groq.com/openai/v1"),
    ("xAI", "xai-", "https://api.x.ai/v1"),
    ("ZvenoAI", "", "https://api.zveno.ai/v1"),
    ("OpenAI", "", "https://api.openai.com/v1"),
    ("OpenRouter", "", "https://openrouter.ai/api/v1"),
    ("DeepSeek", "", "https://api.deepseek.com/v1"),
    ("Groq", "", "https://api.groq.com/openai/v1"),
    ("Mistral", "", "https://api.mistral.ai/v1"),
    ("Together", "", "https://api.together.xyz/v1"),
    ("xAI", "", "https://api.x.ai/v1"),
    ("polza.ai", "", "https://polza.ai/api/v1"),
]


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
        self.cost = 0.0        # roubles, when the service reports the real price of the call
        self._lock = threading.Lock()

    def add(self, prompt: int = 0, completion: int = 0, reasoning: int = 0, cost: float = 0.0) -> None:
        with self._lock:
            self.prompt += int(prompt or 0)
            self.completion += int(completion or 0)
            self.reasoning += int(reasoning or 0)
            self.cost += float(cost or 0.0)

    def as_dict(self) -> dict[str, int | float]:
        with self._lock:
            return {
                "prompt": self.prompt,
                "completion": self.completion,
                "reasoning": self.reasoning,
                "total": self.prompt + self.completion,
                "cost": round(self.cost, 8),          # the service's own price, when it gave one
            }


def _read_usage(response: Any) -> tuple[int, int, int, float]:
    """(prompt, completion, reasoning, cost). The cost is only what the service itself reported."""
    u = getattr(response, "usage", None)
    if u is None:
        return 0, 0, 0, 0.0
    details = getattr(u, "completion_tokens_details", None)
    reasoning = getattr(details, "reasoning_tokens", 0) if details is not None else 0

    def num(v: Any) -> int:
        return v if isinstance(v, int) and not isinstance(v, bool) else 0

    def money(v: Any) -> float:                       # polza.ai reports the real rouble price of a call
        try:
            f = float(v)
        except (TypeError, ValueError):
            return 0.0
        return f if f > 0 else 0.0

    return (num(getattr(u, "prompt_tokens", 0)), num(getattr(u, "completion_tokens", 0)),
            num(reasoning), money(getattr(u, "cost_rub", 0.0)))


class AiClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._cache: dict[tuple[str, str], Any] = {}      # one ready client per (key, address): the main key and the service key
        self._no_effort = False  # set when the main service rejects the reasoning_effort parameter
        self._no_effort_hosts: set[str] = set()           # the same for the hosts of other keys
        # optional callback(prompt, completion, reasoning, cost) for the global ledger; calls made with another
        # key's profile also pass price_in= and price_out= (that key's own prices)
        self.on_usage: Any = None

    def _client(self, api_key: str | None = None, base_url: str | None = None):
        key = api_key if api_key is not None else self.settings.api_key
        url = base_url or self.settings.get("base_url")
        if not key:
            raise err("no_key")
        sig = (key, url)
        if sig in self._cache:
            return self._cache[sig]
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
        self._cache[sig] = client
        while len(self._cache) > 4:
            self._cache.pop(next(iter(self._cache)))
        return client

    def _native_reasoning(self, base_url: str | None = None) -> bool:
        """polza.ai takes a `reasoning: {effort}` object instead of OpenAI's `reasoning_effort`."""
        try:
            host = (urlparse(str(base_url or self.settings.get("base_url") or "")).hostname or "").lower()
        except Exception:
            return False
        return host == "polza.ai" or host.endswith(".polza.ai")

    def _create(self, client: Any, kwargs: dict[str, Any], host: str | None = None) -> Any:
        try:
            return client.chat.completions.create(**kwargs)
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            if "extra_body" in kwargs and status in (400, 422) and "reasoning" in str(exc).lower():
                log.info("The service does not accept reasoning_effort; continuing without it")
                if host is None:
                    self._no_effort = True
                else:
                    self._no_effort_hosts.add(host)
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
        reasoning: bool | None = False,
        usage: Usage | None = None,
        profile: dict[str, Any] | None = None,
    ) -> str:
        """One model call. `reasoning` asks for deeper thinking (slower, more tokens).

        `reasoning=None` turns thinking off where the service supports it (polza.ai takes
        `reasoning: {effort: none}`) and sends no hint elsewhere: the small service jobs (a session title,
        a file name, a description) need only a few dozen tokens, and a reasoning model would otherwise
        spend the whole budget thinking and return nothing.

        `profile` ({api_key, base_url, model_id, price_in, price_out}) sends the call with another key,
        service and model than the main ones (the service key); without it the main settings are used."""
        p = profile or {}
        base = str(p.get("base_url") or self.settings.get("base_url") or "")
        client = self._client(p.get("api_key"), p.get("base_url"))
        kwargs: dict[str, Any] = dict(
            model=p.get("model_id") or self.settings.get("model_id"),
            messages=messages,
            temperature=0,
            max_tokens=max_tokens,
        )
        host = (urlparse(base).hostname or "").lower() if profile else None
        rejected = (host in self._no_effort_hosts) if profile else self._no_effort
        if reasoning is None:
            # Small service job: ask polza.ai to switch thinking off; other services get no hint at all.
            if self._native_reasoning(base):
                kwargs["extra_body"] = {"reasoning": {"effort": "none"}}
        elif not rejected:
            effort = "high" if reasoning else "low"
            if self._native_reasoning(base):
                kwargs["extra_body"] = {"reasoning": {"effort": effort}}
            else:
                kwargs["extra_body"] = {"reasoning_effort": effort}
        response = self._create(client, kwargs, host)
        info = _read_usage(response)
        if usage is not None:
            usage.add(*info)
        if self.on_usage is not None:
            try:
                if profile:
                    self.on_usage(*info, price_in=p.get("price_in"), price_out=p.get("price_out"))
                else:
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
        self, reasoning: bool | None = False, usage: Usage | None = None, gate: Any = None,
        profile: dict[str, Any] | None = None,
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
                return self.chat(messages, max_tokens=limit, reasoning=reasoning, usage=usage, profile=profile)

        return chat

    @staticmethod
    def _probe_provider(base: str, key: str) -> bool:
        """True when `base` is an OpenAI-compatible service that accepts `key`."""
        headers = {"Authorization": "Bearer " + key, "User-Agent": "NutriChek", "Accept": "application/json"}
        try:                                            # 1) the endpoint must exist and answer
            with urllib.request.urlopen(urllib.request.Request(base + "/models", headers=headers),
                                        timeout=8, context=ssl_context()) as resp:
                if resp.status != 200:
                    return False
        except urllib.error.HTTPError:
            return False                                # 401 (wrong key) or 404 (not this service)
        except Exception:
            return False
        try:                                            # 2) the key must be accepted (some model lists are public)
            payload = json.dumps({"model": "nutrichek-probe", "max_tokens": 1,
                                  "messages": [{"role": "user", "content": "hi"}]}).encode("utf-8")
            h = dict(headers, **{"Content-Type": "application/json"})
            with urllib.request.urlopen(urllib.request.Request(base + "/chat/completions", data=payload,
                                                               method="POST", headers=h),
                                        timeout=8, context=ssl_context()):
                return True
        except urllib.error.HTTPError as exc:
            return exc.code not in (401, 403)           # model may be unknown; that still means the key works
        except Exception:
            return False

    def detect_base_url(self, api_key: str) -> dict[str, Any]:
        """Find the service by the API key: a unique prefix decides right away, otherwise probe in parallel."""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        key = (api_key or "").strip()
        if not key:
            raise err("no_key")
        for name, prefix, base in _PROVIDERS:
            if prefix and key.startswith(prefix):
                return {"base_url": base, "provider": name}
        seen: set[str] = set()
        cands: list[tuple[str, str]] = []
        for name, _prefix, base in _PROVIDERS:
            if base not in seen:
                seen.add(base)
                cands.append((name, base))
        with ThreadPoolExecutor(max_workers=len(cands)) as pool:
            futures = {pool.submit(self._probe_provider, base, key): (name, base) for name, base in cands}
            for fut in as_completed(futures):
                try:
                    ok = fut.result()
                except Exception:
                    ok = False
                if ok:
                    name, base = futures[fut]
                    for f in futures:
                        f.cancel()
                    return {"base_url": base, "provider": name}
        raise err("provider_unknown")

    def model_prices(self, api_key: str | None = None, base_url: str | None = None,
                     model_id: str | None = None) -> dict[str, Any]:
        """Per-million prices of the configured model, taken from the provider's catalogue (polza.ai and alike)."""
        base = str(base_url or self.settings.get("base_url") or "").rstrip("/")
        key = (api_key if api_key is not None else self.settings.api_key)
        model = str(model_id or self.settings.get("model_id") or "")
        if not base:
            raise err("bad_settings")
        if not key:
            raise err("no_key")
        req = urllib.request.Request(base + "/models", headers={
            "Authorization": "Bearer " + key, "User-Agent": "NutriChek", "Accept": "application/json",
        })
        try:
            with urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise map_api_error(exc) from exc
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise err("no_prices")
        found = next((m for m in items if str(m.get("id")) == model), None)
        if not found:
            raise err("model_not_found")

        def num(*vals: Any) -> float | None:
            for v in vals:
                try:
                    return float(str(v).replace(",", "."))
                except (TypeError, ValueError):
                    continue
            return None

        def per_million(pr: dict[str, Any], million: tuple, per_1k: tuple, per_token: tuple) -> float | None:
            v = num(*[pr.get(k) for k in million])          # already rubles per 1M (polza)
            if v is not None:
                return v
            v = num(*[pr.get(k) for k in per_1k])           # rubles per 1000 (zveno)
            if v is not None:
                return v * 1000.0
            v = num(*[pr.get(k) for k in per_token])        # rubles per single token
            if v is not None:
                return v * 1_000_000.0
            return None

        pr = (found.get("top_provider") or {}).get("pricing") or found.get("pricing") or {}
        price_in = per_million(pr, ("prompt_per_million", "input_per_million"),
                               ("price_in_per_1k", "input_per_1k"),
                               ("prompt", "input", "prompt_price", "input_price"))
        price_out = per_million(pr, ("completion_per_million", "output_per_million"),
                                ("price_out_per_1k", "output_per_1k"),
                                ("completion", "output", "completion_price", "output_price"))
        if price_in is None and price_out is None:
            raise err("no_prices")
        return {
            "in": price_in or 0.0,
            "out": price_out or 0.0,
            "currency": str(pr.get("currency") or "RUB").upper(),
            "model": model,
        }

    def balance(self, api_key: str | None = None, base_url: str | None = None) -> dict[str, Any] | None:
        """The account balance and the key limit, when the service exposes them (polza.ai, OpenRouter).

        Returns None when the service has no such endpoint, so the UI simply hides the chip.
        """
        base = str(base_url or self.settings.get("base_url") or "").rstrip("/")
        key = (api_key if api_key is not None else self.settings.api_key)
        if not base or not key:
            return None
        host = (urlparse(base).hostname or "").lower()

        def get(path: str) -> Any:
            req = urllib.request.Request(base + path, headers={
                "Authorization": "Bearer " + key, "User-Agent": "NutriChek", "Accept": "application/json",
            })
            with urlopen(req, timeout=15, attempts=2) as resp:
                return json.loads(resp.read().decode("utf-8"))

        def num(*vals: Any) -> float | None:
            for v in vals:
                try:
                    return float(str(v).replace(",", "."))
                except (TypeError, ValueError):
                    continue
            return None

        try:
            if host == "polza.ai" or host.endswith(".polza.ai"):
                d = get("/balance") or {}
                available = num(d.get("available"), d.get("amount"))
                if available is None:
                    return None
                out: dict[str, Any] = {"available": available, "currency": "RUB", "spent": num(d.get("spentAmount"))}
                try:                                        # the key may carry a monthly limit
                    k = get("/key") or {}
                    out["limit"] = num(k.get("limit"))
                    out["limit_remaining"] = num(k.get("limit_remaining"))
                    out["limit_reset"] = str(k.get("limit_reset") or "")
                except Exception:
                    pass
                return out
            if host == "openrouter.ai" or host.endswith(".openrouter.ai"):
                d = (get("/credits") or {}).get("data") or {}
                total, used = num(d.get("total_credits")), num(d.get("total_usage"))
                if total is None:
                    return None
                out = {"available": max(0.0, total - (used or 0.0)), "currency": "USD", "spent": used}
                try:
                    k = (get("/key") or {}).get("data") or {}
                    out["limit"] = num(k.get("limit"))
                    out["limit_remaining"] = num(k.get("limit_remaining"))
                except Exception:
                    pass
                return out
        except Exception:
            return None
        return None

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

