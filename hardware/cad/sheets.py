#!/usr/bin/env python3
"""Compose the single renders into one sheet per robot and one comparison sheet.

  python render.py && python render.py --lineup && python sheets.py --img ../docs/img
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

MODELS = ["shiftforge", "nightveil", "tux_terminal", "raster", "keycap_cat", "vault_drake"]
ORDER = ["raster", "shiftforge", "tux_terminal", "nightveil", "vault_drake", "keycap_cat"]
FONTS = ["/usr/share/fonts/opentype/inter/Inter-{}.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans{}.ttf"]


def font(size, bold=False):
    for f, w in zip(FONTS, (("Regular", "SemiBold"), ("", "-Bold"))):
        try:
            return ImageFont.truetype(f.format(w[bold]), size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def fit(im, w, h, bg="#ffffff"):
    im = im.convert("RGBA")
    box = im.getbbox()
    if im.getextrema()[3][0] == 0:
        im = im.crop(box)
    k = min(w / im.width, h / im.height)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    c = Image.new("RGBA", (w, h), bg)
    c.alpha_composite(im, ((w - im.width) // 2, (h - im.height) // 2))
    return c.convert("RGB")


def model_sheet(k, out, dst):
    c = json.loads((out / k / "check.json").read_text())
    I = lambda n: Image.open(out / k / "img" / f"{n}.png")
    W = 2000
    s = Image.new("RGB", (W, 2420), "#ffffff")
    d = ImageDraw.Draw(s)
    d.text((40, 26), c["title"], fill="#111", font=font(56, True))
    x, y, z = c["size_mm"]
    d.text((40, 98), f"{x:.0f} wide x {y:.0f} deep x {c['height_with_feet_mm']:.0f} mm tall with rubber feet and dial. Computer render of the CAD parts, not a photo. Nothing has been printed yet.", fill="#444", font=font(25))
    for i, (n, t) in enumerate((("hero", "Lights on. The amount is an example with simulated money"), ("hero_off", "Lights off"))):
        s.paste(fit(I(n), 980, 830), (10 + i * 1000, 150))
        d.text((40 + i * 1000, 988), t, fill="#222", font=font(27))
    for i, (n, t) in enumerate((("front", "Front"), ("side", "Right side"), ("back", "Back"))):
        s.paste(fit(I(n), 480, 480), (10 + (i % 2) * 495, 1050 + (i // 2) * 560))
        d.text((40 + (i % 2) * 495, 1540 + (i // 2) * 560), t, fill="#222", font=font(27))
    s.paste(fit(I("exploded"), 980, 1270), (1010, 1050))
    d.text((1040, 2340), f"Exploded: {len(c['parts'])} printed parts and the bought electronics", fill="#222", font=font(27))
    p = c["parts"]
    d.text((520, 1630), "Colours by part", fill="#222", font=font(27, True))
    cols = []
    for q in p:
        if q["color"] not in [a for a, _ in cols]:
            cols.append((q["color"], q["name"].split("_", 1)[1].replace("_", " ")))
    for i, (col, name) in enumerate(cols[:11]):
        d.rounded_rectangle((520, 1680 + i * 44, 560, 1712 + i * 44), 6, fill=col, outline="#999")
        d.text((575, 1680 + i * 44), name, fill="#333", font=font(24))
    s.save(dst / f"{k}.jpg", quality=86)


def comparison(out, dst):
    a = Image.open(out / "lineup.png").convert("RGB")
    s = Image.new("RGB", (a.width, a.height + 170), "#ffffff")
    d = ImageDraw.Draw(s)
    d.text((40, 24), "Wick family, all six at the same scale", fill="#111", font=font(52, True))
    s.paste(a, (0, 100))
    t = "     ".join(f"{c['title']} {c['height_with_feet_mm']:.0f} mm" for c in (json.loads((out / k / "check.json").read_text()) for k in ORDER))
    d.text((40, a.height + 118), "Heights: " + t, fill="#222", font=font(30))
    s.save(dst / "comparison.jpg", quality=90)


def beside(k, ref, out, dst):
    """Reference picture and render side by side."""
    a, b = Image.open(ref).convert("RGB"), Image.open(out / k / "img" / "hero.png").convert("RGB")
    h = 1100
    a, b = (x.resize((round(x.width * h / x.height), h), Image.LANCZOS) for x in (a, b))
    s = Image.new("RGB", (a.width + b.width + 12, h), "#ffffff")
    s.paste(a, (0, 0)); s.paste(b, (a.width + 12, 0))
    s.save(dst / f"{k}.jpg", quality=90)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    ap.add_argument("--img", type=Path, default=Path(__file__).parent.parent / "docs" / "img")
    ap.add_argument("--model", action="append")
    a = ap.parse_args()
    a.img.mkdir(parents=True, exist_ok=True)
    for k in a.model or MODELS:
        model_sheet(k, a.out, a.img)
    if not a.model:
        comparison(a.out, a.img)
