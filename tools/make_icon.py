"""Generates assets/icon.png, icon.ico (Windows) and icon.icns (macOS) from assets/icon-source.png.

Run once after changing the icon; the results are committed. Requires Pillow.
"""
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent.parent
SRC = HERE / "assets" / "icon-source.png"
OUT = HERE / "assets"

img = Image.open(SRC).convert("RGBA")
if img.size != (1024, 1024):
    img = img.resize((1024, 1024), Image.LANCZOS)

img.save(OUT / "icon.png", "PNG", optimize=True)
img.save(OUT / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(OUT / "icon.icns", sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)])
print("written", OUT / "icon.png", OUT / "icon.ico", OUT / "icon.icns")