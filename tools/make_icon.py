"""Generates assets/icon.ico (Windows) and assets/icon.icns (macOS). Run once; the results are committed. Requires Pillow."""
from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 1024
img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((0, 0, SIZE - 1, SIZE - 1), radius=230, fill="#4D6BFE")
# soft inner ring and a sharp check mark
d.ellipse((232, 232, SIZE - 232, SIZE - 232), outline=(255, 255, 255, 90), width=26)
d.line([(330, 530), (460, 660), (700, 380)], fill="white", width=74, joint="curve")
for x, y in ((330, 530), (460, 660), (700, 380)):
    d.ellipse((x - 37, y - 37, x + 37, y + 37), fill="white")

out = Path(__file__).resolve().parent.parent / "assets"
out.mkdir(exist_ok=True)
img.save(out / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("written", out / "icon.ico")
img.save(out / "icon.icns", sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)])
print("written", out / "icon.icns")
