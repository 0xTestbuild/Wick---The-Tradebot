"""Shared electronics, mounts and small parts of all six robots.

The numbers under "Bought parts" come from the makers' drawings, see
hardware/docs/PRINT_AND_BUILD.md for the links. Change them here only.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cadquery as cq

from . import sculpt as S
from .geo import *  # noqa: F401,F403
from .geo import V, common, tilt_loc, wpt, box, cone, cut, cyl, fuse, hull, inset_poly, math, prism

# ---------------------------------------------------------------- print rules
WALL = 2.4          # six lines of a 0.4 mm nozzle
PANEL = 2.5         # wall that carries display and dial
FIT = 0.20          # gap per side between an inlay and its pocket
LID = 0.25          # gap per side around a service cover
FLOOR = 2.5
FOOT = 3.0          # bought stick-on rubber feet under the base
M3_TAP, M3_CLR, M3_HEAD = 2.6, 3.4, 6.2
M25_TAP, M25_CLR = 2.1, 2.8
M2_CLR = 2.3

# ---------------------------------------------------------------- bought parts
# Waveshare 1.9inch LCD Module, landscape, origin = centre of the active area
LCD_X0, LCD_X1, LCD_Y = -27.61, 23.59, 13.65
LCD_WIN = (43.4, 23.4)
LCD_TIP = 6.0       # glass face to the tip of the M2 standoffs (maker's STEP file)
LCD_POSTS = [(-24.81, 10.85), (20.79, 10.85), (-24.81, -10.85), (20.79, -10.85)]
CLAMP_POSTS = [(27.2, 9.0), (27.2, -9.0)]
# Adafruit 5880 dial board
DIAL_PCB, DIAL_BODY, DIAL_HOLE = 25.4, 6.5, 7.4
SHAFT_TIP = 21.5
# Kailh MX switch
MX_HOLE, MX_PLATE, MX_WELL, MX_SINK = 14.0, 1.5, 18.8, 6.5
# Flora NeoPixel disc
LED_D, LED_T, LED_POCKET = 12.7, 2.5, 13.1
# Feather RP2040
FEATHER_L, FEATHER_W, FEATHER_Z = 50.8, 22.86, 2.0 + 4.0
USB_Z = FEATHER_Z + 1.6 + 1.6   # plug centre above the floor of the body
USB_W, USB_H = 13.5, 8.0


@dataclass
class Part:
    name: str
    shape: object
    color: str
    material: str = "PLA or PETG, matte"
    down: tuple = (0, 0, -1)        # model direction that faces the print bed
    explode: tuple = (0, 0, 0)
    shared: bool = False
    qty: int = 1
    support: str = "none"
    note: str = ""


@dataclass
class Robot:
    key: str
    title: str
    parts: list = field(default_factory=list)
    electronics: list = field(default_factory=list)   # (name, shape, colour, explode)
    info: dict = field(default_factory=dict)

    def add(self, *a, **k):
        self.parts.append(Part(*a, **k))

    def elec(self, name, shape, color, explode=(0, 0, 0)):
        self.electronics.append((name, shape, color, explode))


# ---------------------------------------------------------------- display
def lcd_ribs(loc):
    """Hook for the left edge of the module, locating ribs, two clamp posts on the right."""
    z1, z0 = -PANEL + 0.3, -PANEL - 3.0
    x0, x1, y = LCD_X0 - 0.35, LCD_X1 + 0.35, LCD_Y + 0.35
    r = 1.2
    ribs = [box(x0 - r, x0, -10, 10, -PANEL - 5.2, z1), box(x0 - 0.2, x0 + 1.35, -8, 8, -PANEL - 5.2, -PANEL - 3.75),
            box(-16, 12, y, y + r, z0, z1), box(-20, -8, -y - r, -y, z0, z1)]
    for p in CLAMP_POSTS:
        ribs.append(cyl((*p, z1), (0, 0, -1), 2.9, LCD_TIP - 0.1 + 0.3))
    return fuse(*ribs).moved(loc)


def lcd_cuts(loc):
    """Window with a 45 degree bezel, plus pilot holes in the clamp posts."""
    w, h = LCD_WIN[0] / 2, LCD_WIN[1] / 2
    a, b = 0.6, PANEL + 0.4 - 0.6
    win = [box(-w, w, -h, h, -PANEL - 0.2, 0.5),
           hull([(sx * (w + e), sy * (h + e), z) for sx in (-1, 1) for sy in (-1, 1)
                 for e, z in ((0, -b), (b + a, a))])]
    win += [cyl((*p, -PANEL - LCD_TIP - 1), (0, 0, 1), M25_TAP / 2, LCD_TIP + 1.4) for p in CLAMP_POSTS]
    return fuse(*win).moved(loc)


LINED = (-23.9, 22.35, 12.35)       # wider window that takes a black liner


def lcd_cuts_lined(loc):
    x0, x1, h = LINED
    return fuse(box(x0, x1, -h, h, -PANEL - 0.2, 0.5), *[cyl((*p, -PANEL - LCD_TIP - 1), (0, 0, 1), M25_TAP / 2, LCD_TIP + 1.4) for p in CLAMP_POSTS]).moved(loc)


def lcd_liner(loc, w, h, r=3.0, sunk=1.2, proud=0.35):
    """Gloss black frame that also lines the window, so no shell colour shows beside the glass."""
    x0, x1, b = LINED
    rr = [(sx * (w - r) + r * math.cos(a), sy * (h - r) + r * math.sin(a)) for sx, sy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)) for a in np.radians(a0 + np.linspace(0, 90, 9))]
    s = S.hullm([(*p, z) for p in rr for z in (-sunk, proud - 0.3)] + [(p[0] * 0.988, p[1] * 0.98, proud) for p in rr]) + S.boxm(x0 + 0.06, x1 - 0.06, -b + 0.06, b - 0.06, -PANEL, 0)
    win = S.hullm([(sx * (21.6 + e), sy * (11.6 + e), z) for sx in (-1, 1) for sy in (-1, 1) for e, z in ((0, -4), (0, -0.7), (1.4, 0.5))])
    return S.place(S.loc4(loc), s - win)


def lcd_room(loc, bend=6.0):
    """Free space the module, its plug and the cable bend need behind the panel."""
    return fuse(box(LCD_X0 - 1.7, LCD_X1 + 7.2, -LCD_Y - 1.0, LCD_Y + 1.0, -PANEL - LCD_TIP - 3.3, -PANEL),
                box(-18, 26, -10, 10, -PANEL - 7 - bend, -PANEL)).moved(loc)


def lcd_clamp():
    """C shaped clamp for the right edge. The cable leaves through its open middle."""
    t = 3.0
    s = cut(prism([(17.6, -13.2), (27.5, -13.2), (30.2, -10.6), (30.2, 10.6), (27.5, 13.2), (17.6, 13.2)], 0, t), box(10, 24.6, -6.4, 6.4, -1, t + 1))
    holes = [cyl((x, y, -1), (0, 0, 1), M2_CLR / 2, t + 2) for x, y in LCD_POSTS if x > 0]
    holes += [cyl((*p, -1), (0, 0, 1), M25_CLR / 2, t + 2) for p in CLAMP_POSTS]
    return cut(s, *holes)


def lcd_mock(loc):
    z = -PANEL - 0.02
    m = [box(-27.61, 23.59, -13.65, 13.65, z - 3.5, z - 1.9)]
    m += [cyl((x, y, z - 3.5), (0, 0, -1), 1.75, 2.5) for x, y in LCD_POSTS]
    m += [box(10, 15.2, -7.9, 8.2, z - 7, z - 3.5), box(-15.1, -10.9, -7.4, 7.4, z - 7, z - 3.5)]
    glass = box(-27.3, 22.85, -12.9, 12.9, z - 1.9, z)
    return fuse(*m).moved(loc), glass.moved(loc)


# ---------------------------------------------------------------- dial
def dial_cuts(loc):
    return cyl((0, 0, -PANEL - 1), (0, 0, 1), DIAL_HOLE / 2, PANEL + 3).moved(loc)


def dial_ribs(loc):
    """Two small ribs that stop the encoder body from turning."""
    a = DIAL_PCB / 2
    return fuse(*[box(-5, 5, s * 6.35 if s > 0 else -7.55, s * 6.35 + 1.2 if s > 0 else -6.35, -PANEL - 3, -PANEL + 0.3)
                  for s in (1, -1)]).moved(loc)


def dial_room(loc, plug=(0, -1)):
    """Space behind the panel; plug = side on which the QT cable leaves."""
    a = DIAL_PCB / 2 + 0.6
    r = [box(-a, a, -a, a, -PANEL - DIAL_BODY - 6.5, -PANEL)]
    px, py = plug
    e = 10
    r.append(box(-5 if not px else (a - 1 if px > 0 else -a - e), 5 if not px else (a + e if px > 0 else -a + 1),
                 -5 if not py else (a - 1 if py > 0 else -a - e), 5 if not py else (a + e if py > 0 else -a + 1),
                 -PANEL - DIAL_BODY - 6.5, -PANEL))
    return fuse(*r).moved(loc)


def dial_mock(loc):
    z = -PANEL - 0.02
    zb = z - DIAL_BODY
    m = fuse(box(-12.7, 12.7, -12.7, 12.7, zb - 1.6, zb), box(-5.85, 5.85, -6, 6, zb, z),
             cyl((0, 0, z), (0, 0, 1), 3.5, 7), cyl((0, 0, z), (0, 0, 1), 3.0, SHAFT_TIP - DIAL_BODY),
             cyl((0, 0, 0.05), (0, 0, 1), 5.6, 2.2))
    m = cut(m, box(1.5, 4, -4, 4, z + SHAFT_TIP - DIAL_BODY - 7, z + 30))
    return m.moved(loc)


KNOB_GAP = 1.4      # free travel under the knob


def knob(r=10.0, h=15.0, ridges=24, depth=0.9, dome=0.0, flute=1.1, collar=0.0):
    """Knob on the 6 mm D shaft. Local Z = 0 is the front of the panel."""
    b = cyl((0, 0, KNOB_GAP), (0, 0, 1), r, h - 1.2)
    b = fuse(b, cone((0, 0, KNOB_GAP + h - 1.2), (0, 0, 1), r, r - 1.2, 1.2))
    cuts = []
    for i in range(ridges):
        a = 2 * math.pi * i / ridges
        cuts.append(cyl(((r + flute - depth) * math.cos(a), (r + flute - depth) * math.sin(a), KNOB_GAP + 2.0),
                        (0, 0, 1), flute, h - 4))
    b = cut(b, *cuts)
    if dome:
        b = cut(b, cyl((0, 0, KNOB_GAP + h - dome), (0, 0, 1), r - 3.0, dome + 1))
    return cut(b, shaft_bore())


def shaft_bore():
    tip = SHAFT_TIP - DIAL_BODY - PANEL
    d = cyl((0, 0, 4.0), (0, 0, 1), 3.05, tip - 4.0 + 0.4)
    d = cut(d, box(1.6, 5, -5, 5, tip - 7.2, 30))
    return fuse(d, cyl((0, 0, -1), (0, 0, 1), 7.2, 6.4), cone((0, 0, 5.4), (0, 0, 1), 7.2, 3.05, 1.4))


# ---------------------------------------------------------------- Pause key
def pause_add(loc):
    a = MX_WELL / 2 + 1.2
    return box(-a, a, -a, a, -MX_SINK - MX_PLATE, 0).moved(loc)


def pause_cuts(loc):
    b = MX_HOLE / 2
    return fuse(rbox(0, 0, MX_WELL, MX_WELL, -MX_SINK, 3, 3.0), box(-b, b, -b, b, -MX_SINK - MX_PLATE - 1, 0)).moved(loc)


def pause_room(loc):
    return box(-8.6, 8.6, -8.6, 8.6, -MX_SINK - 13, -MX_SINK - MX_PLATE).moved(loc)


def pause_cap(rune=False):
    """MX keycap with round corners and a sunk pause symbol. Local Z = 0 is the front of the panel."""
    dz = 4.5 - MX_SINK
    z0, z1 = 0.6 + dz, 8.2 + dz
    lay = lambda a, r, z: [S.cylm((sx * (a - r), sy * (a - r), z), (0, 0, 1), r, 0.02, n=48) for sx in (-1, 1) for sy in (-1, 1)]
    o = S.md.Manifold.batch_hull(lay(8.8, 2.4, z0) + lay(8.5, 2.6, z1 - 2.6) + lay(8.0, 2.7, z1 - 0.7) + lay(7.3, 2.6, z1 - 0.02))
    i = S.md.Manifold.batch_hull(lay(7.5, 1.6, z0 - 1) + lay(6.9, 1.6, z1 - 2.6))
    stem = S.sub(S.cylm((0, 0, 1.9 + dz), (0, 0, 1), 2.8, 5.0), S.boxm(-2.05, 2.05, -0.68, 0.68, 1.5 + dz, 5.75 + dz), S.boxm(-0.62, 0.62, -2.05, 2.05, 1.5 + dz, 5.75 + dz))
    bars = [S.boxm(a, b, -3.6, 3.6, z1 - 0.8, z1 + 1) for a, b in ((-3.4, -1.2), (1.2, 3.4))]
    if rune:
        for a in (45, 135, 225, 315):
            bars.append(S.boxm(5.4, 6.4, -1.8, 1.8, z1 - 0.6, z1 + 1).rotate((0, 0, a)))
    return S.sub(S.add(o - i, stem), *bars)


def mx_mock(loc):
    t = -MX_SINK
    return fuse(box(-7.8, 7.8, -7.43, 7.43, t + 0.02, t + 1.0), box(-6.9, 6.9, -6.9, 6.9, t - 5.0, t + 6.0),
                box(-2, 2, -0.5, 0.5, t + 6, t + 10.2), box(-0.5, 0.5, -2, 2, t + 6, t + 10.2),
                cyl((0, 0, t - 5), (0, 0, -1), 1.9, 3.3)).moved(loc)


# ---------------------------------------------------------------- LEDs
def led_pocket(p, d, depth=LED_T + 0.4, wires=True):
    """Round pocket for a disc; p = centre of the light side, d points to the back."""
    return cyl(p, d, LED_POCKET / 2, depth)


def led_mock(p, d):
    return cyl(p, d, LED_D / 2, LED_T)


# ---------------------------------------------------------------- controller carrier
CARRIER_SCREWS = [(20.0, -11.0), (20.0, -50.0), (-16.0, -27.0)]


def carrier():
    """Tray for the Feather. Local origin: middle of its USB edge, on the floor."""
    t = 2.0
    plate = prism([(-12.5, -1), (12.5, -1), (12.5, -54.5), (-12.5, -54.5)], 0, t)
    lane = prism([(10, -5), (22, -5), (27, -14), (27, -47), (24, -54.5), (10, -54.5)], 0, t)
    ear = prism([(-19.6, -22), (-10, -18), (-10, -36), (-19.6, -32)], 0, t)
    s = [plate, lane, ear]
    s += [cyl((x, y, 0), (0, 0, 1), 3.6, 7.0) for x, y in CARRIER_SCREWS]
    posts = [(sx * 8.89, y) for sx in (-1, 1) for y in (-2.54, -48.26)]
    s += [cyl((x, y - (0.0), 0), (0, 0, 1), 2.6, FEATHER_Z) for x, y in posts]
    c = [cyl((x, y, -1), (0, 0, 1), M3_TAP / 2, 7.0) for x, y in CARRIER_SCREWS]
    c += [cyl((x, y, 0.8), (0, 0, 1), M25_TAP / 2, 8) for x, y in posts]
    for y in (-20, -42):                        # cable tie slots beside the plugs
        c += [box(13.6, 15.4, y - 2, y + 2, -1, t + 1), box(24, 25.8, y - 2, y + 2, -1, t + 1)]
    c.append(prism([(-6, -10), (6, -10), (6, -42), (-6, -42)], -1, t + 1))
    return cut(fuse(*s), *c)


def carrier_floor_holes(loc):
    return fuse(*[cyl((x, y, -FLOOR - 1), (0, 0, 1), M3_CLR / 2, FLOOR + 2) for x, y in CARRIER_SCREWS]).moved(loc)


def carrier_room(loc, h=14.5):
    return fuse(prism([(-13.5, 0.6), (13.5, 0.6), (13.5, -62), (-13.5, -62)], 0, h),
                prism([(9, -4.4), (22.4, -4.4), (27.6, -13.6), (27.6, -47.5), (24.4, -55.2), (9, -55.2)], 0, h),
                prism([(-20.3, -21.4), (-10, -17.4), (-10, -36.6), (-20.3, -32.6)], 0, h)).moved(loc)


def feather_mock(loc):
    z = FEATHER_Z + 0.02
    return fuse(box(-11.43, 11.43, -50.8, 0, z, z + 1.6), box(-4.5, 4.5, -7.3, 0.4, z + 1.6, z + 4.8),
                box(-9.5, 7, -45, -12, z + 1.6, z + 3.2), box(-10.4, -3.9, -50.8, -46, z + 1.6, z + 4.5)).moved(loc)


def usb_cut(loc, t=6.0):
    """Opening for the moulded plug. Local Y points out of the back."""
    w = USB_W / 2 - USB_H / 2
    return fuse(cyl((-w, -1.0, USB_Z), (0, 1, 0), USB_H / 2, t + 1), cyl((w, -1.0, USB_Z), (0, 1, 0), USB_H / 2, t + 1),
                box(-w, w, -1.0, t, USB_Z - USB_H / 2, USB_Z + USB_H / 2)).moved(loc)


def usb_mock(loc):
    return fuse(box(-5.6, 5.6, 0.6, 24, USB_Z - 3, USB_Z + 3), cyl((0, 24, USB_Z), (0, 1, 0), 2.0, 14)).moved(loc)


# ---------------------------------------------------------------- service cover
def lid_bosses(pts, h=10.0, r=3.8):
    return fuse(*[cyl((x, y, FLOOR), (0, 0, 1), r, h) for x, y in pts])


def lid_taps(pts, h=10.0):
    return fuse(*[cyl((x, y, FLOOR - 1), (0, 0, 1), M3_TAP / 2, h) for x, y in pts])


def lid(poly, screws, carrier_loc, extra=()):
    """Service cover that carries the controller; screws come from below."""
    s = prism(inset_poly(poly, LID), 0, FLOOR)
    c = [cyl((x, y, -1), (0, 0, 1), M3_CLR / 2, FLOOR + 2) for x, y in screws]
    return cut(s, *c, carrier_floor_holes(carrier_loc), *extra)


def nrm(loc):
    """Unit vector that points out of a panel, at the owner."""
    return tuple(wpt(loc, (0, 0, 1)) - wpt(loc, (0, 0, 0)))


def neg(v):
    return tuple(-a for a in v)


def fit_core(robot, lcd, dial, pause, tray, leds, dial_knob, knob_color, cap_color, ex=None, rune=False, knob_mat="PLA or PETG, matte"):
    """Adds the bought parts and the shared printed parts to a robot."""
    ex = ex or {}
    f = lambda k, d: ex.get(k, d)
    pcb, glass = lcd_mock(lcd)
    robot.elec("display_module", pcb, "#1d4f8c", f("lcd", (0, -40, 0)))
    robot.elec("display_glass", glass, "#050608", f("lcd", (0, -40, 0)))
    robot.elec("dial_board", dial_mock(dial), "#2b2b33", f("dial", (0, -40, 0)))
    robot.elec("pause_switch", mx_mock(pause), "#d9d4c8", f("pause", (0, -40, 0)))
    robot.elec("feather_rp2040", feather_mock(tray), "#15151a", f("tray", (0, 0, -40)))
    for i, (p, d) in enumerate(leds):
        robot.elec(f"led_{i}", led_mock(p, d), "#f3f3f3", f("led%d" % i, f("led", (0, 0, 0))))
    clamp_loc = lcd * cq.Location(V(0, 0, -PANEL - LCD_TIP - 3.0))
    P = robot.add
    P("shared_display_clamp", lcd_clamp().moved(clamp_loc), "#6d7078", shared=True, explode=f("clamp", (0, 30, 0)),
      down=nrm(lcd), note="Print flat. Two M2 screws into the display, two M2.5 into the shell.")
    P("shared_controller_carrier", carrier().moved(tray), "#6d7078", shared=True, explode=f("tray", (0, 0, -40)),
      note="Print flat, posts up.")
    P("drake_pause_rune" if rune else "shared_pause_key", S.place(S.loc4(pause), pause_cap(rune)), cap_color, shared=not rune, explode=f("cap", (0, -75, 0)), down=nrm(pause), note="Print symbol side down. Print a second one if the stem is loose.")
    P(robot.key.split("_")[-1 if robot.key != "tux_terminal" else 0] + "_dial_knob", S.place(S.loc4(dial), S.exact(dial_knob)), knob_color, knob_mat, explode=f("knob", (0, -75, 0)), down=neg(nrm(dial)), note="Print bore down, face up.")
    robot.info.update(lcd=lcd, dial=dial, pause=pause, tray=tray)


# ---------------------------------------------------------------- fit test piece
def test_display_frame():
    """The real display opening with ribs and clamp posts, as a flat plate."""
    here = tilt_loc((0, 0, 0), 0)
    s = fuse(box(-33, 33, 0, PANEL, -18.5, 18.5), common(lcd_ribs(here), box(-60, 60, 0, 60, -60, 60)))
    return cut(s, lcd_cuts(here))


def test_piece():
    """Checks USB opening, screws, switch, dial, LED and diffuser fit in one short print."""
    b = box(0, 84, 0, 30, 0, PANEL)
    wall = box(0, 28, 27.5, 30, 0, 21)
    usb = usb_cut(cq.Location(V(14, 27.5, 5)), 5)
    b = fuse(b, wall, box(0, 2.5, 18, 30, 0, 12), cyl((8, 9, 0), (0, 0, 1), 3.9, 11), cyl((20, 9, 0), (0, 0, 1), 2.9, 9))
    b = cut(b, usb, cyl((8, 9, PANEL), (0, 0, 1), M3_TAP / 2, 10), cyl((20, 9, PANEL), (0, 0, 1), M25_TAP / 2, 10),
            box(31, 45, 8, 22, -1, 5), box(29.5, 46.5, 6.5, 23.5, MX_PLATE, 5),
            cyl((54.5, 9, -1), (0, 0, 1), DIAL_HOLE / 2, 6),
            cyl((54.5, 22, -1), (0, 0, 1), M3_CLR / 2, 6),
            box(63 - FIT, 81 + FIT, 16 - FIT, 26 + FIT, 1.0, 5), box(65, 79, 18, 24, -1, 5), cyl((72, 7.4, 0.9), (0, 0, 1), LED_POCKET / 2, 5))
    ins = fuse(box(63, 81, 16, 26, 1.0, 2.4), box(65 + FIT, 79 - FIT, 18 + FIT, 24 - FIT, 0.0, 1.0))
    return b, ins

def _loc(loc):
    from .geo import _mat
    return _mat(loc)


def lift(robot, dz):
    """Raises a finished robot. Lets the legs grow without touching the upper body numbers."""
    up = cq.Location(V(0, 0, dz))
    mv = lambda s: s.translate((0, 0, dz)) if isinstance(s, S.md.Manifold) else s.moved(up)
    for p in robot.parts:
        p.shape = mv(p.shape)
    robot.electronics = [(n, mv(s), c, e) for n, s, c, e in robot.electronics]
    I = robot.info
    for k in ("lcd", "dial", "pause", "tray", "usb"):
        if k in I:
            I[k] = up * I[k]
    I["leds"] = [((p[0], p[1], p[2] + dz), d) for p, d in I["leds"]]


def clamp_room(loc, g=0.3):
    """Space for the display clamp, to be cut out of tight shells."""
    b = lcd_clamp().BoundingBox()
    here = S.boxm(b.xmin - g, b.xmax + g, b.ymin - g, b.ymax + g, b.zmin - g, b.zmax + 0.1)
    return S.place(S.loc4(loc * cq.Location(V(0, 0, -PANEL - LCD_TIP - 3.0))), here)
