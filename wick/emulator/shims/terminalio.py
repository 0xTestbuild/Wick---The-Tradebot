"""The built in font of the Feather RP2040 build: Terminus 6 x 12, read from the same file CircuitPython is built from."""
from pathlib import Path

from displayio import Bitmap
from fontio import Glyph

W, H, DESCENT = 6, 12, 2


class _Font:
    def __init__(self, path):
        rows, code, bbx, bits = {}, None, None, None
        for ln in Path(path).read_text(encoding="latin-1").splitlines():
            k, *v = ln.split() or [""]
            if k == "ENCODING":
                code = int(v[0])
            elif k == "BBX":
                bbx = [int(x) for x in v]
            elif k == "BITMAP":
                bits = []
            elif k == "ENDCHAR":
                if 32 <= code < 127:
                    rows[code] = (bbx, bits)
                bits = None
            elif bits is not None:
                bits.append(int(k, 16))
        self.bitmap = Bitmap(W * 95, H, 2)
        for code, ((w, h, x0, y0), b) in rows.items():
            top = H - DESCENT - (y0 + h)
            for y, r in enumerate(b):
                for x in range(w):
                    if r & (128 >> x):
                        self.bitmap[(code - 32) * W + x0 + x, top + y] = 1

    def get_bounding_box(self):
        return (W, H)

    def get_glyph(self, code):
        return Glyph(self.bitmap, code - 32, W, H, 0, -DESCENT, W, 0) if 32 <= code < 127 else None


FONT = _Font(Path(__file__).parents[1] / "fonts" / "ter-u12n.bdf")
