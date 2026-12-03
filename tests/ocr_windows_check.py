"""Run by hand or by CI on Windows: python tests/ocr_windows_check.py

Checks that the Windows OCR path really recognises a scanned page. It is not named test_*.py on purpose, so the
normal test run does not depend on Windows language packs.
"""
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend import ocr  # noqa: E402
from backend.documents import parse_document  # noqa: E402


def main() -> int:
    if not ocr.available():
        print("OCR is not available here (not Windows, or the winrt packages are missing).")
        return 1
    from PIL import Image, ImageDraw, ImageFont

    font = None
    for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            font = ImageFont.truetype(name, 44)
            break
        except OSError:
            continue
    image = Image.new("RGB", (1400, 500), "white")
    draw = ImageDraw.Draw(image)
    draw.text((60, 80), "Vitamin C takes part in collagen synthesis.", fill="black", font=font)
    draw.text((60, 220), "Iron is a part of hemoglobin.", fill="black", font=font)
    buf = io.BytesIO()
    image.save(buf, "PDF")
    parsed = parse_document("scan.pdf", buf.getvalue())
    text = " ".join(s.text for s in parsed.segments).lower()
    print("Recognised:", text)
    return 0 if "collagen" in text and "hemoglobin" in text else 2


if __name__ == "__main__":
    sys.exit(main())
