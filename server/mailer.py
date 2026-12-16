"""Sending one-time codes: real SMTP when configured, otherwise a «dev mail» file.

The dev mode is deliberate: the whole registration flow can be tested without a domain or a mail
provider, and the server refuses to pretend a letter was sent. Codes are never logged by the app.
"""
from __future__ import annotations

import json
import logging
import smtplib
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .config import Config

log = logging.getLogger("nutrichek.server")

_PURPOSE_TEXT = {
    "verify": "Подтверждение почты в NutriChek",
    "reset": "Сброс пароля в NutriChek",
}


class Mailer:
    def __init__(self, config: Config):
        self.config = config

    def send_code(self, email: str, code: str, purpose: str) -> None:
        subject = _PURPOSE_TEXT.get(purpose, "Код NutriChek")
        text = self._text(code, purpose)
        if not self.config.real_mail:
            self._dev(email, code, purpose, subject, text)
            return
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.config.sender
        msg["To"] = email
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain="nutrichek.local")
        msg.set_content(text)
        with smtplib.SMTP(self.config.smtp_host, self.config.smtp_port, timeout=20) as smtp:
            if self.config.smtp_tls:
                smtp.starttls()
            if self.config.smtp_user:
                smtp.login(self.config.smtp_user, self.config.smtp_password)
            smtp.send_message(msg)

    @staticmethod
    def _text(code: str, purpose: str) -> str:
        minutes = 15
        if purpose == "reset":
            return (f"Код для сброса пароля: {code}\n\n"
                    f"Код действует {minutes} минут. Если вы не просили сбросить пароль, просто не вводите его.\n\n"
                    "NutriChek")
        return (f"Код для подтверждения почты: {code}\n\n"
                f"Код действует {minutes} минут. Если вы не регистрировались в NutriChek, просто не вводите его.\n\n"
                "NutriChek")

    def _dev(self, email: str, code: str, purpose: str, subject: str, text: str) -> None:
        record = {"at": time.time(), "to": email, "subject": subject, "purpose": purpose, "code": code, "text": text}
        try:
            with open(self.config.dev_mail_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            log.warning("dev mail file is not writable: %s", self.config.dev_mail_path)
        log.info("DEV MAIL to %s (%s): code %s", email, purpose, code)
