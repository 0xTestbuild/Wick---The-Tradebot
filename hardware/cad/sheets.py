#!/usr/bin/env python3
"""Compose the single renders into one sheet per robot and one comparison sheet.

  python render.py && python render.py --lineup && python sheets.py --img ../docs/img
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

MODELS = ["shiftforge", "nightveil", "tux_terminal", "raster", "keycap_cat", "vault_drake"]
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
    s = Image.new("RGB", (W, 2330), "#ffffff")
    d = ImageDraw.Draw(s)
    d.text((40, 26), c["title"], fill="#111", font=font(56, True))
    x, y, z = c["size_mm"]
    d.text((40, 98), f"{x:.0f} wide x {y:.0f} deep x {c['height_with_feet_mm']:.0f} mm tall with rubber feet and dial. Computer render of the CAD parts, not a photo. Nothing has been printed yet.", fill="#444", font=font(25))
    for i, (n, t) in enumerate((("hero_on", "Lights on. Screen: the fictional $10.00 paper trade"), ("hero_off", "Lights off"))):
        s.paste(fit(I(n), 980, 735), (10 + i * 1000, 150))
        d.text((40 + i * 1000, 896), t, fill="#222", font=font(27))
    for i, (n, t) in enumerate((("front", "Front"), ("side", "Right side"), ("rear", "Rear"))):
        s.paste(fit(I(n), 480, 480), (10 + (i % 2) * 495, 960 + (i // 2) * 560))
        d.text((40 + (i % 2) * 495, 1450 + (i // 2) * 560), t + ", same scale" if i == 0 else t, fill="#222", font=font(27))
    s.paste(fit(I("exploded"), 980, 1270), (1010, 960))
    d.text((1040, 2250), f"Exploded: {len(c['parts'])} printed parts and the bought electronics", fill="#222", font=font(27))
    p = c["parts"]
    d.text((520, 1540), "Colours by part", fill="#222", font=font(27, True))
    cols = []
    for q in p:
        if q["color"] not in [a for a, _ in cols]:
            cols.append((q["color"], q["name"].split("_", 1)[1].replace("_", " ")))
    for i, (col, name) in enumerate(cols[:11]):
        d.rounded_rectangle((520, 1590 + i * 44, 560, 1622 + i * 44), 6, fill=col, outline="#999")
        d.text((575, 1590 + i * 44), name, fill="#333", font=font(24))
    s.save(dst / f"{k}.jpg", quality=86)


def comparison(out, dst):
    a, b = Image.open(out / "lineup_on.png").convert("RGB"), Image.open(out / "lineup_off.png").convert("RGB")
    W, H = a.size
    s = Image.new("RGB", (W, 2 * H + 170), "#ffffff")
    d = ImageDraw.Draw(s)
    d.text((40, 24), "Wick family, all six at the same scale", fill="#111", font=font(52, True))
    s.paste(a, (0, 110)); s.paste(b, (0, 110 + H + 60))
    for i, k in enumerate(MODELS):
        c = json.loads((out / k / "check.json").read_text())
        t = f"{c['title']}, {c['height_with_feet_mm']:.0f} mm"
        f = font(30, True)
        x = W / 2 + (i - 2.5) * 128 * W / 805 - d.textlength(t, font=f) / 2
        d.text((x, 110 + H + 11), t, fill="#222", font=f)
    s.save(dst / "comparison.jpg", quality=88)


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
