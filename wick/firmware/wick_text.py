"""Smooth text. The letters are ready made pictures in fonts/, made by wick/tools/build_fonts.py."""
import bitmaptools
import displayio

FOLDER = __file__.replace("\\", "/")
FOLDER = (FOLDER.rsplit("/", 1)[0] + "/" if "/" in FOLDER else "") + "fonts/"
SIZES = (15, 20, 26, 36, 48, 68)        # letter height in pixels. The two largest hold only amounts of money


class Font:
    def __init__(self, size):
        with open("%swick%d.bin" % (FOLDER, size), "rb") as f:
            self.height, n, low, high = f.read(4)
            letters, widths = f.read(n), f.read(n)
            self.place, x = {}, 0
            for i in range(n):
                self.place[letters[i]] = (x, widths[i])
                x += widths[i]
            self.strip = displayio.Bitmap(low + 256 * high, self.height, 4)
            bitmaptools.readinto(self.strip, f, 2)

    def find(self, c):
        return self.place.get(ord(c)) or self.place.get(63)         # an unknown letter shows as a question mark

    def width(self, s):
        """None when this size lacks one of the letters."""
        w = 0
        for c in s:
            p = self.find(c)
            if p is None:
                return None
            w += p[1]
        return w


FONTS = {}


def load():
    """All at once and at the start, while the memory is still in one piece."""
    for size in SIZES:
        FONTS[size] = Font(size)


def fit(s, size, room):
    """Text that is too wide gets a smaller size, never a cut number."""
    for z in reversed(SIZES):
        if z <= size:
            w = FONTS[z].width(s)
            if w is not None and w <= room:
                return FONTS[z], w
    return FONTS[SIZES[0]], FONTS[SIZES[0]].width(s)


def shades(colour, back):
    p = displayio.Palette(4)
    for i in range(4):
        c = 0
        for k in (16, 8, 0):
            a, b = (back >> k) & 255, (colour >> k) & 255
            c |= (a + (b - a) * i // 3) << k
        p[i] = c
    p.make_transparent(0)
    return p


class Text(displayio.Group):
    """One line. x is its left edge, or its right edge with right=True. y is the bottom of the capitals."""

    def __init__(self, s, x, y, size, colour, right=False, room=304, back=0):
        super().__init__()
        self.at, self.size, self.right, self.room, self.back = (x, y), size, right, room, back
        self.palette = shades(colour, back)
        self.tile = None
        self.text = ""
        self.write(s)

    def write(self, s):
        self.text = s
        if self.tile is not None:
            self.pop()
            self.tile = None
        self.width = 0
        if not s:
            return
        font, w = fit(s, self.size, self.room)
        b, x = displayio.Bitmap(max(1, w), font.height, 4), 0
        for c in s:
            at, wide = font.find(c)
            bitmaptools.blit(b, font.strip, x, 0, x1=at, x2=at + wide)
            x += wide
        self.width = w
        self.tile = displayio.TileGrid(b, pixel_shader=self.palette, x=self.at[0] - (w if self.right else 0), y=self.at[1] - int(font.height * 0.84 / 1.08 + 0.5))
        self.append(self.tile)

    def paint(self, colour):
        self.palette = shades(colour, self.back)
        if self.tile is not None:
            self.tile.pixel_shader = self.palette
