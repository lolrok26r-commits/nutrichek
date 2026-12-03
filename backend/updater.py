"""Update check against GitHub Releases (manual: the user presses a button).

A release is published by pushing a tag like v1.2.0: the workflow attaches NutriChek-Setup.exe to it.
"""
from __future__ import annotations

import json
import os
import re
import ssl
import tempfile
import urllib.error
import urllib.request
from typing import Any, Callable
from urllib.parse import urlparse

from . import GITHUB_REPO, __version__
from .errors import err

API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
ALLOWED_HOSTS = ("github.com", "githubusercontent.com")
TIMEOUT = 15


def parse_version(tag: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", (tag or "").split("-")[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _fetch_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "NutriChek", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT, context=_ssl_context()) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _host_ok(url: str) -> bool:
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)


def check(current: str = __version__, fetch: Callable[[str], Any] = _fetch_json) -> dict[str, Any]:
    """{"current", "latest", "available", "page", "asset_url", "notes"}"""
    try:
        data = fetch(API_URL)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:    # no release published yet
            return {"current": current, "latest": current, "available": False, "page": None,
                    "asset_url": None, "notes": ""}
        raise err("update_failed")
    except Exception:
        raise err("update_failed")
    tag = str(data.get("tag_name") or "")
    asset = next((a for a in data.get("assets") or []
                  if str(a.get("name", "")).lower().endswith(".exe") and "setup" in str(a.get("name", "")).lower()), None)
    asset_url = asset.get("browser_download_url") if asset else None
    page = data.get("html_url")
    return {
        "current": current,
        "latest": tag.lstrip("vV") or current,
        "available": parse_version(tag) > parse_version(current),
        "page": page if page and _host_ok(page) else None,
        "asset_url": asset_url if asset_url and _host_ok(asset_url) else None,
        "notes": str(data.get("body") or "")[:1500],
    }


def download(url: str, progress: Callable[[float], None] | None = None) -> str:
    """Download the installer into a temp folder and return its path."""
    if not _host_ok(url):
        raise err("update_failed")
    folder = tempfile.mkdtemp(prefix="nutrichek-update-")
    path = os.path.join(folder, "NutriChek-Setup.exe")
    req = urllib.request.Request(url, headers={"User-Agent": "NutriChek"})
    try:
        with urllib.request.urlopen(req, timeout=60, context=_ssl_context()) as resp, open(path, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                block = resp.read(256 * 1024)
                if not block:
                    break
                out.write(block)
                done += len(block)
                if progress and total:
                    progress(done / total)
    except Exception:
        raise err("update_failed")
    return path
