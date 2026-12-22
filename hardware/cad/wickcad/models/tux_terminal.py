"""Tux Terminal: the Linux penguin with a tiny terminal between its feet.

Tux was drawn by Larry Ewing (lewing@isc.tamu.edu) with The GIMP. This model is
a new three dimensional interpretation and keeps that credit.
"""
from ..common import *
from ..geo import *

BLACK, WHITE, GOLD, ORANGE, ICE, GREY = "#17181b", "#f1efe8", "#e2a81c", "#f29a1d", "#aef2dc", "#3b3f47"
CY, Z0, T = 11.0, 8.0, 3.0
PROFILE = [(40.6, 8), (41.6, 20), (41.0, 34), (38.6, 51), (33.4, 68), (27.8, 83), (25.4, 94), (25.6, 103), (23.4, 114), (17.6, 122.5), (9.5, 127.6)]
TOP = 129.6


def shape(g=0.0):
    """Body of revolution, moved out by g along its outline."""
    p = np.array(PROFILE + [(0, TOP)], float)
    d = np.gradient(p, axis=0)
    n = np.stack([-d[:, 1] * -1, -d[:, 0]], 1)
    n /= np.linalg.norm(n, axis=1)[:, None]
    n[-1] = (0, 1)
    q = p + n * g
    q[0] = (p[0][0] + g, Z0 - (0 if g >= 0 else 1))
    w = (cq.Workplane("XZ", origin=(0, CY, 0)).moveTo(0, q[0][1]).lineTo(*q[0])
         .spline([tuple(x) for x in q[1:]], tangents=[(0.1, 1), (-1, 0)], includeCurrent=True).close())
    return w.revolve(360, (0, 0, 0), (0, 1, 0)).val()


def oval(c, d, a, b, depth):
    """Upright oval prism that starts at c and runs along d."""
    d = np.asarray(d, float) / np.linalg.norm(d)
    u = np.cross(d, (0, 0, 1)); u /= np.linalg.norm(u)
    v = np.cross(u, d)
    pts = [np.asarray(c) + a * math.cos(t) * u + b * math.sin(t) * v for t in np.radians(np.arange(0, 360, 10))]
    return hull(pts + [q + d * depth for q in pts])


def build():
    r = Robot("tux_terminal", "Tux Terminal")
    lcd = tilt_loc((0, -32, 47.5), 18)
    at = lambda x, y, z=0: lcd * cq.Location(V(x, y, z))
    dial, pause = at(6, -24.6), at(-16, -26.2)
    n = nrm(lcd)
    tray = cq.Location(V(-1.5, 46.4, Z0))

    # ---- terminal box
    front = [(-32, 20.4), (-29, 23.4), (29, 23.4), (32, 20.4), (32, -39.6), (-32, -39.6)]
    fp = wpts(lcd, [(x, y, 0) for x, y in front])
    low = min(p[1] for p in fp)
    pts = fp + [np.array((sx * 32, low, Z0)) for sx in (-1, 1)] + [np.array((sx * x, -8.0, z)) for sx in (-1, 1) for x, z in ((32, Z0), (32, 63), (29, 66))]
    term_o = lambda g=0.0: hull(pts, g)
    cav = fuse(term_o(-PANEL), box(-29.5, 29.5, low + PANEL, -8, Z0 - 1, Z0 + 4))
    term = cut(term_o(), cav, box(-29.5, 29.5, -11, 0, Z0 - 1, 63))
    ts = [(27.6, -39.0), (-27.6, -39.0)]
    term = fuse(term, *[common(cyl((x, y, Z0), (0, 0, 1), 3.8, 11), term_o(-0.5)) for x, y in ts], common(fuse(lcd_ribs(lcd), dial_ribs(dial), pause_add(pause)), term_o()))
    floe_led = [((sx * 15, -23, 5.0), (0, 0, 1)) for sx in (-1, 1)]
    term = cut(term, lcd_cuts(lcd), dial_cuts(dial), pause_cuts(pause), *[cyl((x, y, Z0 - 1), (0, 0, 1), M3_TAP / 2, 10.5) for x, y in ts],
               *[cyl((p[0], p[1], Z0 - 1), (0, 0, 1), 7.2, 6) for p, d in floe_led])
    r.add("tux_terminal_box", solid_only(term), GREY, down=n, explode=(0, -44, 0), note="Print face down.")

    # ---- body
    bod = cut(shape(), shape(-T))
    bs = [(-30.5, 18), (31.8, -1.5), (-27, -8)]
    skin = shape(-0.8)
    bod = fuse(bod, *[common(fuse(cyl((x, y, Z0), (0, 0, 1), 3.9, 11), limb((x, y, Z0 + 11), 3.9, (x * 1.25, (y - CY) * 1.25 + CY, Z0 + 21), 1.0, 10)), skin) for x, y in bs])
    zone = lambda g=0.0: oval((0, -60, 66), (0, 1, 0), 25.5 + g, 27 + g, 66)
    ring_in = lambda out, inn: cut(shape(out), shape(inn))
    belly = common(ring_in(0.25, -1.6), zone())
    eyes = []
    for s in (-1, 1):
        d = np.array((-s * 0.30, 0.954, 0.0))
        c = np.array((s * 8.3, CY - 25.4 * 0.955 - 0.2, 105.5))
        eyes.append((s, c, d))
    half = lambda s: box(min(s * 0.45, s * 60), max(s * 0.45, s * 60), -60, 60, 0, 200)
    lens = lambda s, c, d, g=0.0, o=0.9, i=-1.6: common(ring_in(o, i), oval(c - d * 9, d, 7.2 + g, 10.2 + g, 18), half(s) if not g else box(-60, 60, -60, 60, 0, 200))
    pupil = lambda s, c, d, g=0.0: common(ring_in(1.3, 0.1 - g), oval(c - d * 9 + np.array((-s * 1.8, 0, -1.6)), d, 2.9 + g, 4.3 + g, 18))
    leds = [(tuple(c + d * 3.5), tuple(d)) for s, c, d in eyes]
    beak_u = lambda g=0.0: ell((0, -17.5, 93.6), (14.5, 12.5, 4.6), g, rx=4)
    beak_l = lambda g=0.0: ell((0, -16.0, 88.4), (11.0, 9.6, 3.6), g, rx=-6)
    bod = cut(bod, term_o(0.25), zone(0.15).intersect(ring_in(2, -1.75)), *[lens(s, c, d, 0.15, 3, -1.75) for s, c, d in eyes])
    # LED seats behind the eyes, loaded from the front
    seats = [common(cyl(c + d * 0.6, d, 8.1, 6.4), shape(-0.5)) for s, c, d in eyes]
    bod = fuse(bod, *[cut(x, *[lens(s, c, d, 0.15, 3, -1.75) for s, c, d in eyes]) for x in seats])
    bod = cut(bod, *[cyl(c - d * 2, d, 6.6, 8.3) for s, c, d in eyes], *[cyl(c, d, 3.2, 12) for s, c, d in eyes],
              cyl((0, -6, 91), (0, -1, 0), 2.1, 10), usb_cut(tray, 12), *[cyl((x, y, Z0 - 1), (0, 0, 1), M3_TAP / 2, 11) for x, y in bs])
    r.add("tux_body", solid_only(bod), BLACK, explode=(0, 14, 30), note="Print standing, open side down.")
    r.add("tux_belly", solid_only(cut(belly, term_o(0.25), beak_l(0.1), beak_u(0.1))), WHITE, down=(0, 0, -1), explode=(0, -30, 40), support="brim", note="Print standing on its lower edge.")
    for (s, c, d), nm in zip(eyes, ("left", "right")):
        r.add(f"tux_eye_{nm}", solid_only(cut(lens(s, c, d), pupil(s, c, d, 0.1), beak_u(0.15))), WHITE, material="translucent white PETG or PLA", down=tuple(d), explode=(0, -56, 30), note="Diffuser, covers the eye LED.")
        r.add(f"tux_pupil_{nm}", solid_only(pupil(s, c, d)), BLACK, down=tuple(d), explode=(0, -74, 30), note="Print flat, glue into the eye.")
    beak = cut(fuse(beak_u(), beak_l(), box(-8, 8, -17, -12, 88, 94)), shape(0.12))
    beak = fuse(beak, common(cyl((0, -8.6, 91), (0, -1, 0), 1.95, 8), box(-60, 60, -60, 60, 0, 200)))
    r.add("tux_beak", solid_only(beak), GOLD, down=(0, 1, 0), explode=(0, -46, 30), note="Print with the back on the plate. The pin centres it.")

    flip = lambda s, g=0.0: ell((s * 41.0, 5, 47), (6.6, 14.5, 25), g, ry=-s * 13, rx=-14)
    for s, nm in ((-1, "left"), (1, "right")):
        f = cut(flip(s), shape(0.1), term_o(0.3), box(-60, 60, -60, 60, 0, 25.5))
        r.add(f"tux_flipper_{nm}", solid_only(f), BLACK, down=(0, 0, -1), explode=(s * 34, 0, 30), note="Glue to the side of the body.")
    for s, nm in ((-1, "left"), (1, "right")):
        ft = [ell((s * 42.5, -14, 14), (11.0, 14, 9.5))]
        ft += [ell((s * x, y, 12.5), (5.4, 13, 6.4), rz=-s * a) for x, y, a in ((37.4, -36, -2), (43.6, -39, 6), (49.2, -33, 12))]
        ft.append(hull([(s * x, y, z) for x, y in ((34, -14), (52, -14), (36, -40), (50.5, -36), (44, -42)) for z in (Z0, 13.5)]))
        foot = common(fuse(*ft), box(-55, 55, -60, 60, Z0, 60))
        foot = cut(foot, shape(0.2), term_o(0.2), cyl((s * 43, -30, Z0 - 1), (0, 0, 1), M3_TAP / 2, 10.5))
        r.add(f"tux_foot_{nm}", solid_only(foot), ORANGE, explode=(s * 24, -26, 8), note="Print flat on the sole.")

    # ---- ice floe: base plate, light guide and service cover in one
    out = [(-55, -22), (-48, -47), (-20, -53.5), (12, -51), (41, -54), (55, -30), (52, 2), (55, 27), (38, 47), (10, 54), (-24, 51), (-49, 38), (-53, 8)]
    floe = hull([(x, y, 2.2) for x, y in out] + [(x * 0.95, y * 0.95, 0) for x, y in out] + [(x * 0.975, y * 0.975, Z0) for x, y in out])
    heads = [(x, y) for x, y in ts + bs + [(43, -30), (-43, -30)]] + [tuple(wpt(tray, (x, y, 0))[:2]) for x, y in CARRIER_SCREWS]
    floe = cut(floe, *[led_pocket(p, d, 4) for p, d in floe_led], *[cyl((x, y, -1), (0, 0, 1), M3_CLR / 2, 12) for x, y in heads],
               *[cyl((x, y, -1), (0, 0, 1), M3_HEAD / 2 + 0.2, 1 + Z0 - 3.0) for x, y in heads],
               box(-15, 15, -24.5, -21.5, 6, 9))
    r.add("tux_ice_floe", solid_only(floe), ICE, material="translucent PETG or PLA", explode=(0, 0, -44), note="Print flat. Service cover: seven screws from below open the robot.")
    leds = leds + floe_led
    fit_core(r, lcd, dial, pause, tray, leds, knob(10.4, 15, 36, 0.6, 0.0, 0.7), GOLD, GREY,
             ex=dict(lcd=(0, -22, 0), clamp=(0, -8, 0), dial=(0, -22, 0), pause=(0, -66, 0), cap=(0, -84, 0), knob=(0, -84, 0), tray=(0, 10, -14), led0=(0, -42, 30), led1=(0, -42, 30), led2=(0, 0, -30), led3=(0, 0, -30)))
    r.info.update(leds=leds, face=18, usb=tray)
    return r
