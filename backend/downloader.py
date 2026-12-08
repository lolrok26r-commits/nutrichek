"""Course-material downloader for EDPRObiz-style LMS (my.edprodpo.ru).

Walks a course page, reads every lesson, collects the files linked in the lesson article and the
embedded video players, and downloads the files. Uses only the standard library (urllib +
http.cookiejar), so nothing heavy has to be packaged.

The session comes from a logged-in webview: pywebview's get_cookies() list is loaded into the
cookie jar with make_opener().
"""
from __future__ import annotations

import http.cookiejar
import os
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from typing import Any, Callable, Iterable

from .net import ssl_context

BASE = "https://my.edprodpo.ru"
LOGIN_URL = "https://my.edprodpo.ru/"
DEFAULT_COURSE = "https://my.edprodpo.ru/course/view/257301"
DEFAULT_DIR = os.path.join(os.path.expanduser("~"), "Downloads", "edpro")
FILE_EXT = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".zip", ".rar", ".txt", ".csv")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NutriChek-Downloader"

_LESSON_RE = re.compile(r"/lesson/view/(\d+)")
_A_RE = re.compile(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
_IFRAME_RE = re.compile(r'<iframe[^>]+src="([^"]+)"', re.I)
_VIDEO_HINT = re.compile(r"(video|player|show\?id=)", re.I)
_ARTICLE_RE = re.compile(r"""<div\b[^>]*\bclass\s*=\s*["'][^"']*\bmain-article\b[^"']*["'][^>]*>""", re.I)
_DIV_TAG_RE = re.compile(r'<div\b[^>]*>|</div\s*>', re.I)
_TITLE_RE = re.compile(r"<h2[^>]*>(.*?)</h2>", re.I | re.S)
_TAGS_RE = re.compile(r"<[^>]+>")
_KONSPEKT_RE = re.compile(r"конспект", re.I)


@dataclass
class Task:
    """One file to download."""
    url: str
    name: str
    lesson: str = ""          # lesson title it was found in
    kind: str = "file"        # "file" or "video"
    status: str = "pending"   # pending | done | error | skipped
    error: str = ""
    path: str = ""
    konspekt: bool = False    # the lesson summary under the video (link text or file name says «конспект»)


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", _TAGS_RE.sub(" ", text or "")).strip()


def safe_name(name: str, fallback: str = "file") -> str:
    name = urllib.parse.unquote(name or "").strip()
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name).strip(" .")
    return name[:150] or fallback


def parse_lesson_ids(page: str) -> list[str]:
    """Lesson ids from a course page, in document order, without duplicates."""
    out: list[str] = []
    for m in _LESSON_RE.finditer(page or ""):
        if m.group(1) not in out:
            out.append(m.group(1))
    return out


def parse_lesson_title(page: str) -> str:
    m = _TITLE_RE.search(page or "")
    return clean(m.group(1)) if m else ""


def parse_course_title(page: str) -> str:
    m = re.search(r"<title>(.*?)</title>", page or "", re.I | re.S)
    if not m:
        return ""
    title = clean(m.group(1))
    if " - " in title:               # e.g. "Кабинет - Библиотека нутрициолога"
        title = title.split(" - ", 1)[1]
    return title.strip()


def fetch_bytes(opener: urllib.request.OpenerDirector, url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with opener.open(req, timeout=180) as resp:
        return resp.read()


def content_length(opener: urllib.request.OpenerDirector, url: str) -> int:
    """File size in bytes: a HEAD request, or a one-byte range GET. 0 when unknown."""
    for headers, method in (({}, "HEAD"), ({"Range": "bytes=0-0"}, None)):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, **headers}, method=method)
            with opener.open(req, timeout=20) as resp:
                # A 206 answer to a one-byte range has Content-Length: 1, while the real file size is
                # in Content-Range ("bytes 0-0/123456"). Prefer it, or every file would look 1 byte.
                cr = resp.headers.get("Content-Range")
                if cr and "/" in cr:
                    size = cr.rsplit("/", 1)[1].strip()
                    if size.isdigit():
                        return int(size)
                total = int(resp.headers.get("Content-Length") or 0)
                if total:
                    return total
        except Exception:
            continue
    return 0


class DownloadCancelled(Exception):
    """The user pressed «Стоп» while a file was being downloaded."""


def fetch_bytes_stream(opener: urllib.request.OpenerDirector, url: str,
                       on_progress: Callable[[int, int], None] | None = None,
                       should_stop: Callable[[], bool] | None = None) -> bytes:
    """Download a file into memory, reporting (done, total) bytes as it goes."""
    if should_stop and should_stop():
        raise DownloadCancelled()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with opener.open(req, timeout=180) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        parts: list[bytes] = []
        done = 0
        while True:
            if should_stop and should_stop():
                raise DownloadCancelled()
            block = resp.read(262144)
            if not block:
                break
            parts.append(block)
            done += len(block)
            if on_progress:
                try:
                    on_progress(done, total)
                except Exception:
                    pass
        return b"".join(parts)


def _article(page: str) -> str:
    """The body of the lesson article, with nested <div> elements kept.

    A non-greedy `.*?</div>` stops at the first nested block and silently loses every link
    after it, so the closing tag is found by counting the div depth instead.
    """
    page = page or ""
    start = _ARTICLE_RE.search(page)
    if not start:
        return page
    body_start = start.end()
    depth = 1
    for m in _DIV_TAG_RE.finditer(page, body_start):
        if m.group(0).lstrip().lower().startswith("</div"):
            depth -= 1
            if depth == 0:
                return page[body_start:m.start()]
        else:
            depth += 1
    return page[body_start:]           # an unclosed article: still better than dropping the rest


def parse_file_links(page: str) -> list[dict[str, str]]:
    """File links in a lesson article: [{url, text}] in document order, unique by URL."""
    body = _article(page)
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for m in _A_RE.finditer(body):
        href = (m.group(1) or "").replace("&amp;", "&").strip()
        path = urllib.parse.urlparse(href).path.lower()
        if not path.endswith(FILE_EXT):
            continue
        url = urllib.parse.urljoin(BASE, href)
        if url in seen:
            continue
        seen.add(url)
        out.append({"url": url, "text": clean(m.group(2) or "")})
    return out


def parse_files(page: str) -> list[str]:
    """Absolute file URLs (pdf/docx/…) found in a lesson page, unique, in order."""
    return [link["url"] for link in parse_file_links(page)]


def is_konspekt(url: str, text: str = "") -> bool:
    """True for a lesson summary: the link text or the file name mentions «конспект».

    On edpro the summary button says «Конспект» even when the file itself is
    called «М3 урок 11.pdf», so the link text matters as much as the file name.
    """
    return bool(_KONSPEKT_RE.search(text or "") or _KONSPEKT_RE.search(urllib.parse.unquote(url or "")))


def parse_videos(page: str) -> list[str]:
    """Embedded player URLs (iframe src that looks like a video widget), unique."""
    out: list[str] = []
    for src in _IFRAME_RE.findall(page or ""):
        src = src.replace("&amp;", "&").strip()
        if _VIDEO_HINT.search(src):
            url = src if src.startswith("http") else urllib.parse.urljoin(BASE, src)
            if url not in out:
                out.append(url)
    return out


def to_cookie_dicts(cookies: Iterable[Any] | None) -> list[dict[str, Any]]:
    """Normalise pywebview get_cookies() output into plain {name, value, domain, path, secure} dicts.

    pywebview returns a list of http.cookies.SimpleCookie objects (one morsel each), but may also
    hand back http.cookiejar.Cookie objects or dicts. All three forms are handled.
    """
    out: list[dict[str, Any]] = []
    for c in cookies or []:
        if isinstance(c, SimpleCookie) or (isinstance(c, dict) and not {"name", "value"} <= set(c)):
            for name, morsel in c.items():
                try:
                    out.append({
                        "name": name,
                        "value": morsel.value,
                        "domain": morsel["domain"] or "",
                        "path": morsel["path"] or "/",
                        "secure": bool(morsel["secure"]),
                    })
                except Exception:
                    continue
        elif isinstance(c, dict):
            if c.get("name"):
                out.append({"name": c["name"], "value": c.get("value", ""),
                            "domain": c.get("domain", ""), "path": c.get("path") or "/",
                            "secure": bool(c.get("secure", False))})
        elif isinstance(c, http.cookiejar.Cookie):
            out.append({"name": c.name, "value": c.value, "domain": c.domain or "",
                        "path": c.path or "/", "secure": bool(c.secure)})
    return out


def make_opener(cookies: Iterable[Any] | None = None) -> urllib.request.OpenerDirector:
    """An opener that keeps cookies. Accepts pywebview get_cookies() output as is."""
    jar = http.cookiejar.CookieJar()
    for d in to_cookie_dicts(cookies):
        try:
            domain = d["domain"] or ".edprodpo.ru"
            jar.set_cookie(http.cookiejar.Cookie(
                version=0, name=d["name"], value=d["value"],
                port=None, port_specified=False,
                domain=domain, domain_specified=True, domain_initial_dot=domain.startswith("."),
                path=d["path"] or "/", path_specified=True, secure=bool(d["secure"]),
                expires=None, discard=False, comment=None, comment_url=None, rest={},
            ))
        except Exception:
            continue
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar),
        urllib.request.HTTPSHandler(context=ssl_context()),
    )
    opener.addheaders = [("User-Agent", UA), ("Accept-Language", "ru")]
    return opener


def fetch(opener: urllib.request.OpenerDirector, url: str) -> str:
    with opener.open(url, timeout=30) as resp:
        raw = resp.read()
        enc = resp.headers.get_content_charset() or "utf-8"
    return raw.decode(enc, errors="replace")


def collect_course(opener: urllib.request.OpenerDirector, course_url: str,
                   progress: Callable[[int, int, str], None] | None = None,
                   only_konspekt: bool = True,
                   should_stop: Callable[[], bool] | None = None) -> list[Task]:
    """Files of every lesson of the course, as a list of Tasks (deduplicated by URL).

    With `only_konspekt` (the default) it keeps just the lesson summaries under the videos
    («Конспект»), skipping the other materials and the videos themselves.
    """
    course = fetch(opener, course_url)
    ids = parse_lesson_ids(course)
    tasks: list[Task] = []
    seen: set[str] = set()
    for i, lid in enumerate(ids, 1):
        if should_stop and should_stop():
            break
        try:
            page = fetch(opener, f"{BASE}/lesson/view/{lid}")
        except Exception:
            if progress:
                progress(i, len(ids), "")
            continue
        title = parse_lesson_title(page) or f"Урок {lid}"
        for link in parse_file_links(page):
            url = link["url"]
            kons = is_konspekt(url, link["text"])
            if only_konspekt and not kons:
                continue
            if url in seen:
                continue
            seen.add(url)
            tasks.append(Task(url=url, name=safe_name(os.path.basename(urllib.parse.urlparse(url).path)),
                              lesson=title, kind="file", konspekt=kons))
        if not only_konspekt:
            for url in parse_videos(page):
                if url in seen:
                    continue
                seen.add(url)
                tasks.append(Task(url=url, name=title or "video", lesson=title, kind="video"))
        if progress:
            progress(i, len(ids), title)
    return tasks


def download(opener: urllib.request.OpenerDirector, url: str, dest_dir: str,
             name: str | None = None, progress: Callable[[float], None] | None = None) -> str:
    """Download one file into dest_dir; returns the saved path. Skips if it already exists."""
    name = safe_name(name or os.path.basename(urllib.parse.urlparse(url).path), "file")
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, name)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    tmp = path + ".part"
    with opener.open(req, timeout=60) as resp, open(tmp, "wb") as out:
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
    os.replace(tmp, path)
    return path
