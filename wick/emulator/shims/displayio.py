"""The part of displayio that Wick uses, drawn with Pillow. Same rules: whole scales, palettes, tiles."""
from PIL import Image


class Bitmap:
    def __init__(self, width, height, value_count):
        self.width, self.height = width, height
        self.image = Image.new("L", (width, height), 0)

    def __setitem__(self, k, v):
        self.image.putpixel(k if isinstance(k, tuple) else (k % self.width, k // self.width), v)

    def __getitem__(self, k):
        return self.image.getpixel(k if isinstance(k, tuple) else (k % self.width, k // self.width))


class Palette:
    def __init__(self, n):
        self.c, self.clear = [0] * n, set()

    def __setitem__(self, i, v):
        self.c[i] = v

    def __getitem__(self, i):
        return self.c[i]

    def __len__(self):
        return len(self.c)

    def make_transparent(self, i):
        self.clear.add(i)

    def make_opaque(self, i):
        self.clear.discard(i)


class TileGrid:
    def __init__(self, bitmap, *, pixel_shader, width=1, height=1, tile_width=None, tile_height=None, default_tile=0, x=0, y=0):
        self.bitmap, self.pixel_shader, self.x, self.y, self.tile = bitmap, pixel_shader, x, y, default_tile
        self.tw, self.th = tile_width or bitmap.width, tile_height or bitmap.height

    def draw(self, target, x, y, scale):
        cols = self.bitmap.width // self.tw
        cx, cy = self.tile % cols * self.tw, self.tile // cols * self.th
        part = self.bitmap.image.crop((cx, cy, cx + self.tw, cy + self.th))
        size, at = (self.tw * scale, self.th * scale), (x + self.x * scale, y + self.y * scale)
        for i, colour in enumerate(self.pixel_shader.c):
            if i in self.pixel_shader.clear:
                continue
            mask = part.point([255 if v == i else 0 for v in range(256)])
            target.paste(((colour >> 16) & 255, (colour >> 8) & 255, colour & 255), (*at, at[0] + size[0], at[1] + size[1]), mask.resize(size, Image.NEAREST))


class Group:
    def __init__(self, *, scale=1, x=0, y=0):
        self._scale, self.x, self.y, self.hidden, self._items = scale, x, y, False, []      # not through the property: Label replaces it

    @property
    def scale(self):
        return self._scale

    @scale.setter
    def scale(self, v):
        self._scale = v

    def _check(self, item):
        if not isinstance(item, (Group, TileGrid)):
            raise ValueError("Layer must be a Group or TileGrid subclass")
        if getattr(item, "_parent", None) is not None:
            raise ValueError("Layer already in a group")

    def append(self, item):
        self.insert(len(self._items), item)

    def insert(self, i, item):
        self._check(item)
        item._parent = self
        self._items.insert(i, item)

    def pop(self, i=-1):
        x = self._items.pop(i)
        x._parent = None
        return x

    def __setitem__(self, i, item):
        self._check(item)
        self._items[i]._parent = None
        item._parent = self
        self._items[i] = item

    def __getitem__(self, i):
        return self._items[i]

    def __len__(self):
        return len(self._items)

    def __iter__(self):
        return iter(self._items)

    def draw(self, target, x, y, scale):
        for i in self._items:
            i.draw(target, x + self.x * scale, y + self.y * scale, scale * self._scale)
