"""Update check against GitHub Releases (manual: the user presses a button).

A release is published by pushing a tag like v1.2.0: the workflow attaches NutriChek.exe (the plain
build) and NutriChek-Setup.exe to it. The app downloads the plain build and replaces its own file,
like a normal self-update, instead of running a second installer.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from typing import Any, Callable
from urllib.parse import urlparse

from . import GITHUB_REPO, __version__
from .errors import err
from .net import urlopen
from .paths import app_data_dir

log = logging.getLogger("nutrichek")

API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
ALLOWED_HOSTS = ("github.com", "githubusercontent.com")
TIMEOUT = 15
UPDATE_DIR_PREFIX = "nutrichek-update-"       # only folders with this name may be cleaned up after a download

# Notes shown by the version badge for a build that is not published as a GitHub release yet
# (or when GitHub is unreachable). Released versions use their GitHub release notes instead.
LOCAL_NOTES: dict[str, str] = {
    "1.3.91": (
        "Что нового в этой версии:\n"
        "- Анимация чтения папки: все листы видны стопкой над папкой, и глаз-луч перебирает их по очереди — "
        "каждый лист приподнимается и возвращается, а метки встают на реальные файлы.\n"
        "- Листы вписаны в иконку папки и не закрывают кнопки над списком; белый листок «PDF» на время чтения спрятан."
    ),
    "1.3.77": (
        "Что нового в этой версии:\n"
        "- Новая анимация чтения папки: глаз вылетает справа от папки и лазерным лучом пробегает по листам, "
        "листы перелистываются один за другим, а метки результата встают на реальные файлы в списке.\n"
        "- При «уменьшить движение» анимации нет — метки появляются сразу."
    ),
    "1.3.76": (
        "Что нового в этой версии:\n"
        "- Имена папок в «Базе знаний» возвращены к исходному виду."
    ),
    "1.3.75": (
        "Что нового в этой версии:\n"
        "- Имена папок и файлов в «Базе знаний» снова показываются полностью: длинные переносятся на следующую строку, "
        "а не обрезаются многоточием и не выстраиваются по одной букве при узкой панели."
    ),
    "1.3.74": (
        "Что нового в этой версии:\n"
        "- Исправлено: имена папок и файлов в «Базе знаний» больше не выстраиваются по одной букве в строке — "
        "теперь они в одну строку с многоточием (полное имя видно в подсказке при наведении)."
    ),
    "1.3.73": (
        "Что нового в этой версии:\n"
        "- Русские переносы: длинные слова в просмотре документа переносятся по слогам (мягкими дефисами), "
        "а не «вылезают» за край — текст читается ровнее.\n"
        "- Плашка «Баланс» переехала из верхней панели в настройки, раздел «Безопасность».\n"
        "- Обновления тестов интерфейса (переносы, просмотр)."
    ),
    "1.3.72": (
        "Что нового в этой версии:\n"
        "- Просмотр документа переработан: текст читается как текст — строки абзаца склеиваются, пункты становятся "
        "списком, разорванные переносом слова соединяются, короткие строки-заголовки выделяются. Добавлены инструменты "
        "просмотра: размер шрифта и полоса прогресса чтения.\n"
        "- Всплывающие сообщения (тосты) и «сессия удалена · Отменить» показываются над строкой ввода, а не поверх неё.\n"
        "- Заголовки сессий обрезаются аккуратнее — по концу предложения или слова, а не посередине."
    ),
    "1.3.71": (
        "Что нового в этой версии:\n"
        "- Проверочный выпуск без изменений в приложении — чтобы посмотреть, как приходит обновление."
    ),
    "1.3.70": (
        "Что нового в этой версии:\n"
        "- Приход обновления: когда находится новая версия, к кнопке «Обновиться» летит золотая комета, бьёт кольцом "
        "и искрами, а кнопка раскрывается с бликом и потом мягко напоминает о себе. При «уменьшить движение» — только появление.\n"
        "- Ширину боковой панели и выдвижных панелей (настройки, статистика) теперь можно менять: потяните за край, "
        "стрелки на клавиатуре (Shift — крупнее шаг, Home/End — минимум/максимум) или двойной щелчок — вернуть обычную. Ширина запоминается.\n"
        "- Окно «Что нового» появляется с лёгкой анимацией и салютом после обновления."
    ),
    "1.3.69": (
        "Что нового в этой версии:\n"
        "- Настройки → «Озвучка»: списки выбора модели и голоса теперь открываются отдельным слоем — не обрезаются "
        "панелью настроек, открываются вниз или вверх (смотря где есть место) и подстраивают высоту.\n"
        "- В ответах текст в обратных кавычках показывается как код.\n"
        "- Окно «Что нового» больше не показывает «Загрузка…»."
    ),
    "1.3.68": (
        "Что нового в этой версии:\n"
        "- Озвучка вынесена в отдельный сервис: цена до озвучки (окно с числом знаков, минут и рублей), дневной лимит "
        "в рублях, кнопка «Скачать» сохраняет ответ одним MP3, а в статистике появился раздел «Озвучка».\n"
        "- Модель и голос выбираются из каталога; для русского языка — elevenlabs/eleven-v4.\n"
        "- Совместимость с polza.ai: «сырой» PCM снова оборачивается в WAV, а голоса ElevenLabs шлются идентификаторами.\n"
        "- GitHub Actions гоняет тесты (Python и интерфейс) на каждый push."
    ),
    "1.3.67": (
        "Что нового в этой версии:\n"
        "- Починена озвучка на сервисе polza.ai: он отдаёт звук как «сырой» PCM без заголовка, и приложение его "
        "отбрасывало с ошибкой «Сервис ответил без звука». Теперь такой звук оборачивается в WAV и проигрывается.\n"
        "- Подставлены подходящие голоса по умолчанию для моделей озвучки polza.ai (Microsoft MAI-Voice-2, Gemini TTS, "
        "MiniMax, Deepgram).\n"
        "- Для русского языка выбирайте модель с русской озвучкой, например elevenlabs/eleven-v4: "
        "у microsoft/mai-voice-2 русского голоса нет."
    ),
    "1.3.66": (
        "Что нового в этой версии:\n"
        "- Озвучка ответов: кнопка «Слушать» под ответом (или Ctrl + Shift + L) читает вердикт, пояснение и цитату. "
        "Во время чтения появляются «Пауза» / «Продолжить», скорость (0,85×–2×) и «Стоп».\n"
        "- Голос нейросети или системный: без настройки читает голос Windows, а с моделью озвучки в настройках "
        "(раздел «Озвучка») — выбранный сервис (например, openai/tts-1 или elevenlabs/…). Есть «Проверить озвучку».\n"
        "- Озвученные куски сохраняются в кэш (папка tts_cache, до 150 МБ): повторное прослушивание бесплатно.\n"
        "- Читаемость и контраст: строка ответа короче, цитаты крупнее, подписи без капса, красная плашка «Нет» темнее."
    ),
    "1.3.65": (
        "Что нового в этой версии:\n"
        "- После первого вопроса модель сама придумывает короткое имя сессии и сразу ставит его — и в проверке, и в объяснении, а не первую строку вопроса.\n"
        "- «Переименуй сессию в …» работает в любом режиме; можно попросить и обычными словами, модель вернёт новое имя вместе с ответом.\n"
        "- Имена и описания файлов появляются стабильно: служебные запросы больше не тратят весь лимит на рассуждения модели."
    ),
    "1.3.64": (
        "Что нового в этой версии:\n"
        "- «Дополнительные ключи» в настройках: служебный ключ со своим адресом, моделью и ценами. Он берёт на себя имена сессий и файлов и описания файлов, а основной отвечает на вопросы. Есть «Определить провайдера», «Определить цены», глаз, чтобы показать ключ, и сворачивание карточки.\n"
        "- Свои запросы для имён сессий и файлов (пустое поле: стандартный запрос).\n"
        "- У файлов русское имя для вас и английское для модели; оригинальное имя видно в подсказке.\n"
        "- Траты по служебному ключу считаются по его ценам и попадают в общую статистику."
    ),
    "1.3.63": (
        "Что нового в этой версии:\n"
        "- Папки: глаз открывается и закрывается мгновенно, список больше не пересобирается — папка не «появляется заново» с анимацией, и видимость можно быстро переключать.\n"
        "- Обновление: если защищённое соединение с GitHub не устанавливается, файл скачивается и сверяется по sha256 из релиза, поэтому обновление проходит даже при сбое сертификата."
    ),
    "1.3.62": (
        "Что нового в этой версии:\n"
        "- Обновление стало устойчивее: если GitHub отвечает ошибкой сертификата или обрывом связи, "
        "приложение повторяет попытку и, если нужно, скачивает файл по запасной ссылке.\n"
        "- Сбои проверки и скачивания обновления теперь пишутся в журнал приложения — по нему видно причину."
    ),
    "1.3.61": (
        "Что нового в этой версии:\n"
        "- Вверху рядом с названием модели появилась плашка «Баланс»: остаток на счёте и остаток по лимиту ключа (для polza.ai).\n"
        "- Баланс обновляется после каждого ответа и по клику на плашку.\n"
        "- Если сервис не сообщает баланс (например, у него нет такого адреса), плашка просто не показывается."
    ),
    "1.3.60": (
        "Что нового в этой версии:\n"
        "- Стоимость обращения теперь берётся из ответа сервиса (точная списанная сумма в рублях), а не считается приблизительно по прайсу.\n"
        "- Поэтому в «Учёте трат» и под каждым ответом суммы совпадают со списанием на polza.ai.\n"
        "- Если сервис не сообщает цену, сумма по-прежнему считается по прайсу из настроек."
    ),
    "1.3.59": (
        "Что нового в этой версии:\n"
        "- Ответы больше не показывают служебные метки цвета: окрашивается и обычная запись цвета, и парная (открывающая и закрывающая) — как их ни напишет модель.\n"
        "- Подсказка модели уточнена: цвет пишется одним значком с двоеточием, без закрывающей метки."
    ),
    "1.3.58": (
        "Что нового в этой версии:\n"
        "- «Загрузки с edpro»: после входа в отдельном окне загрузка запускается автоматически (гостевые cookie больше не блокируют вход).\n"
        "- «Стоп» останавливает текущий файл, а не только очередь; отменённая загрузка больше не выглядит как завершённая.\n"
        "- Исправлены скорость и оставшееся время, когда сайт сообщает размер файла только в Content-Range.\n"
        "- Панель загрузок не обрезается при масштабе интерфейса, отличном от 100%.\n"
        "- Время в прогрессе больше не показывает «1 мин 60 с»; видео не висят в списке как незавершённые.\n"
        "- Конспекты находятся, даже если статья урока содержит вложенные блоки.\n"
        "- Окно «Что нового» не застревает на «Загрузка…», если у релиза нет заметок."
    ),
    "1.3.57": (
        "Что нового в этой версии:\n"
        "- Панель «Загрузки с edpro»: плавный выезд справа со скосом, переключатель «Только конспекты под видео», плашка «Скорость / Осталось», закрытие по Esc, белый текст.\n"
        "- Мелкие улучшения интерфейса."
    ),
    "1.3.56": (
        "Что нового в этой версии:\n"
        "- Поддержка polza.ai: ключ, модель, автоопределение адреса и цен.\n"
        "- Учёт трат: цена фиксируется в момент обращения, прошлые суммы не пересчитываются.\n"
        "- Переименование сессии по карандашу; имя сессии придумывает модель.\n"
        "- «Загрузки с edpro»: конспекты под видео, скорость и оставшееся время.\n"
        "- Окно «Что нового» показывается при любой смене версии."
    ),
}


def parse_version(tag: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", (tag or "").split("-")[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def _fetch_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "NutriChek", "Accept": "application/vnd.github+json"})
    with urlopen(req, timeout=TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _host_ok(url: str) -> bool:
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in ALLOWED_HOSTS)


def _latest_from_web(repo: str = GITHUB_REPO) -> dict[str, Any]:
    """The latest release straight from the website: no API, so the anonymous 60-requests-per-hour
    limit of api.github.com cannot get in the way (shared networks hit it easily).

    GitHub redirects /releases/latest to /releases/tag/<tag>; the asset links are predictable.
    """
    page = f"https://github.com/{repo}/releases/latest"
    req = urllib.request.Request(page, headers={"User-Agent": "NutriChek"})
    with urlopen(req, timeout=TIMEOUT, attempts=2) as resp:
        final = resp.geturl() or ""
    match = re.search(r"/releases/tag/([A-Za-z0-9._-]+)", final)
    if not match:
        raise err("update_failed")
    tag = match.group(1)
    names = ("NutriChek.exe", "NutriChek-Setup.exe", "NutriChek.dmg")
    base = f"https://github.com/{repo}/releases/download/{tag}"
    return {"tag_name": tag, "html_url": final, "body": "",
            "assets": [{"name": name, "browser_download_url": f"{base}/{name}"} for name in names]}


def _fallback(fetch: Callable[[str], Any]) -> dict[str, Any]:
    """When the API answers with a limit (or not at all), ask the website instead.

    Only for the real fetcher: an injected one is used by tests and by callers that know better.
    """
    if fetch is _fetch_json:
        try:
            return _latest_from_web()
        except Exception:
            log.warning("release lookup through the web also failed", exc_info=True)
    raise err("update_failed")


def check(current: str = __version__, fetch: Callable[[str], Any] | None = None) -> dict[str, Any]:
    """{"current", "latest", "available", "page", "asset_url", "notes"}"""
    fetch = fetch or _fetch_json
    try:
        data = fetch(API_URL)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:    # no release published yet
            return {"current": current, "latest": current, "available": False, "page": None,
                    "asset_url": None, "setup_url": None, "dmg_url": None, "install_url": None, "notes": ""}
        data = _fallback(fetch)
    except Exception:
        data = _fallback(fetch)
    tag = str(data.get("tag_name") or "")
    assets = data.get("assets") or []

    def pick_asset(pred: Callable[[str], bool]) -> dict[str, Any] | None:
        for a in assets:
            if a.get("browser_download_url") and pred(str(a.get("name", "")).lower()):
                return a
        return None

    def api_of(a: dict[str, Any] | None) -> str | None:
        if not a:
            return None
        # Download through api.github.com: some networks reset plain github.com downloads, while the
        # API asset endpoint redirects to release-assets.githubusercontent.com and works.
        return str(a.get("url") or a.get("browser_download_url") or "")

    # Prefer the plain single-file build: the app replaces its own exe instead of running a new installer.
    exe_asset = pick_asset(lambda n: n == "nutrichek.exe") or pick_asset(lambda n: n.endswith(".exe") and "setup" not in n)
    setup_asset = pick_asset(lambda n: n.endswith(".exe") and "setup" in n)
    dmg_asset = pick_asset(lambda n: n.endswith(".dmg"))
    exe_url = str(exe_asset.get("browser_download_url")) if exe_asset else None
    setup_url = str(setup_asset.get("browser_download_url")) if setup_asset else None
    dmg_url = str(dmg_asset.get("browser_download_url")) if dmg_asset else None
    asset_url = exe_url or setup_url
    if sys.platform == "win32":
        install_asset = exe_asset or setup_asset
    elif sys.platform == "darwin":
        install_asset = dmg_asset
    else:
        install_asset = dmg_asset or exe_asset or setup_asset
    install_url = api_of(install_asset)
    if not getattr(sys, "frozen", False):
        install_url = None      # running from source: there is no app file to replace, so no button
    digest = str((install_asset or {}).get("digest") or "")      # GitHub's own sha256 of the file
    install_sha = digest.split(":", 1)[1].lower() if digest.lower().startswith("sha256:") else ""
    page = data.get("html_url")
    return {
        "current": current,
        "latest": tag.lstrip("vV") or current,
        "available": parse_version(tag) > parse_version(current),
        "page": page if page and _host_ok(page) else None,
        "asset_url": asset_url if asset_url and _host_ok(asset_url) else None,
        "setup_url": setup_url if setup_url and _host_ok(setup_url) else None,
        "dmg_url": dmg_url if dmg_url and _host_ok(dmg_url) else None,
        "install_url": install_url if install_url and _host_ok(install_url) else None,
        "install_sha256": install_sha,
        "notes": str(data.get("body") or "")[:1500],
    }


def release_notes(version: str = __version__) -> dict[str, Any]:
    """The changelog of THIS version. Uses the GitHub release when there is one, otherwise the notes
    bundled in the app. Never shows another version's notes (no more «the previous release»)."""
    clean = str(version).lstrip("vV")
    tag = "v" + clean
    url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/tags/{tag}"
    data = None
    try:
        data = _fetch_json(url)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            data = None
    except Exception:
        data = None
    if not data:
        return {"version": clean, "notes": LOCAL_NOTES.get(clean, ""), "page": None}
    page = data.get("html_url")
    return {
        "version": str(data.get("tag_name") or tag).lstrip("vV"),
        "notes": str(data.get("body") or "")[:4000],
        "page": page if page and _host_ok(page) else None,
    }


def _file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _download_one(url: str, progress: Callable[[float], None] | None = None,
                  insecure: bool = False) -> str:
    folder = tempfile.mkdtemp(prefix=UPDATE_DIR_PREFIX)
    name = os.path.basename(urlparse(url).path) or "NutriChek"
    if "." not in name:                     # API asset URLs end with a bare id: give it a real extension
        name += ".dmg" if sys.platform == "darwin" else ".exe" if sys.platform == "win32" else ""
    path = os.path.join(folder, name)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "NutriChek", "Accept": "application/octet-stream"})
        # insecure is used only as a last resort and only together with a sha256 check against the release.
        opened = (urllib.request.urlopen(req, timeout=60, context=ssl._create_unverified_context())
                  if insecure else urlopen(req, timeout=60))
        with opened as resp, open(path, "wb") as out:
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
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)    # a failed attempt must not leave temp files behind
        raise
    return path


def _drop_folder(path: str) -> None:
    """Remove the temp folder of one failed download attempt (the file alone would leave the folder behind).

    Only a folder this module created is ever removed. A file that happens to lie directly in the
    user's temp directory must not take the whole temp directory with it — that is exactly what once
    happened in the tests, and it could have cleaned out `%TEMP%` for a real user as well.
    """
    folder = os.path.dirname(os.path.abspath(str(path or "")))
    if os.path.basename(folder).startswith(UPDATE_DIR_PREFIX):
        shutil.rmtree(folder, ignore_errors=True)


def download(url: str, progress: Callable[[float], None] | None = None,
             alternatives: Any = (), sha256: str = "") -> str:
    """Download the new build into a temp folder and return its path.

    Tries every allowed URL in turn (the GitHub API asset endpoint first, the plain download link
    as a fallback), each with a few TLS retries. If the TLS handshake to the asset CDN keeps failing
    but the release gave us a sha256, the file is downloaded once WITHOUT certificate verification
    and then checked against that sha256 (which itself came over a verified connection) — so an
    update still succeeds without ever trusting unverified bytes.
    """
    if isinstance(alternatives, str):
        alternatives = (alternatives,)
    urls: list[str] = []
    for candidate in (url, *(alternatives or ())):
        if candidate and _host_ok(candidate) and candidate not in urls:
            urls.append(candidate)
    if not urls:
        raise err("update_failed")
    sha = (sha256 or "").strip().lower()
    last: Exception | None = None
    for candidate in urls:
        try:
            path = _download_one(candidate, progress)
            if sha and _file_sha256(path) != sha:
                _drop_folder(path)
                last = ValueError("sha256 mismatch")
                log.warning("update download from %s has a wrong checksum", candidate)
                continue
            return path
        except Exception as exc:
            last = exc
            log.warning("update download failed from %s: %s", candidate, exc)
    if sha:                                     # verified TLS failed everywhere: pin the bytes by hash
        for candidate in urls:
            try:
                path = _download_one(candidate, progress, insecure=True)
                if _file_sha256(path) == sha:
                    log.warning("update downloaded from %s without TLS verification; sha256 matches", candidate)
                    return path
                _drop_folder(path)
                log.warning("checksum mismatch from %s (unverified download)", candidate)
            except Exception as exc:
                last = exc
                log.warning("unverified update download failed from %s: %s", candidate, exc)
    raise err("update_failed") from last


def self_replace(new_exe: str, target: str) -> None:
    """Replace the running app's own file with the freshly downloaded one and restart it (Windows).

    A detached cmd helper waits until this process exits (the running exe stays locked until then),
    moves the new file over the old one and starts it again. If the move never succeeds (a read-only
    folder, for example) it just launches the new file from the temp folder, so the app still updates.
    """
    folder = os.path.dirname(new_exe)
    script = os.path.join(folder, "nutrichek-update.cmd")
    body = (
        "@echo off\r\n"
        "setlocal\r\n"
        'set "_MEIPASS2="\r\n'
        'set "_MEIPASS="\r\n'
        f'set NEW="{new_exe}"\r\n'
        f'set TARGET="{target}"\r\n'
        "set /a tries=0\r\n"
        ":retry\r\n"
        "move /Y %NEW% %TARGET% >nul 2>&1\r\n"
        "if not errorlevel 1 goto ok\r\n"
        "set /a tries+=1\r\n"
        "if %tries% gtr 150 goto giveup\r\n"
        "ping -n 2 127.0.0.1 >nul 2>&1\r\n"
        "goto retry\r\n"
        ":ok\r\n"
        "start \"\" %TARGET%\r\n"
        "goto done\r\n"
        ":giveup\r\n"
        "start \"\" %NEW%\r\n"
        ":done\r\n"
        "del \"%~f0\"\r\n"
    )
    with open(script, "w", encoding="utf-8", newline="") as f:
        f.write(body)
    # Run the helper with no console window. CREATE_NO_WINDOW alone hides it; adding
    # DETACHED_PROCESS on top made Windows show a console anyway (the ping wait was visible).
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    # Do not pass PyInstaller's onefile markers to the restarted app: a leftover _MEIPASS2 would make
    # the new exe reuse the old (already deleted) _MEI folder and fail with "Failed to load Python DLL".
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("_MEIPASS") and not k.startswith("_PYI_")}
    subprocess.Popen(["cmd", "/c", script], creationflags=flags, close_fds=True, env=env)


def _shell_quote(value: str) -> str:
    """A single-quoted POSIX shell word (safe for spaces, parentheses and Cyrillic paths)."""
    return "'" + value.replace("'", "'\\''") + "'"


def self_replace_mac(dmg_path: str, bundle: str, log: Callable[[str], None] | None = None) -> None:
    """Replace the running .app with the one inside the downloaded .dmg, then reopen it (macOS).

    A detached shell helper waits for this process to quit, copies the new NutriChek.app over the
    old bundle (with `ditto`, which keeps the code signature), re-signs it ad-hoc (Apple Silicon
    refuses unsigned code) and opens it again. Every step is written to update.log for diagnosis.
    """
    folder = os.path.dirname(os.path.abspath(dmg_path))
    new_app = os.path.join(folder, "NutriChek.app")
    logfile = str(app_data_dir() / "update.log")

    def say(msg: str) -> None:
        try:
            with open(logfile, "a", encoding="utf-8") as fh:
                fh.write(str(msg) + "\n")
        except Exception:
            pass
        try:
            (log or (lambda _m: None))(msg)
        except Exception:
            pass

    parent = os.path.dirname(os.path.abspath(bundle))
    if not os.access(parent, os.W_OK):
        say(f"bundle folder is not writable: {parent}")
        subprocess.Popen(["open", dmg_path])       # show the image so the app can be installed by hand
        raise err("update_failed", (
            "Не удалось обновить автоматически: приложение лежит там, где нет доступа на запись "
            "(например, вы запускаете его прямо из .dmg). Открыл образ — перетащите NutriChek в «Программы»."
        ))

    try:
        res = subprocess.run(
            ["hdiutil", "attach", "-nobrowse", "-noautoopen", dmg_path],
            capture_output=True, text=True, timeout=120,
        )
    except Exception as exc:
        say(f"hdiutil attach exception: {exc}")
        raise err("update_failed")
    say(f"hdiutil attach rc={res.returncode}: {res.stdout.strip()} {res.stderr.strip()}")
    if res.returncode != 0:
        raise err("update_failed")

    mount = ""
    for line in res.stdout.splitlines():
        parts = [p for p in line.split("\t") if p]
        if parts and parts[-1].startswith("/Volumes"):
            mount = parts[-1].strip()
    if not mount:
        say("no /Volumes mountpoint in hdiutil output")
        raise err("update_failed")

    copied = False
    try:
        source = os.path.join(mount, "NutriChek.app")
        if not os.path.isdir(source):
            apps = [n for n in os.listdir(mount) if n.endswith(".app")]
            if apps:
                source = os.path.join(mount, apps[0])
        if os.path.isdir(source):
            r = subprocess.run(["ditto", source, new_app], capture_output=True, text=True, timeout=300)
            say(f"ditto rc={r.returncode} {r.stderr.strip()}")
            copied = os.path.isdir(new_app)
    except Exception as exc:
        say(f"copy exception: {exc}")
        copied = False
    finally:
        subprocess.run(["hdiutil", "detach", mount, "-force"], capture_output=True)
    if not copied:
        raise err("update_failed")

    script = os.path.join(folder, "nutrichek-update.sh")
    body = (
        "#!/bin/bash\n"
        f"exec >> {_shell_quote(logfile)} 2>&1\n"
        'echo "--- NutriChek update helper ---"\n'
        f"PID={os.getpid()}\n"
        "for i in $(seq 1 200); do\n"
        '  kill -0 "$PID" 2>/dev/null || break\n'
        "  sleep 0.5\n"
        "done\n"
        f"NEW={_shell_quote(new_app)}\n"
        f"BUNDLE={_shell_quote(bundle)}\n"
        f"DMG={_shell_quote(dmg_path)}\n"
        "ok=0\n"
        "for i in $(seq 1 30); do\n"
        '  if rm -rf "$BUNDLE" && ditto "$NEW" "$BUNDLE"; then ok=1; break; fi\n'
        "  sleep 1\n"
        "done\n"
        'if [ "$ok" = "1" ]; then\n'
        '  xattr -cr "$BUNDLE" 2>/dev/null\n'
        '  codesign --force --deep --sign - "$BUNDLE" 2>/dev/null\n'
        '  echo "replaced OK"\n'
        '  open "$BUNDLE"\n'
        '  rm -rf "$NEW" "$DMG"\n'
        "else\n"
        '  echo "replace FAILED: bundle is not writable"\n'
        '  open "$DMG"\n'
        "fi\n"
    )
    with open(script, "w", encoding="utf-8") as f:
        f.write(body)
    os.chmod(script, 0o755)
    subprocess.Popen(
        ["/bin/bash", script], start_new_session=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
    )
