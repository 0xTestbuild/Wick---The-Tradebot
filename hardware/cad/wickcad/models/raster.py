"""Raster: ivory 1980s style CRT computer on little coral feet."""
from ..common import *
from ..geo import *

IVORY, TEAL, CORAL, AMBER = "#e4d7bd", "#2f7f76", "#e0644c", "#ffb020"


def build():
    r = Robot("raster", "Raster")
    back = 8.0
    lcd = tilt_loc((0, -38, 71), back)
    at = lambda x, y, z=0: lcd * cq.Location(V(x, y, z))
    dial, pause = at(-22.2, -27.6), at(1.5, -29)
    z0 = 9.0                                    # underside of the floor
    tray = cq.Location(V(-3, 37.1, z0 + FLOOR))

    # tapered case: a rounded face, lofted to a smaller back
    def face(x, y0, y1, rad, z, g):
        c = []
        for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
            cx, cy = sx * (x + g - rad), (y1 + g - rad) if sy > 0 else (y0 - g + rad)
            for k in range(7):
                a = math.radians({(1, 1): 0, (-1, 1): 90, (-1, -1): 180, (1, -1): 270}[(sx, sy)] + 15 * k)
                c.append((cx + rad * math.cos(a), cy + rad * math.sin(a), z))
        return c

    front = lambda g=0.0, dz=0.0, f=0.0: wpts(lcd, face(42 - f, -46, 24.5 - f, 8, dz, g))
    zc = z0 + 17.0                              # seam between case and underbody
    rear_y = 40.0

    def rear(g=0.0, y=rear_y):
        pts = face(33, zc - 6, 85, 9, 0, g)
        return [(x, y, z) for x, z, _ in pts]

    def case(g=0.0, y=rear_y, dz=0.0):
        return hull(front(g, dz) + rear(g, y))

    outer = fuse(case(), hull(front(0, 0) + front(0, 3.0, 2.2)))          # raised face with a soft edge
    # screen recess leaves the raised rim standing around a sunk glass plane
    sink = hull(wpts(lcd, face(27.5, -16.2, 16.2, 6, 0, 0) + face(31.5, -20.0, 20.0, 8, 3.2, 0)))
    controls = hull(wpts(lcd, face(38.5, -41.8, -16.5, 4, 0, -0.0) + face(39.5, -43.4, -15.0, 5, 3.2, 0)))
    outer = cut(outer, sink, controls)
    seam = box(-60, 60, -80, 80, 0, zc)
    inner = hull(front(-WALL, -PANEL) + rear(-WALL, rear_y + 10))
    rear_seam = 33.0
    body = cut(outer, inner, seam, box(-60, 60, rear_seam, 80, 0, 120))

    case_floor = [(-36, -31), (-31, -41.5), (31, -41.5), (36, -31), (30, 45), (-30, 45)]
    body = cut(body, prism(case_floor, zc - 1, zc + 9))     # open floor for the cables
    # drive activity slot with a light box
    slot = at(26, -29)
    lamp_box = lambda g=0.0: box(-13.6, 12.6, -7.4, 7.4, -PANEL - 9.0, -PANEL + 0.3, g).moved(slot)
    body = fuse(body, common(lamp_box(), case()))
    body = fuse(body, lcd_ribs(lcd), dial_ribs(dial), pause_add(pause))
    leds = [(wpt(slot, (-6.9, 0, -PANEL - 5.6)), wpt(slot, (0, 0, -1)) - wpt(slot, (0, 0, 0))),
            (wpt(slot, (5.9, 0, -PANEL - 5.6)), wpt(slot, (0, 0, -1)) - wpt(slot, (0, 0, 0)))]
    slot_cut = box(-10.5, 9.5, -1.6, 1.6, -PANEL - 6, 1).moved(slot)
    glow = box(-12.4, 11.4, -4.5, 4.5, -PANEL - 6.0, -PANEL + 0.9).moved(slot)
    body = cut(body, slot_cut, glow, *[led_pocket(p, d, 6) for p, d in leds])
    # screw posts for the rear shell and for the underbody
    posts_r = [(-27.5, 78.5), (27.5, 78.5), (-28.5, 33), (28.5, 33)]
    inside = hull(front(-0.6, -1.0) + rear(-0.6))
    body = fuse(body, *[common(cyl((x, rear_seam - 14, z), (0, 1, 0), 4.0, 14), inside) for x, z in posts_r])
    posts_b = [(-29, -24), (29, -24), (-28.5, 22), (28.5, 22)]
    body = fuse(body, *[common(fuse(cyl((x, y, zc), (0, 0, 1), 4.0, 12), box(min(x, 1.5 * x), max(x, 1.5 * x), y - 1.5, y + 1.5, zc, zc + 12)), inside) for x, y in posts_b])
    cuts = [cyl((x, rear_seam - 12, z), (0, 1, 0), M3_TAP / 2, 14) for x, z in posts_r]
    cuts += [cyl((x, y, zc - 1), (0, 0, 1), M3_TAP / 2, 11) for x, y in posts_b]
    # side vents, slanted roofs so that they print without support face down
    vents = [hull([(sx * a, y + dy, z + dz) for sx in (1,) for a in (28, 60) for y, dy, dz in ((0, -9, -1.3), (0, 9, -1.3), (0, -7.7, 1.3), (0, 10.3, 1.3))]) for z in range(48, 80, 6)]
    vents += [v.mirror("YZ") for v in vents]
    body = cut(body, lcd_cuts(lcd), dial_cuts(dial), pause_cuts(pause), *cuts, *vents)
    r.add("raster_case", solid_only(body), IVORY, down=nrm(lcd), explode=(0, 0, 0),
          note="Print face down. The rim is the first layer, so it takes the texture of the plate.")

    # rear shell with a grip lip
    shell = common(outer, box(-60, 60, rear_seam + 0.2, 80, zc, 120))
    shell = fuse(shell, common(hull(rear(-7, rear_y) + [(x, rear_y + 5, z) for x, _, z in rear(-11)]), box(-60, 60, 0, 90, zc, 120)))
    hollow = hull(front(-WALL, -PANEL) + rear(-WALL, rear_y - 0.2))
    shell = cut(shell, common(hollow, box(-60, 60, 0, 37.8, 0, 120)))
    shell = fuse(shell, *[common(cyl((x, rear_seam + 0.2, z), (0, 1, 0), 4.4, 6), case()) for x, z in posts_r])
    grille = [hull([(x + a, y, z) for a, y, z in ((-1.3, 30, 42), (1.3, 30, 42), (-1.3, 60, 42), (1.3, 60, 42), (-1.3, 30, 70), (1.3, 30, 70), (-1.3, 60, 70), (1.3, 60, 70))]) for x in range(-15, 16, 6)]
    shell = cut(shell, *grille, *[cyl((x, 20, z), (0, 1, 0), M3_CLR / 2, 40) for x, z in posts_r],
                *[cyl((x, rear_seam + 3.4, z), (0, 1, 0), M3_HEAD / 2 + 0.2, 20) for x, z in posts_r])
    r.add("raster_rear_shell", solid_only(shell), IVORY, down=(0, 1, 0), explode=(0, 55, 0),
          note="Print with the outside on the plate. Four M3 x 10 screws: this is the service seam.")

    # teal underbody: holds the carrier, USB at the back
    top = [(x, y) for x, y in [(-39.5, -36), (-34, -46), (34, -46), (39.5, -36), (33.5, 32), (27, 39.8), (-27, 39.8), (-33.5, 32)]]
    bot = [(-34, -31), (-29, -40), (29, -40), (34, -31), (31, 32), (26, 39.8), (-26, 39.8), (-31, 32)]
    ub = lambda g=0.0, zz=z0: hull([(x, y, zc) for x, y in top] + [(x, y, z0) for x, y in bot], g)
    under = cut(ub(), common(ub(-WALL), box(-60, 60, -60, 60, z0 + FLOOR, 100)))
    under = cut(under, prism(inset_poly(top, WALL + 0.35), zc - 3, zc + 5))
    under = fuse(under, *[common(cyl((x, y, z0), (0, 0, 1), 4.6, zc - z0), ub()) for x, y in posts_b])
    under = cut(under, usb_cut(tray), carrier_floor_holes(tray), carrier_room(tray, 20),
                *[cyl((x, y, 0), (0, 0, 1), M3_CLR / 2, 40) for x, y in posts_b],
                *[cyl((x, y, 0), (0, 0, 1), M3_HEAD / 2 + 0.2, z0 + 14) for x, y in posts_b])
    r.add("raster_underbody", solid_only(under), TEAL, explode=(0, 0, -30), note="Print floor down. Holds the controller and the USB opening.")

    for s, n in ((-1, "left"), (1, "right")):
        foot = rbox(s * 21, 3, 17, 70, 0, z0 - 0.0, 5)
        foot = fuse(foot, *[cyl((s * 21, y, z0 - 0.1), (0, 0, 1), 2.4, 2.2) for y in (-25, 5)])
        r.add(f"raster_foot_{n}", foot, CORAL, explode=(0, 0, -52), note="Print flat, glue the two pins into the underbody.")
    pins = [cyl((s * 21, y, z0 - 1), (0, 0, 1), 2.55, 3.4) for s in (-1, 1) for y in (-25, 5)]
    heads = [cyl((x, y, 0), (0, 0, 1), M3_HEAD / 2 + 0.2, z0 + 9) for x, y in posts_b]
    under2 = cut(r.parts[2].shape, *pins)
    r.parts[2].shape = solid_only(under2)
    for p in r.parts[3:5]:
        p.shape = cut(p.shape, *heads, carrier_floor_holes(tray), *[cyl(wpt(tray, (x, y, -30)), (0, 0, 1), M3_HEAD / 2 + 0.2, 30 - FLOOR) for x, y in CARRIER_SCREWS])

    dif = fuse(box(-12.2, 11.2, -4.3, 4.3, -PANEL - 1.2, -PANEL + 0.75).moved(slot), box(-10.3, 9.3, -1.4, 1.4, -PANEL, -0.4).moved(slot))
    r.add("raster_slot_diffuser", dif, AMBER, material="translucent PETG or PLA", explode=(0, -58, 0), down=neg(nrm(lcd)), note="Swap the colour to change the drive light.")

    fit_core(r, lcd, dial, pause, tray, leds, knob(10.5, 15, 18, 1.3, 1.2, 1.7), CORAL, IVORY,
             ex=dict(lcd=(0, 0, 66), dial=(-62, -10, 0), pause=(0, -40, 0), clamp=(0, 26, 66), tray=(0, 0, -12), led=(0, 18, 0), cap=(0, -58, 0), knob=(0, -40, 0)))
    r.info.update(leds=leds, face=back, usb=tray)
    return r
