"""Sloped console used by Keycap Cat (keyboard) and Vault Drake (plinth).

The display and the Pause key sit on the front slope, the dial on the deck.
"""
from .common import *
from .geo import *

BACK = 35.0
OY, OZ = -34.5, 20.5
S, C = math.sin(math.radians(BACK)), math.cos(math.radians(BACK))
DECK_Z = 39.0
LY1, LY0 = (DECK_Z - OZ) / C, (4.0 - OZ) / C     # slope from z = 4 up to the deck
Y_FRONT, Y_EDGE, Y_BACK = OY + LY0 * S, OY + LY1 * S, 46.0


class Console:
    def __init__(self, half=52.0, corner=8.0, deck_in=2.0, dial_xy=(35, -4), tray_x=-4.0, lcd_x=-14.0, pause_x=28.0, sq=0.0):
        self.lcd = tilt_loc((lcd_x, OY, OZ), BACK)
        self.pause = tilt_loc((pause_x, OY, OZ), BACK) * cq.Location(V(0, sq, 0))
        self.dial = DECK(dial_xy[0], dial_xy[1], DECK_Z)
        self.tray = cq.Location(V(tray_x, Y_BACK - PANEL - 0.6, FLOOR))
        h, c, d = half, corner, deck_in
        self.foot = [(-h, Y_FRONT + c), (-h + c, Y_FRONT), (h - c, Y_FRONT), (h, Y_FRONT + c),
                     (h, Y_BACK - c), (h - c, Y_BACK), (-h + c, Y_BACK), (-h, Y_BACK - c)]
        top = [(-h + d + c * .4, Y_EDGE), (h - d - c * .4, Y_EDGE), (h - d, Y_EDGE + c * .6), (h - d, Y_BACK - c),
               (h - c - d, Y_BACK - d * 0), (-h + c + d, Y_BACK - d * 0), (-h + d, Y_BACK - c), (-h + d, Y_EDGE + c * .6)]
        self.pts = [(x, y, z) for x, y in self.foot for z in (0.0, 4.0)] + [(x, y, DECK_Z) for x, y in top]
        self.inner = inset_poly(self.foot, PANEL)
        q = half - 9.0
        self.screws = [(13.8, Y_FRONT + 12.5), (q + 1.5, Y_FRONT + 14), (-q - 1, Y_BACK - 9.5), (q + 1, Y_BACK - 9.5)]

    def outer(self, g=0.0):
        return hull(self.pts, g)

    def body(self, adds=(), cuts=()):
        cav = fuse(self.outer(-PANEL), prism(self.inner, -1, 4.0))
        s = cut(self.outer(), cav)
        inside = self.outer(-0.8)
        posts = lid_bosses(self.screws, 9.0)
        webs = [box(min(x, x * 1.2), max(x, x * 1.2), y - 1.2, y + 1.2, FLOOR, FLOOR + 9) for x, y in self.screws[1:]]
        webs.append(box(12.6, 15, Y_FRONT + 1, Y_FRONT + 12, FLOOR, FLOOR + 5))
        s = fuse(s, *[common(a, inside) for a in (posts, *webs)], lcd_ribs(self.lcd), dial_ribs(self.dial), pause_add(self.pause), *adds)
        s = cut(s, lcd_cuts(self.lcd), dial_cuts(self.dial), pause_cuts(self.pause), lid_taps(self.screws, 9.0),
                usb_cut(self.tray), box(-60, 60, -60, 60, -5, 0), *cuts)
        return solid_only(s)

    def cover(self):
        return lid(self.inner, self.screws, self.tray)

    def deck_led(self, x, y):
        """Ring under the deck for one LED that shines up. Returns ring, cut, led."""
        z = DECK_Z - PANEL
        ringp = cyl((x, y, z + 0.2), (0, 0, -1), LED_POCKET / 2 + 1.2, 3.4)
        c = [cyl((x, y, z), (0, 0, -1), LED_POCKET / 2, 6), cyl((x, y, z - 1), (0, 0, 1), 4.2, 6)]
        return ringp, c, ((x, y, z - 0.05), (0, 0, -1))
