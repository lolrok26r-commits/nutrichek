"""Filesystem locations.

User data (config.json, nutrichek.db, nutrichek.log) lives in %APPDATA%/NutriChek on Windows
and in ~/Library/Application Support/NutriChek on macOS. On other systems (development only)
~/.nutrichek is used.
The environment variable NUTRICHEK_HOME overrides both, which is handy for tests.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "NutriChek"


def app_data_dir() -> Path:
    override = os.environ.get("NUTRICHEK_HOME")
    if override:
        base = Path(override)
    elif os.environ.get("APPDATA"):
        base = Path(os.environ["APPDATA"]) / APP_NAME
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    else:
        base = Path.home() / ".nutrichek"
    base.mkdir(parents=True, exist_ok=True)
    return base


def resource_path(relative: str) -> str:
    """Path to a bundled resource, both in development and inside a PyInstaller exe."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        root = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    else:
        root = Path(__file__).resolve().parent.parent
    return str(root / relative)
