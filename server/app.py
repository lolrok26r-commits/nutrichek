"""The sync server: accounts with e-mail confirmation, sign-in by token, password reset.

A plain WSGI application with no third-party dependencies: `python -m server.run` starts it behind
`wsgiref`, and any production WSGI server (gunicorn, waitress) can run `server.app:create_app()`.

Endpoints (all JSON):
    POST /api/register        {email, password, name?}      -> asks for a code
    POST /api/verify          {email, code}                 -> {token, user}
    POST /api/login           {email, password}             -> {token, user} | need_verify
    POST /api/resend          {email}                       -> a new code to the same address
    POST /api/reset/request   {email}                       -> a reset code
    POST /api/reset/confirm   {email, code, password}       -> {token, user}
    GET  /api/me              Authorization: Bearer <token> -> {user}
    POST /api/logout                                        -> revokes the token
    GET  /health
"""
from __future__ import annotations

import json
import logging
import re
import sys
from typing import Any, Callable
from urllib.parse import parse_qs

from . import security
from .config import Config
from .mailer import Mailer
from .store import Store

log = logging.getLogger("nutrichek.server")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
MIN_PASSWORD = 8
MAX_BODY = 64 * 1024

StartResponse = Callable[[str, list[tuple[str, str]]], Any]


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message or code)
        self.status = status
        self.code = code
        self.message = message or code
        self.details = details or {}


def _json(data: Any, status: int = 200) -> tuple[int, dict[str, str], bytes]:
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return status, {"Content-Type": "application/json; charset=utf-8"}, body


def _email(value: Any) -> str:
    email = str(value or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise ApiError(400, "invalid_email", "Проверьте адрес почты.")
    return email


def _password(value: Any) -> str:
    password = str(value or "")
    if len(password) < MIN_PASSWORD:
        raise ApiError(400, "weak_password", "Пароль слишком короткий: нужно не меньше 8 символов.")
    return password


def _code(value: Any) -> str:
    code = str(value or "").strip()
    if not re.fullmatch(r"\d{6}", code):
        raise ApiError(400, "bad_code", "Код состоит из шести цифр.")
    return code


class App:
    def __init__(self, config: Config | None = None, store: Store | None = None, mailer: Mailer | None = None):
        self.config = config or Config()
        self.store = store or Store(self.config.db_path, code_ttl=self.config.code_ttl,
                                    token_ttl=self.config.token_ttl, max_attempts=self.config.max_attempts,
                                    rate_window=self.config.rate_window, rate_max=self.config.rate_max)
        self.mailer = mailer or Mailer(self.config)
        self.routes: list[tuple[str, re.Pattern, Callable[..., Any]]] = [
            ("GET", re.compile(r"^/health$"), self.health),
            ("POST", re.compile(r"^/api/register$"), self.register),
            ("POST", re.compile(r"^/api/verify$"), self.verify),
            ("POST", re.compile(r"^/api/login$"), self.login),
            ("POST", re.compile(r"^/api/resend$"), self.resend),
            ("POST", re.compile(r"^/api/reset/request$"), self.reset_request),
            ("POST", re.compile(r"^/api/reset/confirm$"), self.reset_confirm),
            ("GET", re.compile(r"^/api/me$"), self.me),
            ("POST", re.compile(r"^/api/logout$"), self.logout),
        ]

    # ---- WSGI ---------------------------------------------------------
    def __call__(self, environ: dict[str, Any], start_response: StartResponse):
        method = str(environ.get("REQUEST_METHOD", "GET")).upper()
        path = str(environ.get("PATH_INFO", "/"))
        try:
            handler = None
            for route_method, pattern, fn in self.routes:
                if route_method == method and pattern.match(path):
                    handler = fn
                    break
            if handler is None:
                raise ApiError(404, "not_found", "Нет такого адреса.")
            body = self._body(environ)
            status, headers, payload = handler(environ, body)
        except ApiError as exc:
            status, headers, payload = _json({"ok": False, "code": exc.code, "message": exc.message,
                                              "details": exc.details}, exc.status)
        except Exception:
            log.exception("unhandled error on %s %s", method, path)
            status, headers, payload = _json({"ok": False, "code": "internal",
                                              "message": "Ошибка на сервере. Повторите позже."}, 500)
        headers = list(headers.items()) + [("Content-Length", str(len(payload))),
                                           ("Cache-Control", "no-store"),
                                           ("X-Content-Type-Options", "nosniff")]
        start_response(f"{status} {_reason(status)}", headers)
        return [payload]

    @staticmethod
    def _body(environ: dict[str, Any]) -> dict[str, Any]:
        if str(environ.get("REQUEST_METHOD", "")).upper() == "GET":
            return {k: v[0] for k, v in parse_qs(str(environ.get("QUERY_STRING", ""))).items()}
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY:
            raise ApiError(413, "too_large", "Слишком большой запрос.")
        raw = environ["wsgi.input"].read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "bad_json", "Не удалось прочитать запрос.")
        if not isinstance(data, dict):
            raise ApiError(400, "bad_json", "Не удалось прочитать запрос.")
        return data

    def _ip(self, environ: dict[str, Any]) -> str:
        return str(environ.get("REMOTE_ADDR") or "0.0.0.0")

    def _limit(self, environ: dict[str, Any], action: str, email: str = "") -> None:
        if not self.store.allow(f"ip:{self._ip(environ)}:{action}"):
            raise ApiError(429, "rate_limit", "Слишком много попыток. Подождите несколько минут.")
        if email and not self.store.allow(f"email:{email}:{action}"):
            raise ApiError(429, "rate_limit", "Слишком много попыток для этой почты. Подождите несколько минут.")

    def _auth(self, environ: dict[str, Any]) -> dict[str, Any]:
        header = str(environ.get("HTTP_AUTHORIZATION") or "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        user = self.store.user_by_token(token) if token else None
        if not user:
            raise ApiError(401, "unauthorized", "Нужно войти в профиль.")
        return user

    # ---- endpoints ----------------------------------------------------
    def health(self, environ, body):
        return _json({"ok": True, "service": "nutrichek-sync", "mail": "smtp" if self.config.real_mail else "dev"})

    def register(self, environ, body):
        email = _email(body.get("email"))
        password = _password(body.get("password"))
        name = str(body.get("name") or "").strip()[:200]
        self._limit(environ, "register", email)
        user = self.store.user_by_email(email)
        if user and user.get("verified_at"):
            raise ApiError(409, "email_taken", "Профиль с такой почтой уже есть. Войдите в него.")
        if user:                                   # registered but never confirmed: let them start over
            self.store.set_password(user["id"], password)
            if name:
                self.store.set_name(user["id"], name)
        else:
            user = self.store.create_user(email, password, name)
        code = self.store.issue_code(user["id"], "verify")
        self._send(email, code, "verify")
        return _json({"ok": True, "need_code": True, "email": email})

    def verify(self, environ, body):
        email = _email(body.get("email"))
        code = _code(body.get("code"))
        self._limit(environ, "verify", email)
        user = self.store.user_by_email(email)
        if not user:
            raise ApiError(400, "bad_code", "Код не подошёл. Проверьте письмо или запросите новый.")
        result = self.store.consume_code(user["id"], "verify", code)
        if result != "ok":
            raise ApiError(400, _code_error(result), _code_message(result))
        self.store.mark_verified(user["id"])
        token = self.store.issue_token(user["id"])
        return _json({"ok": True, "token": token, "user": self.store.public_user(self.store.user_by_id(user["id"]))})

    def login(self, environ, body):
        email = _email(body.get("email"))
        password = str(body.get("password") or "")
        self._limit(environ, "login", email)
        user = self.store.user_by_email(email)
        if not user or not security.check_password(password, user["salt"], user["hash"]):
            raise ApiError(401, "bad_credentials", "Неверная почта или пароль.")
        if not user.get("verified_at"):
            code = self.store.issue_code(user["id"], "verify")
            self._send(email, code, "verify")
            raise ApiError(403, "need_verify", "Почта ещё не подтверждена. Код отправлен на неё.")
        self.store.reset_rate(f"email:{email}:login")
        token = self.store.issue_token(user["id"])
        return _json({"ok": True, "token": token, "user": self.store.public_user(user)})

    def resend(self, environ, body):
        email = _email(body.get("email"))
        self._limit(environ, "resend", email)
        user = self.store.user_by_email(email)
        if user and not user.get("verified_at"):
            code = self.store.issue_code(user["id"], "verify")
            self._send(email, code, "verify")
        return _json({"ok": True, "need_code": True})     # the same answer for any address

    def reset_request(self, environ, body):
        email = _email(body.get("email"))
        self._limit(environ, "reset", email)
        user = self.store.user_by_email(email)
        if user:
            code = self.store.issue_code(user["id"], "reset")
            self._send(email, code, "reset")
        return _json({"ok": True, "need_code": True})     # no hint whether the address exists

    def reset_confirm(self, environ, body):
        email = _email(body.get("email"))
        code = _code(body.get("code"))
        password = _password(body.get("password"))
        self._limit(environ, "reset_confirm", email)
        user = self.store.user_by_email(email)
        if not user:
            raise ApiError(400, "bad_code", "Код не подошёл. Запросите новый.")
        result = self.store.consume_code(user["id"], "reset", code)
        if result != "ok":
            raise ApiError(400, _code_error(result), _code_message(result))
        self.store.set_password(user["id"], password)
        self.store.mark_verified(user["id"])            # the address is proven by the letter
        self.store.reset_rate(f"email:{email}:login")
        token = self.store.issue_token(user["id"])
        return _json({"ok": True, "token": token, "user": self.store.public_user(self.store.user_by_id(user["id"]))})

    def me(self, environ, body):
        user = self._auth(environ)
        return _json({"ok": True, "user": self.store.public_user(user)})

    def logout(self, environ, body):
        header = str(environ.get("HTTP_AUTHORIZATION") or "")
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        if token:
            self.store.revoke_token(token)
        return _json({"ok": True})

    # ---- helpers ------------------------------------------------------
    def _send(self, email: str, code: str, purpose: str) -> None:
        try:
            self.mailer.send_code(email, code, purpose)
        except Exception:
            log.exception("could not send a %s code to %s", purpose, email)
            raise ApiError(502, "mail_failed", "Не удалось отправить письмо. Проверьте настройки почты сервера.")

    def close(self) -> None:
        self.store.close()


def _code_error(result: str) -> str:
    return {"expired": "code_expired", "too_many": "too_many_attempts"}.get(result, "bad_code")


def _code_message(result: str) -> str:
    return {"expired": "Код устарел. Запросите новый.",
            "too_many": "Слишком много неверных попыток. Запросите новый код."}.get(
        result, "Код не подошёл. Проверьте письмо.")


def _reason(status: int) -> str:
    return {200: "OK", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found",
            409: "Conflict", 413: "Payload Too Large", 429: "Too Many Requests",
            500: "Internal Server Error", 502: "Bad Gateway"}.get(status, "OK")


def create_app(config: Config | None = None) -> App:
    return App(config or Config())


def main() -> int:
    from wsgiref.simple_server import make_server

    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(message)s")
    config = Config()
    app = create_app(config)
    host = __import__("os").environ.get("NUTRICHEK_SERVER_HOST", "127.0.0.1")
    port = int(__import__("os").environ.get("NUTRICHEK_SERVER_PORT", "8765"))
    log.info("NutriChek sync server on http://%s:%s (mail: %s)", host, port,
             "smtp" if config.real_mail else "dev → " + config.dev_mail_path)
    with make_server(host, port, app) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
