"""Raster: ivory 1980s computer with a curved black glass and little coral feet."""
from .. import common as C
from .. import sculpt as S
from ..common import CARRIER_SCREWS, FIT, FLOOR, M3_CLR, M3_HEAD, M3_TAP, PANEL, WALL, Robot, neg, nrm
from ..geo import V, cq, math, np, tilt_loc, wpt
from ..sculpt import exact

IVORY, TEAL, CORAL, AMBER, INK = "#d3c4af", "#466f5d", "#ad4738", "#ffb43a", "#0b0c0e"


def rrect(w, h, r, n=8, cx=0.0, cy=0.0):
    """Rounded rectangle, half sizes w and h."""
    return [(cx + sx * (w - r) + r * math.cos(a), cy + sy * (h - r) + r * math.sin(a))
            for sx, sy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)) for a in np.radians(a0 + np.linspace(0, 90, n))]


def slab(L, poly, z0, z1, grow1=0.0):
    c = np.mean(poly, 0)
    top = [tuple(np.array(p) + grow1 * (np.array(p) - c) / np.linalg.norm(np.array(p) - c)) for p in poly]
    return S.place(L, S.hullm([(*p, z0) for p in poly] + [(*p, z1) for p in top]))


def build():
    r = Robot("raster", "Raster")
    back = 7.0
    face = tilt_loc((0, -42, 66.5), back)
    at = lambda x, y, z=0: face * cq.Location(V(x, y, z))
    GY = 3.2                                        # centre of the glass
    lcd = at(0, GY, -4.0)
    dial, pause, slot = at(-25.6, -34.5), at(1.8, -34.5), at(26.2, -34.5)
    L, LS = S.loc4(face), S.loc4(slot)
    n = nrm(face)
    z0, zc = 9.5, 19.0                             # underside of the floor, seam to the underbody
    tray = cq.Location(V(-3, 39.0, z0 + FLOOR))
    rear_seam = 30.0

    # ---- case: round edges everywhere, smaller towards the back
    R = 6.5
    fr = S.pts_at(L, [(sx * (43 - R), y, -R) for sx in (-1, 1) for y in (36.5 - R, -43.0)])
    rr = np.array([(sx * (35 - 9), 44 - 9, z) for sx in (-1, 1) for z in (26.5, 91 - 9)])
    def case(g=0.0, front=0.0, y=0.0):
        a = [S.sm(c - np.array(n) * front, R + g) for c in fr]
        b = [S.sm(c + (0, y, 0), 9 + g) for c in rr]
        return S.md.Manifold.batch_hull(a + b)
    above = S.boxm(-90, 90, -90, 90, zc, 200)
    outer = case()
    inner = case(-WALL)
    glass_pad = slab(L, rrect(41.0, 27.0, 9, cy=GY), -4.0, -1.0)
    shell = S.sub(outer, inner - glass_pad) ^ above

    shell = S.sub(shell, S.boxm(-33.5, 33.5, -37, 38, zc - 1, zc + 4))       # open floor

    # curved glass: gloss black bezel that carries the picture of a tube
    gw, gh = 31.6, 23.2
    sink = slab(L, rrect(gw, gh, 7.5, cy=GY), -6.0, 0.0, 0.0)
    flare = slab(L, rrect(gw + 0.4, gh + 0.4, 7.7, cy=GY), -2.6, 0.02, 4.4)
    shell = S.sub(shell, sink, flare)
    ctr = L[:3, :3] @ np.array((0, GY, -103.4)) + L[:3, 3]
    dome = S.sm(ctr, 102.0, 240)                     # 1.6 mm below the face in the middle, 5.7 mm radius drop at the edge
    edge = rrect(gw - FIT, gh - FIT, 7.4, cy=GY)
    plate = slab(L, edge, -4.2, 0.0) ^ (dome + slab(L, edge, -4.2, -3.0))
    flange = slab(L, rrect(38.6, 25.4, 6, cy=GY), -4.0 - PANEL, -4.05)
    gs = [(sx * 36.0, GY + sy * 13.0) for sx in (-1, 1) for sy in (-1, 1)]
    w, h = 21.7, 11.7
    window = S.place(L, S.hullm([(sx * (w + e), GY + sy * (h + e), z) for sx in (-1, 1) for sy in (-1, 1) for e, z in ((0, -7), (0, -4.0), (2.2, -0.8))]))
    ribs = S.keep(exact(C.lcd_ribs(lcd)) + slab(L, rrect(38.6, 25.4, 6, cy=GY), -4.0 - PANEL, -4.05))
    glass = S.sub(S.add(plate, flange, ribs), window, exact(C.lcd_cuts(lcd)) - slab(L, rrect(39, 26, 6, cy=GY), -4.0, 5), *[S.place(L, S.cylm((x, y, -8), (0, 0, 1), C.M25_CLR / 2, 6)) for x, y in gs])
    r.add("raster_glass", S.keep(glass), INK, "PLA, gloss", down=neg(n), explode=(0, 40, 66), support="tree", note="Carries the display. Goes in from behind with four M2.5 x 5 screws. Two coats of gloss varnish make it a tube.")

    # a thin seam around the front, as if the case were moulded in two halves
    ring = case(0.5) - case(-0.7)
    f2 = S.loc4(at(0, 0, -15.0))
    cutr = S.place(f2, S.boxm(-90, 90, -120, 90, -0.45, 0.45)) ^ ring
    # side vents in a shallow sunk field
    vents = []
    for sx in (-1, 1):
        for k in range(6):
            z = 45 + 6.6 * k
            a, b = (sx * 30, -21, z + 1.5), (sx * 30, 14, z - 1.4)
            vents.append(S.md.Manifold.batch_hull([S.cylm(p, (sx, 0, 0), 1.45, 25) for p in (a, b)]))
            vents.append(S.md.Manifold.batch_hull([S.sm(p + np.array((sx * d, 0, 0)), 2.6) for p, d in ((np.array((0, -21, z + 1.5)), 42.4), (np.array((0, 14, z - 1.4)), 38.6))]) ^ (case(0.5) - case(-1.0)))
    lamp = S.place(LS, S.boxm(-13.6, 13.2, -7.4, 7.4, -PANEL - 9.0, -PANEL + 0.6))
    front_in = case(-0.6)
    shell = S.add(shell, lamp ^ front_in, exact(C.dial_ribs(dial)) ^ front_in, exact(C.pause_add(pause)) ^ front_in)
    leds = [(wpt(slot, (x, 0, -PANEL - 5.6)), wpt(slot, (0, 0, -1)) - wpt(slot, (0, 0, 0))) for x in (-6.7, 6.3)]
    groove = S.place(LS, S.md.Manifold.batch_hull([S.cylm((x, 0, -1.6), (0, 0, 1), 2.2, 4) for x in (-10.4, 10.4)]))
    shell = S.sub(shell, groove, S.place(LS, S.boxm(-4.4, 4.4, -1.4, 1.4, -8, 1)), S.place(LS, S.boxm(-12.2, 11.8, -4.6, 4.6, -PANEL - 9.5, -PANEL + 0.9)),       # open to the back, so the diffuser can get in
                  *[S.cylm(p, d, C.LED_POCKET / 2, 7) for p, d in leds], cutr, *vents,
                  *[S.place(L, S.cylm((x, y, -5), (0, 0, 1), C.M25_TAP / 2, 4)) for x, y in gs], exact(C.dial_cuts(dial)), exact(C.pause_cuts(pause)))
    # screw posts for the rear shell and for the underbody
    pr = [(-26.5, 79), (26.5, 79), (-28.0, 38), (28.0, 38)]
    skin = case(-0.8)
    pb = [(-31, -30), (31, -30), (-29.5, 11), (29.5, 11)]
    shell = S.add(shell, *[S.md.Manifold.batch_hull([S.cylm((x, rear_seam - 13, z), (0, 1, 0), 4.0, 13), S.cylm((x * 1.2, rear_seam - 13, z), (0, 1, 0), 3, 13)]) ^ skin for x, z in pr],
                  *[S.md.Manifold.batch_hull([S.cylm((x, y, zc), (0, 0, 1), 4.0, 12), S.cylm((x * 1.3, y, zc), (0, 0, 1), 2, 12)]) ^ skin for x, y in pb])
    shell = S.sub(shell, *[S.cylm((x, rear_seam - 11, z), (0, 1, 0), M3_TAP / 2, 14) for x, z in pr], *[S.cylm((x, y, zc - 1), (0, 0, 1), M3_TAP / 2, 11) for x, y in pb])
    front_half = shell ^ S.boxm(-90, 90, -120, rear_seam, 0, 200)
    r.add("raster_case", S.keep(front_half), IVORY, down=n, support="tree", note="Print face down.")

    # rear shell
    rs = (outer - inner) ^ above ^ S.boxm(-90, 90, rear_seam + 0.2, 90, 0, 200)
    rs = S.sub(rs, S.boxm(-31, 31, 0, 39.7, zc - 1, zc + 4))
    rs = S.add(rs, *[S.cylm((x, rear_seam + 0.2, z), (0, 1, 0), 4.6, 9.5) ^ outer for x, z in pr])
    bump = S.rhull([(sx * 17, 45, z) for sx in (-1, 1) for z in (50, 72)], 3.0)       # sunk label field
    grille = [S.md.Manifold.batch_hull([S.cylm((x, 30, z), (0, 1, 0), 1.3, 30) for z in (51, 71)]) for x in range(-15, 16, 5)]
    rs = S.sub(rs, bump, exact(C.usb_cut(tray, 12)), *grille, *[S.cylm((x, 20, z), (0, 1, 0), M3_CLR / 2, 40) for x, z in pr], *[S.cylm((x, rear_seam + 3.4, z), (0, 1, 0), M3_HEAD / 2 + 0.2, 20) for x, z in pr])
    r.add("raster_rear_shell", S.keep(rs), IVORY, down=(0, 1, 0), explode=(0, 55, 0), support="tree", note="Four M3 x 10 screws: this is the service seam.")

    # ---- teal underbody: holds the carrier, USB at the back
    cut_line = np.vstack(outer.slice(zc + 0.5).to_polygons())
    ctr2 = np.array((0, cut_line[:, 1].mean()))
    def ring_at(inset, z, g=0.0):
        d = cut_line - ctr2
        return [(*(p - (inset - g) * np.sign(q) * np.minimum(np.abs(q) / 8, 1)), z) for p, q in zip(cut_line, d)]
    ub = lambda g=0.0: S.hullm(ring_at(1.6, zc + 6, g) + ring_at(1.8, zc - 4.5, g) + ring_at(4.8, z0 - g, g))
    slabz = lambda a, b: S.boxm(-90, 90, -90, 90, a, b)
    under = ub() ^ slabz(z0, zc)
    cav = ub(-WALL) ^ slabz(z0 + FLOOR, zc + 3)
    posts = [S.cylm((x, y, z0), (0, 0, 1), 4.6, zc - z0) ^ ub(-0.3) for x, y in pb]
    under = S.add(under - cav, *posts)
    feet = [(sx * x, y) for sx in (-1, 1) for x, y in ((25.0, -26.5), (21.5, 24.5))]
    under = S.sub(under, exact(C.usb_cut(tray, 12)), exact(C.carrier_floor_holes(tray)), exact(C.carrier_room(tray, 24)) ^ slabz(z0 + FLOOR, 90),
                  *[S.cylm((x, y, 0), (0, 0, 1), M3_CLR / 2, 40) for x, y in pb], *[S.cylm((x, y, 0), (0, 0, 1), M3_HEAD / 2 + 0.2, z0 + 14) for x, y in pb])
    r.add("raster_underbody", S.keep(under), TEAL, explode=(0, 0, -30), support="tree", note="Print floor down. Holds the controller and the USB opening.")
    heads = [S.cylm((x, y, -1), (0, 0, 1), M3_HEAD / 2 + 0.2, z0 + 9) for x, y in pb] + [S.cylm(wpt(tray, (x, y, -40)), (0, 0, 1), M3_HEAD / 2 + 0.2, 40 - FLOOR) for x, y in CARRIER_SCREWS]
    for (x, y) in feet:
        nm = ("front" if y < 0 else "rear") + ("_left" if x < 0 else "_right")
        ft = S.rhull([(x + a * 7.5, y + b * 6.0, 2.6) for a in (-1, 1) for b in (-1, 1)] + [(x + a * 8.6, y + b * 7.0, 12) for a in (-1, 1) for b in (-1, 1)], 2.6) ^ slabz(0, z0 - 0.05)
        r.add(f"raster_foot_{nm}", S.keep(S.sub(ft, *heads)), CORAL, explode=(0, 0, -52), note="Glue to the underbody. The screw stays reachable.")

    bar = S.place(LS, S.md.Manifold.batch_hull([S.cylm((x, 0, -1.55), (0, 0, 1), 2.05, 1.1) for x in (-10.4, 10.4)])) - S.place(LS, S.boxm(-4.6, 4.6, -1.1, 1.1, -8, 2))
    r.add("raster_slot", S.keep(bar), INK, "PLA, gloss", down=neg(n), explode=(0, -44, 0), note="Print flat.")
    dif = S.place(LS, S.boxm(-12.0, 11.6, -4.4, 4.4, -PANEL - 1.2, -PANEL + 0.75) + S.boxm(-4.3, 4.3, -1.3, 1.3, -PANEL, -1.65) + S.boxm(-4.4, 4.4, -0.85, 0.85, -2.4, -0.3))
    r.add("raster_slot_diffuser", dif, AMBER, "translucent PETG or PLA", explode=(0, -58, 0), down=neg(n), note="Goes in from behind. Swap the colour to change the drive light.")
    C.fit_core(r, lcd, dial, pause, tray, leds, wheel(), CORAL, IVORY,
               ex=dict(lcd=(0, 0, 66), dial=(-62, -10, 0), pause=(0, -40, 0), clamp=(0, 26, 66), tray=(0, 0, -12), led=(0, 18, 0), cap=(0, -58, 0), knob=(0, -40, 0)))
    r.info.update(leds=leds, face=back, usb=tray, feet=feet)
    return r


def wheel():
    """Chunky thumbwheel: broad teeth and a smooth raised cap."""
    b = S.cylm((0, 0, 1.4), (0, 0, 1), 9.9, 8.2) + S.cylm((0, 0, 9.5), (0, 0, 1), 9.9, 1.6, 8.6)
    teeth = []
    for a in np.radians(np.arange(0, 360, 20)):
        c, s = math.cos(a), math.sin(a)
        teeth.append(S.md.Manifold.batch_hull([S.sm((q * c + t * s, q * s - t * c, z), 0.6, 12) for q, t, z in ((10.5, .65, 2.0), (10.5, -.65, 2.0), (10.5, .65, 8.4), (10.5, -.65, 8.4), (8.6, 1.0, 2), (8.6, -1.0, 2), (8.6, 1.0, 10), (8.6, -1.0, 10))]))
    capm = S.md.Manifold.batch_hull([S.cylm((0, 0, 9), (0, 0, 1), 8.1, 3.6), S.cylm((0, 0, 9), (0, 0, 1), 7.6, 4.6), S.cylm((0, 0, 9), (0, 0, 1), 5.8, 5.2)]) - S.sub(S.cylm((0, 0, 13.3), (0, 0, 1), 6.9, 3), S.cylm((0, 0, 13), (0, 0, 1), 6.1, 4))
    return S.sub(S.add(b, *teeth, capm), exact(C.shaft_bore()))
