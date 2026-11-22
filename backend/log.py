"""Logging that never writes the API key."""
from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from typing import Callable

from .paths import app_data_dir

_KEY_PATTERN = re.compile(r"(sk-[A-Za-z0-9_\-]{6,}|Bearer\s+[A-Za-z0-9_\-\.]{8,})")


class _Redact(logging.Filter):
    def __init__(self, secret_getter: Callable[[], str]):
        super().__init__()
        self._secret_getter = secret_getter

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            secret = self._secret_getter()
            if secret and secret in message:
                message = message.replace(secret, "***")
            message = _KEY_PATTERN.sub("***", message)
            record.msg, record.args = message, None
        except Exception:  # never break logging
            pass
        return True


def setup_logging(secret_getter: Callable[[], str]) -> logging.Logger:
    logger = logging.getLogger("nutrichek")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    try:
        handler = RotatingFileHandler(
            app_data_dir() / "nutrichek.log", maxBytes=512_000, backupCount=2, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        handler.addFilter(_Redact(secret_getter))
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())
    return logger
