"""Low sloped console used by Keycap Cat (keyboard) and Vault Drake (stone plinth).

Display and Pause key sit on the front slope, the dial on the deck. The coloured
base pan is the service cover and carries the controller.
"""
from . import sculpt as S
from .common import *  # noqa: F401,F403
from .common import FLOOR, LED_POCKET, M3_CLR, M3_HEAD, M3_TAP, PANEL
from .geo import *  # noqa: F401,F403
from .sculpt import exact

BACK = 46.0
SI, CO = math.sin(math.radians(BACK)), math.cos(math.radians(BACK))
SLOPE = 34.0                        # length of the front slope
Y0, Z1 = -50.0, 9.0                 # front edge, foot of the slope
DECK_Z = round(Z1 + SLOPE * CO, 1)
Y_EDGE, Y_BACK = Y0 + SLOPE * SI, 46.0
OY, OZ = (Y0 + Y_EDGE) / 2, (Z1 + DECK_Z) / 2
PAN = 6.0                           # height of the base pan


class Console:
    """style "round" gives soft moulded edges, "stone" gives broad cut bevels."""

    def __init__(self, half=62.0, style="round", dial_xy=(44, -10), tray_x=-12.0, lcd_x=-30.0, pause_x=44.0, corner=14.0, top_in=4.0, pause_y=0.0, lcd_y=0.0):
        front = tilt_loc((0, OY, OZ), BACK)
        self.front = front
        self.on = lambda x, y, z=0: front * cq.Location(V(x, y, z))
        self.lcd, self.pause = self.on(lcd_x, lcd_y), self.on(pause_x, pause_y)
        self.dial = DECK(dial_xy[0], dial_xy[1], DECK_Z)
        self.tray = cq.Location(V(tray_x, Y_BACK - PANEL - 1.6, FLOOR))
        self.half, self.style, self.corner, self.top_in = half, style, corner, top_in
        q = half - 6.5
        self.screws = [(-q, Y0 + 13), (q - 1, Y0 + 11), (-q, Y_BACK - 9.5), (q, Y_BACK - 9.5)] if style == "round" else [(-q + 3, Y0 + 14), (q - 17, Y0 + 15), (-q + 1, Y_BACK - 14), (q - 1, Y_BACK - 14)]

    def outer(self, g=0.0, low=0.0):
        h, t = self.half, self.top_in
        if self.style == "round":
            r = 4.0
            yb, zt = Y0 + r, DECK_Z - r
            zb, yt = OZ + (CO * (yb - OY) - r) / SI, OY + (r + SI * (zt - OZ)) / CO       # balls that touch the slope
            pts = [(sx * (h - r), y, z) for sx in (-1, 1) for y, z in ((yb, 4.0), (yb, zb), (Y_BACK - r, 4.0))]
            pts += [(sx * (h - r - t), y, DECK_Z - r) for sx in (-1, 1) for y in (yt, Y_BACK - r - 1)]
            return S.rhull(pts, r + g, 48)
        cl, cr = self.corner if isinstance(self.corner, tuple) else (self.corner, self.corner)
        pts = [(sx * x, y, z) for sx, c in ((-1, cl), (1, cr)) for x, y, z in (
            (h - c, Y0, 0), (h, Y0 + c, 0), (h, Y_BACK - c, 0), (h - c, Y_BACK, 0), (h - c, Y0, Z1), (h, Y0 + c, Z1), (h, Y_BACK - c, Z1), (h - c, Y_BACK, Z1),
            (h - c - t, Y_EDGE, DECK_Z), (h - t - 2, Y_EDGE + c, DECK_Z), (h - t - 2, Y_BACK - c - 1, DECK_Z), (h - c - t, Y_BACK - 3, DECK_Z))]
        return S.block(pts, 1.6 if g == 0 else 0, g)

    def body(self, adds=(), cuts=(), lined=False):
        o = self.outer()
        cav = self.outer(-PANEL)
        s = o - cav
        up = S.boxm(-90, 90, -90, 90, PAN, 90)
        inside = self.outer(-0.8)
        posts = [S.md.Manifold.batch_hull([S.cylm((x, y, PAN), (0, 0, 1), 4.0, 11), S.cylm((x * 1.1, y, PAN), (0, 0, 1), 3, 14)]) for x, y in self.screws]
        s = S.add(s, *[p ^ inside for p in posts], exact(lcd_ribs(self.lcd)) ^ inside, exact(dial_ribs(self.dial)) ^ inside, exact(pause_add(self.pause)) ^ inside, *adds)
        s = S.sub(s ^ up, exact((lcd_cuts_lined if lined else lcd_cuts)(self.lcd)), exact(dial_cuts(self.dial)), exact(pause_cuts(self.pause)),
                  *[S.cylm((x, y, PAN - 1), (0, 0, 1), M3_TAP / 2, 11) for x, y in self.screws], exact(usb_cut(self.tray, 12)), *cuts)
        return S.keep(s)

    def cover(self, inset=1.0):
        """Base pan: floor with a low rim, screws from below."""
        pan = self.outer(-inset)
        low = S.boxm(-90, 90, -90, 90, 0.0, PAN - 0.15)
        pan = pan.translate((0, 0, -1.2)) ^ low if self.style == "round" else pan ^ low
        cav = self.outer(-PANEL - 0.4).translate((0, 0, -2)) ^ S.boxm(-90, 90, -90, 90, FLOOR, 90)
        s = S.add(pan - cav, *[S.cylm((x, y, 0), (0, 0, 1), 5.0, PAN - 0.15) ^ pan for x, y in self.screws])
        s = S.sub(s, *[S.cylm((x, y, -1), (0, 0, 1), M3_CLR / 2, 12) for x, y in self.screws], *[S.cylm((x, y, -1), (0, 0, 1), M3_HEAD / 2 + 0.2, 3.4) for x, y in self.screws],
                  exact(carrier_floor_holes(self.tray)), exact(usb_cut(self.tray, 12)))
        return S.keep(s)

    def deck_led(self, x, y):
        """Ring under the deck for one LED that shines up. Returns ring, cuts, led."""
        z = DECK_Z - PANEL
        ringp = S.cylm((x, y, z + 0.2), (0, 0, -1), LED_POCKET / 2 + 1.2, 3.4)
        c = [S.cylm((x, y, z), (0, 0, -1), LED_POCKET / 2, 6), S.cylm((x, y, z - 1), (0, 0, 1), 4.6, 6)]
        return ringp, c, ((x, y, z - 0.05), (0, 0, -1))
