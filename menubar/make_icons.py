"""Draws the menu bar icons (template images: black on transparent; macOS recolors them for light and dark menu bars).

    python3 menubar/make_icons.py      # needs Pillow; only for changing the icons, not for running the app
"""
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
S = 44  # pixels; shown at 22 pt (2x for Retina)


def monitor(filled: bool, slash: bool = False) -> Image.Image:
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    k = (0, 0, 0, 255)
    d.rounded_rectangle((4, 7, 40, 31), radius=4, outline=k, width=3, fill=k if filled else None)
    if filled:  # a slide on screen: two lines of "content" knocked out of the screen
        d.rectangle((10, 13, 26, 16), fill=(0, 0, 0, 0))
        d.rectangle((10, 20, 33, 22), fill=(0, 0, 0, 0))
    d.rectangle((20, 31, 24, 36), fill=k)          # neck
    d.rounded_rectangle((13, 35, 31, 38), radius=1, fill=k)  # foot
    if slash:  # something isn't running
        d.line((6, 40, 38, 3), fill=(0, 0, 0, 0), width=7)
        d.line((6, 40, 38, 3), fill=k, width=3)
    return im


for name, im in {"idle": monitor(False), "showing": monitor(True), "trouble": monitor(False, slash=True)}.items():
    im.save(HERE / f"icon-{name}.png")
    print("wrote", HERE / f"icon-{name}.png")
