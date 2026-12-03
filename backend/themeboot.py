"""Lets the page know the saved theme BEFORE it draws anything, so a dark app never flashes white.

The webview keeps no localStorage between runs (private mode), so the theme from config.json is written into
web/boot.js at startup; index.html loads that tiny script first thing in <head>.
"""
from __future__ import annotations

from pathlib import Path


def boot_script(theme: str) -> str:
    dark = theme == "dark"
    return (
        "/* written by NutriChek at startup */\n"
        f"document.documentElement.setAttribute('data-theme', '{'dark' if dark else 'light'}');\n"
        f"try {{ localStorage.setItem('nc-theme', '{'dark' if dark else 'light'}'); }} catch (e) {{}}\n"
    )


def write_boot_script(path: str | Path, theme: str) -> bool:
    """True when written. A read-only install just keeps the previous file; the app still works."""
    try:
        Path(path).write_text(boot_script(theme), encoding="utf-8")
        return True
    except OSError:
        return False
