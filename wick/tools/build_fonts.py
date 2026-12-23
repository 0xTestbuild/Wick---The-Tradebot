"""Draws the letters of the robot's screen from the Inter font into small files the robot can read quickly.

python wick/tools/build_fonts.py FOLDER     FOLDER holds Inter-SemiBold.otf and InterDisplay-Bold.otf (Inter 4.0, SIL Open Font License)

The result is in the repository, so this is needed only after a change here. Needs Pillow.
File: cell height, number of letters, strip width (2 bytes, low byte first), letters, their widths, then the strip row by row:
2 bits a pixel (four shades), first pixel in the lowest bits. This is the form that CircuitPython's bitmaptools.readinto reads.
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parents[1] / "firmware" / "fonts"
TEXT = "".join(map(chr, range(32, 127)))
MONEY = "$+-,.0123456789"
SIZES = ((15, "Inter-SemiBold.otf", TEXT), (20, "Inter-SemiBold.otf", TEXT), (26, "Inter-SemiBold.otf", TEXT), (36, "InterDisplay-Bold.otf", TEXT),
         (48, "InterDisplay-Bold.otf", MONEY), (68, "InterDisplay-Bold.otf", MONEY))


def sign(c, letters):
    """A hyphen is short and sits low beside digits, so the sizes for money show a true minus sign in its place."""
    return "\u2212" if c == "-" and letters == MONEY else c


def build(size, font, letters):
    height, base = round(size * 1.08), round(size * 0.84)
    widths = [max(1, round(font.getlength(sign(c, letters)))) for c in letters]
    strip = Image.new("L", (sum(widths), height))
    x = 0
    for c, w in zip(letters, widths, strict=True):
        cell = Image.new("L", (w, height))
        ImageDraw.Draw(cell).text((0, base), sign(c, letters), 255, font, anchor="ls")
        strip.paste(cell, (x, 0))
        x += w
    out = bytearray((height, len(letters), strip.width & 255, strip.width >> 8)) + letters.encode() + bytes(widths)
    px = strip.load()
    for y in range(height):
        row = bytearray((strip.width + 3) // 4)
        for x in range(strip.width):
            row[x // 4] |= round(px[x, y] / 85) << 2 * (x % 4)
        out += row
    return bytes(out)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path)
    folder = a.parse_args().folder
    for size, name, letters in SIZES:
        data = build(size, ImageFont.truetype(str(folder / name), size), letters)
        (OUT / f"wick{size}.bin").write_bytes(data)
        print(f"wick{size}.bin {len(data):,} bytes")


if __name__ == "__main__":
    main()
