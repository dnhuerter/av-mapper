"""Draws avmapper.icns, the app icon, from the SD card on the start page. Run by hand; needs Pillow."""
from pathlib import Path
from PIL import Image, ImageDraw

here = Path(__file__).parent
photo = Image.open(here / "web/card.png").convert("RGB")
# Drawn at four times the size for a smooth edge. 824 of 1024 with these corners is Apple's icon grid.
mask = Image.new("L", (4096, 4096))
ImageDraw.Draw(mask).rounded_rectangle((400, 400, 3695, 3695), 740, fill=255)
icon = Image.new("RGBA", (1024, 1024))
icon.paste(photo, (-300, 99))
icon.putalpha(mask.resize((1024, 1024), Image.Resampling.LANCZOS))
icon.save(here / "avmapper.icns")
