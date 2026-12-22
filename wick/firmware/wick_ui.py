"""Screens for the 320 x 170 display. One pixel is 0.1335 mm, so text at scale 2 has capitals about 2.4 mm high."""
import displayio
import terminalio
from adafruit_display_text import label

W, H = 320, 170
BLACK, WHITE, GREY, GREEN, RED, AMBER, BLUE = 0x000000, 0xFFFFFF, 0xA8A8A8, 0x40FF70, 0xFF5050, 0xFFB000, 0x70B0FF
TONES = {"": WHITE, "good": GREEN, "bad": RED, "warn": AMBER, "info": BLUE, "dim": GREY}

FACES = {   # rectangles x, y, w, h for the idle face, on a 40 x 14 grid
    "bar": ((6, 5, 12, 3), (22, 5, 12, 3)), "slits": ((8, 6, 9, 2), (10, 5, 5, 1), (23, 6, 9, 2), (25, 5, 5, 1)),
    "dots": ((10, 3, 6, 8), (24, 3, 6, 8), (17, 11, 6, 2)), "pixels": ((9, 3, 5, 7), (26, 3, 5, 7), (16, 12, 8, 1)),
    "cat": ((8, 7, 2, 2), (10, 5, 4, 2), (14, 7, 2, 2), (24, 7, 2, 2), (26, 5, 4, 2), (30, 7, 2, 2), (19, 10, 2, 1)),
    "dragon": ((8, 4, 9, 6), (23, 4, 9, 6), (4, 1, 4, 3), (32, 1, 4, 3)),
}


def rect(x, y, w, h, colour):
    p = displayio.Palette(1)
    p[0] = colour
    return displayio.TileGrid(displayio.Bitmap(w, h, 1), pixel_shader=p, x=x, y=y)


def fit(text, scale):
    """Text that is too wide gets a smaller size, never a cut number."""
    while scale > 1 and len(text) * 6 * scale > W - 8:
        scale -= 1
    return scale


def text(s, x, y, scale, colour, right=False):
    scale = fit(s, scale)
    lab = label.Label(terminalio.FONT, text=s, color=colour, scale=scale)
    lab.anchor_point = (1.0, 0.0) if right else (0.0, 0.0)
    lab.anchored_position = (x, y)
    return lab


class UI:
    def __init__(self, display, model):
        self.display, self.model = display, model
        self.shown = None
        self.bar = None

    def begin(self, badge, state, tone):
        """The status line is on every screen: PAPER or LIVE at the left, the state in words at the right."""
        g = displayio.Group()
        g.append(rect(0, 0, W, 26, 0xC00000 if badge == "LIVE" else 0x203040))
        g.append(text(badge or "NO LINK", 4, 1, 2, WHITE))
        g.append(text(state, W - 4, 1, 2, TONES.get(tone, WHITE), right=True))
        return g

    def show(self, g):
        self.display.root_group = g
        self.display.refresh()

    def once(self, key):
        """True when this screen is new. Drawing takes time, so an unchanged screen is left alone."""
        if key == self.shown:
            return False
        self.shown = key
        self.bar = None
        return True

    def card(self, badge, state, tone, c):
        """title and big line up to scale 3, then up to three lines and a footer at scale 2."""
        if not self.once(("card", badge, state, repr(c))):
            return
        g = self.begin(badge, state, tone)
        y = 28
        for k in ("title", "big"):
            if c.get(k):
                g.append(text(c[k], 4, y, 3, TONES.get(c.get(k + "_tone", ""), WHITE)))
                y += 35
        for s in c.get("lines", ())[:3]:
            if y > 122:
                break
            g.append(text(s, 4, y, 2, GREY))
            y += 22
        if c.get("foot"):
            g.append(text(c["foot"], 4, 145, 2, self.model["accent"]))
        self.show(g)

    def preview(self, badge, state, tone, p, seconds, locked):
        """Every field that the approval covers is on this one screen."""
        if self.once(("preview", badge, state, p["id"])):
            g = self.begin(badge, state, tone)
            side = GREEN if p["side"] == "BUY" else AMBER
            g.append(text(p["side"] + " " + p["symbol"], 4, 28, 3, side))
            g.append(text(p["qty"] + " @ " + p["price"], 4, 65, 2, WHITE))
            g.append(text(p["type"] + "  FEE " + p["fee"], 4, 88, 2, WHITE))
            g.append(text("TOTAL " + p["total"], 4, 110, 3, WHITE))
            self.foot = text("", 4, 147, 2, self.model["accent"])
            g.append(self.foot)
            self.bar = rect(0, 0, W, 24, GREEN)
            self.bar.x, self.bar.y = -W, 146
            g.insert(len(g) - 1, self.bar)
            self.left = None
            self.show(g)
        if (seconds, locked) != self.left:
            self.left = (seconds, locked)
            self.foot.text = "EXPIRED. TURN THE DIAL" if seconds <= 0 else "FIRST HOLD PAUSE 1 SEC" if locked else "HOLD DIAL TO APPROVE %d" % seconds
            self.display.refresh()

    def hold(self, part):
        if self.bar is not None:
            x = int(W * part) - W
            if x != self.bar.x:
                self.bar.x = x
                self.foot.color = BLACK if part > 0.4 else self.model["accent"]
                self.display.refresh()

    def idle(self, badge, state, tone, line, foot):
        if not self.once(("idle", badge, state, line, foot)):
            return
        g = self.begin(badge, state, tone)
        for x, y, w, h in FACES[self.model["face"]]:
            g.append(rect(40 + x * 6, 34 + y * 5, w * 6, h * 5, self.model["accent"]))
        g.append(text(line, 4, 112, 2, WHITE))
        g.append(text(foot, 4, 145, 2, self.model["accent"]))
        self.show(g)
