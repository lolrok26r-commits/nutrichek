"""Text recognition (OCR) for scanned PDF pages with the OCR built into Windows 10/11.

No extra program is needed: pages are drawn with pypdfium2 and recognised by Windows.Media.Ocr through the
`winrt` packages. It needs a recognition language installed in Windows (Russian for Russian text); if
there is none, `recognize_pages` raises OcrUnavailable and the caller keeps the "scanned PDF" message.
On macOS and Linux OCR is simply unavailable.
"""
from __future__ import annotations

import asyncio
import io
import logging
import sys
from typing import Callable

log = logging.getLogger("nutrichek")

LANGS = ("ru", "en-US", "uk")          # tried in this order, then the user's profile languages
RENDER_SCALE = 2.5
MAX_SIDE = 4000


class OcrUnavailable(Exception):
    """OCR cannot run here (not Windows, packages missing, or no language installed)."""


def available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import pypdfium2  # noqa: F401
        from winrt.windows.media.ocr import OcrEngine  # noqa: F401
    except Exception:
        return False
    return True


def _render(data: bytes, pages: list[int]) -> list[tuple[int, bytes]]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    out: list[tuple[int, bytes]] = []
    try:
        for i in pages:
            page = pdf[i]
            w, h = page.get_size()
            scale = min(RENDER_SCALE, MAX_SIDE / max(w, h, 1))
            image = page.render(scale=scale).to_pil().convert("RGB")
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            out.append((i, buf.getvalue()))
            page.close()
    finally:
        pdf.close()
    return out


async def _recognize_all(images: list[tuple[int, bytes]], progress: Callable[[float], None] | None) -> dict[int, str]:
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    engine = None
    for tag in LANGS:
        try:
            lang = Language(tag)
            if OcrEngine.is_language_supported(lang):
                engine = OcrEngine.try_create_from_language(lang)
        except Exception:
            engine = None
        if engine:
            break
    if engine is None:
        engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise OcrUnavailable("no OCR language is installed in Windows")

    result: dict[int, str] = {}
    for k, (index, png) in enumerate(images):
        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream)
        writer.write_bytes(png)
        await writer.store_async()
        await writer.flush_async()
        writer.detach_stream()
        stream.seek(0)
        decoder = await BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()
        recognised = await engine.recognize_async(bitmap)
        result[index] = recognised.text or ""
        if progress:
            progress((k + 1) / len(images))
    return result


def recognize_pages(data: bytes, pages: list[int], progress: Callable[[float], None] | None = None) -> dict[int, str]:
    """Recognise the given zero-based pages of a PDF. Returns {page_index: text}."""
    if not available():
        raise OcrUnavailable("OCR is not available on this system")
    if not pages:
        return {}
    try:
        images = _render(data, pages)
        return asyncio.run(_recognize_all(images, progress))
    except OcrUnavailable:
        raise
    except Exception as exc:
        log.warning("OCR failed: %r", exc)
        raise OcrUnavailable(str(exc)) from exc
