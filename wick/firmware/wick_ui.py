"""Screens for the 320 x 170 display. One pixel is 0.1335 mm, so capitals of size 20 are about 2 mm high."""
import displayio
import wick_text
from wick_text import Text

W, H, EDGE = 320, 170, 8
BLACK, WHITE, GREY, GREEN, RED, AMBER, BLUE = 0x000000, 0xFFFFFF, 0xB4B8BE, 0x5CF08C, 0xFF7058, 0xFFB52E, 0x7CB8FF
TONES = {"": WHITE, "good": GREEN, "bad": RED, "warn": AMBER, "info": BLUE, "dim": GREY}
NAMES = {"PAPER": "SIM"}       # simulated money is called SIM on the robot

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


def tag(word, colour):
    """A small word in a rounded outline at the top right. LIVE is a filled red block, so it can't be mistaken for SIM."""
    t = Text(word, W - EDGE - 9, 23, 15, WHITE if word == "LIVE" else colour, right=True, back=0xC00000 if word == "LIVE" else BLACK)
    w, h = t.width + 18, 23
    b = displayio.Bitmap(w, h, 2)
    for y in range(h):
        d = min(y, h - 1 - y)
        cut = (6, 4, 3, 2, 1, 1)[d] if d < 6 else 0
        if word == "LIVE":
            for x in range(cut, w - cut):
                b[x, y] = 1
        else:
            edge = (w, 5, 3, 2, 2, 2)[d] if d < 6 else 2
            for x in range(cut, min(w - cut, cut + edge)):
                b[x, y] = b[w - 1 - x, y] = 1
    p = displayio.Palette(2)
    p[1] = 0xC00000 if word == "LIVE" else colour
    p.make_transparent(0)
    return displayio.TileGrid(b, pixel_shader=p, x=W - EDGE - w, y=6), t


class UI:
    def __init__(self, display, model):
        self.display, self.model = display, model
        self.shown = None
        self.bar = None
        wick_text.load()

    def begin(self, badge, left, colour):
        """The top line is on every screen: the state in words at the left, SIM or LIVE at the right."""
        g = displayio.Group()
        if badge:                               # without a link it isn't known, and the state says NO LINK
            for x in tag(NAMES.get(badge, badge), GREEN):
                g.append(x)
        g.append(Text(left, EDGE, 24, 20, colour, room=220))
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
        """Title, one big line, up to three lines and a footer."""
        if not self.once(("card", badge, state, repr(c))):
            return
        g = self.begin(badge, state, TONES.get(tone, WHITE))
        title = TONES.get(c.get("title_tone", ""), WHITE)
        if c.get("big"):
            g.append(Text(c.get("title", ""), EDGE, 55, 26, title))
            g.append(Text(c["big"], EDGE, 92, 36, TONES.get(c.get("big_tone", ""), WHITE)))
            y, step, most = 116, 22, 2
        else:
            g.append(Text(c.get("title", ""), EDGE, 64, 36, title))
            y, step, most = 91, 23, 3
        for s in c.get("lines", ())[:most]:
            g.append(Text(s, EDGE, y, 20, GREY))
            y += step
        if c.get("foot"):
            g.append(Text(c["foot"], EDGE, 162, 20, self.model["accent"]))
        self.show(g)

    def preview(self, badge, state, tone, p, seconds, locked):
        """Every field that the approval covers is on this one screen."""
        if self.once(("preview", badge, state, p["id"])):
            g = self.begin(badge, state, TONES.get(tone, WHITE))
            g.append(Text(p["side"] + " " + p["symbol"], EDGE, 61, 36, GREEN if p["side"] == "BUY" else AMBER))
            g.append(Text(p["qty"] + " @ " + p["price"], EDGE, 85, 20, WHITE))
            g.append(Text(p["type"] + "  FEE " + p["fee"], EDGE, 107, 20, WHITE))
            g.append(Text("TOTAL " + p["total"], EDGE, 134, 26, WHITE))
            self.bar = rect(-W, 144, W, 26, GREEN)
            g.append(self.bar)
            self.foot = Text("", EDGE, 163, 20, self.model["accent"])
            g.append(self.foot)
            self.left = None
            self.show(g)
        if (seconds, locked) != self.left:
            self.left = (seconds, locked)
            self.foot.write("EXPIRED. TURN THE DIAL" if seconds <= 0 else "FIRST HOLD PAUSE 1 SEC" if locked else "HOLD DIAL TO APPROVE %d" % seconds)
            self.display.refresh()

    def hold(self, part):
        if self.bar is not None:
            x = int(W * part) - W
            if x != self.bar.x:
                self.bar.x = x
                self.foot.paint(BLACK if part > 0.4 else self.model["accent"])
                self.display.refresh()

    def home(self, badge, state, tone, c, line):
        """What the owner sees most of the day: the open profit or loss, large. The state stays in words at the bottom right."""
        if not self.once(("home", badge, state, repr(c), line)):
            return
        g = self.begin(badge, c.get("label", ""), WHITE)
        if self.model["face"] == "pixels":
            for x, y in ((4, 0), (8, 0), (0, 4), (12, 4)):              # two small raised eyes
                for left in (178, 204):
                    g.append(rect(left + x, 10 + y, 4, 4, self.model["accent"]))
        g.append(Text(c["amount"], EDGE - 2, 109, 68, TONES.get(c.get("tone", ""), WHITE), room=W - 2 * EDGE + 4))
        end = Text(state, W - EDGE, 160, 20, TONES.get(tone, WHITE), right=True)
        g.append(Text(line, EDGE, 160, 20, GREY, room=W - 2 * EDGE - end.width - 12))
        g.append(end)
        self.show(g)

    def idle(self, badge, state, tone, line, foot):
        if not self.once(("idle", badge, state, line, foot)):
            return
        g = self.begin(badge, state, TONES.get(tone, WHITE))
        for x, y, w, h in FACES[self.model["face"]]:
            g.append(rect(40 + x * 6, 36 + y * 5, w * 6, h * 5, self.model["accent"]))
        g.append(Text(line, EDGE, 132, 26, WHITE))
        g.append(Text(foot, EDGE, 160, 20, self.model["accent"]))
        self.show(g)
