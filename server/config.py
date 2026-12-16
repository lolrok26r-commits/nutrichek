"""Settings of the sync server, read from environment variables.

Nothing here belongs to the desktop app: the server is a separate process that keeps accounts and,
later, the synced chats. Without SMTP settings it runs in «dev mail» mode and writes codes to a file
instead of sending them, so the whole flow can be tested on one machine.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


@dataclass
class Config:
    db_path: str = field(default_factory=lambda: os.environ.get("NUTRICHEK_SERVER_DB", "nutrichek-server.db"))
    dev_mail_path: str = field(default_factory=lambda: os.environ.get("NUTRICHEK_SERVER_DEV_MAIL", "dev-mail.log"))
    smtp_host: str = field(default_factory=lambda: os.environ.get("NUTRICHEK_SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: _int("NUTRICHEK_SMTP_PORT", 587))
    smtp_user: str = field(default_factory=lambda: os.environ.get("NUTRICHEK_SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.environ.get("NUTRICHEK_SMTP_PASSWORD", ""))
    sender: str = field(default_factory=lambda: os.environ.get("NUTRICHEK_SMTP_FROM", "NutriChek <no-reply@localhost>"))
    smtp_tls: bool = field(default_factory=lambda: os.environ.get("NUTRICHEK_SMTP_TLS", "1") not in ("0", "no", "false"))
    code_ttl: int = field(default_factory=lambda: _int("NUTRICHEK_CODE_TTL", 15 * 60))
    token_ttl: int = field(default_factory=lambda: _int("NUTRICHEK_TOKEN_TTL", 30 * 24 * 3600))
    max_attempts: int = field(default_factory=lambda: _int("NUTRICHEK_CODE_ATTEMPTS", 5))
    rate_window: int = field(default_factory=lambda: _int("NUTRICHEK_RATE_WINDOW", 10 * 60))
    rate_max: int = field(default_factory=lambda: _int("NUTRICHEK_RATE_MAX", 10))

    @property
    def real_mail(self) -> bool:
        return bool(self.smtp_host and self.smtp_user)
