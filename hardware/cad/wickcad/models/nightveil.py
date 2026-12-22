"""Nightveil: a cyber ninja on one knee, the order slate propped on the other."""
from ..common import *
from ..geo import *

INDIGO, DEEP, PLUM, VIOLET, SLATE = "#2e2a4e", "#1b1a26", "#7a2f5c", "#a55cff", "#2a2c36"
ZW = 36.0           # seam between robe and torso


def build():
    r = Robot("nightveil", "Nightveil")
    lcd = tilt_loc((-20, -25, 60), 26)
    at = lambda x, y, z=0: lcd * cq.Location(V(x, y, z))
    pause = at(1.0, -25.6)
    dial = tilt_loc((31, -31.5, 33), 12)
    n, nd = nrm(lcd), nrm(dial)
    P = lambda x, y, z: wpt(lcd, (x, y, z))
    big = lambda z0, z1: box(-90, 90, -90, 90, z0, z1)

    # ---- slate on the raised knee
    SB = -19.4
    out = [(-31.6, 21), (-29.2, 23.4), (25.2, 23.4), (27.6, 21), (27.6, -12), (14, -38.6), (-13, -38.6), (-31.6, -14)]
    slate_o = lambda g=0.0: hull(wpts(lcd, [(x, y, z) for x, y in out for z in (0, SB)]), g)
    slate = cut(slate_o(), hull(wpts(lcd, [(x, y, z) for x, y in inset_poly(out, PANEL) for z in (-PANEL, SB - 5)])))
    sp = [(-19.0, -23.5), (17.2, -21.0)]
    slate = fuse(slate, *[common(hull(list(ring(P(x, y, SB), n, 3.7, 12)) + list(ring(P(x, y, -8), n, 3.7, 12)) + [P(x * 1.35, y - 2, -3.5)]), slate_o(-0.5)) for x, y in sp],
                 common(fuse(lcd_ribs(lcd), pause_add(pause)), slate_o()))
    slate = cut(slate, lcd_cuts(lcd), pause_cuts(pause), *[cyl(P(x, y, SB - 1), n, M3_TAP / 2, 11) for x, y in sp])
    r.add("nightveil_slate", solid_only(slate), SLATE, down=n, explode=(-14, -40, 12), note="Print face down.")

    # ---- robe: base, raised knee, kneeling thigh, sash housing for the dial
    foot = [(-51, -12), (-43, -36), (-4, -40), (40, -40), (52, -24), (52, 16), (38, 42), (16, 48), (-22, 48), (-42, 36), (-51, 14)]
    top = [(-32, -6), (30, -12), (37, 0), (31, 34), (12, 42), (-22, 40), (-35, 22)]
    skirt = lambda g=0.0: hull([(x, y, z) for x, y in foot for z in (0, 4)] + [(x, y, ZW) for x, y in top], g)
    kb = inset_poly(out, 1.2)
    knee_pts = [tuple(P(x, y, SB - 0.1)) for x, y in kb] + [(-44, -26, 8), (-4, -34, 8), (-40, 12, 26), (4, 14, 34), (-34, 10, 52), (2, 10, 52)]
    knee = lambda g=0.0: hull(knee_pts, g)
    house = [(-16.4, 14.0), (-13.5, 16.8), (13.5, 16.8), (16.4, 14.0), (17.4, -28.5), (-17.4, -28.5)]
    hous = lambda g=0.0: hull(wpts(dial, [(x, y, z) for x, y in house for z in (0, -24)]), g)
    thigh = lambda g=0.0: limb((28, 14, 30), 14.5, (42, -20, 14), 10.5, 8, g)
    inner = inset_poly(foot, PANEL)
    tray = cq.Location(V(-3, 48 - PANEL - 2.0, FLOOR))
    robe = fuse(skirt(), knee(), hous(), thigh())
    robe = common(robe, big(0, 200))
    cav = fuse(skirt(-PANEL), knee(-PANEL), hous(-PANEL), thigh(-PANEL), prism(inner, -1, 4),
               hull(wpts(lcd, [(x, y, z) for x, y in ((-24, 6), (20, 6), (20, -10), (10, -31), (-9, -31), (-24, -12)) for z in (SB + 2, SB - 9)])))
    ls = [(-41, -27), (2, -31.5), (45, 15.5), (-39.5, 25)]
    posts = [common(cyl((x, y, FLOOR), (0, 0, 1), 3.9, 8.5), fuse(skirt(-0.8), prism(inset_poly(foot, .8), 0, 4))) for x, y in ls]
    webs = [common(box(-49.5, -41, -28.2, -25.8, FLOOR, 12), skirt(-.8)), common(box(.8, 3.2, -39, -33, FLOOR, 12), skirt(-.8)), common(box(45, 51, 14.3, 16.7, FLOOR, 12), skirt(-.8)), common(box(-47, -39, 23.8, 26.2, FLOOR, 12), skirt(-.8))]
    robe = cut(robe, cav)
    pads = [common(cyl(P(x, y, SB - 0.1), neg(n), 5.2, 3.2), knee()) for x, y in sp]
    robe = fuse(robe, *posts, *webs, *pads, dial_ribs(dial))
    boot = hull([(-48, -49, 0), (-31, -49, 0), (-49, -24, 0), (-29, -24, 0), (-46, -49, 5), (-33, -49, 5), (-47, -34, 13), (-31, -34, 13), (-46, -26, 15), (-32, -26, 15)])
    shin = limb((-39, -31, 11), 8.6, (-35, -29, 32), 10.0, 8)
    guard = hull([(-44, -41.5, 12), (-34, -41.5, 12), (-46, -35, 12), (-32, -35, 12), (-41, -41, 30), (-31, -41, 30), (-44, -34, 32), (-28, -34, 32)])
    robe = fuse(robe, cut(common(fuse(boot, shin, guard), big(0, 60)), cav))
    folds = [limb((x0, y0, 0.5), 1.0, (x1, y1, ZW), 1.0, 6) for x0, y0, x1, y1 in ((52.2, -4, 35.4, 8), (46.6, 27.5, 33.6, 20), (-46.9, 25, -29.6, 30), (-33.5, 42.4, -14, 40.6), (28, 45.6, 21, 38))]
    ts = [(-15, 24), (17, 24)]
    robe = cut(robe, *[common(f, cut(skirt(1), skirt(-0.8))) for f in folds], slate_o(0.15), dial_cuts(dial), dial_room(dial, (0, -1)).intersect(fuse(hous(-PANEL), skirt(-PANEL), knee(-PANEL))),
               usb_cut(tray), *[cyl((x, y, FLOOR - 1), (0, 0, 1), M3_TAP / 2, 8.2) for x, y in ls],
               *[cyl(P(x, y, SB - 12), n, M3_CLR / 2, 14) for x, y in sp], *[cyl((x, y, ZW - 5), (0, 0, 1), M3_CLR / 2, 8) for x, y in ts],
               cyl((1, 20, ZW - 6), (0, 0, 1), 8, 9), big(-9, 0))
    r.add("nightveil_robe", solid_only(robe), INDIGO, explode=(0, 0, 0), note="Print standing. The longest print of the set.")
    r.add("nightveil_service_cover", lid(inner, ls, tray), DEEP, explode=(0, 0, -60), note="Print flat. Glue 10 coins to its front half as weight.")

    # ---- torso with both arms
    lv = [(ZW, [(-23, -2), (24, -5), (28, 10), (21, 30), (-17, 32), (-28, 14)]), (58, [(-24, -2), (25, -5), (30, 12), (22, 32), (-20, 33), (-30, 14)]),
          (80, [(-31, 5), (31, 4), (31, 24), (13, 33), (-13, 33), (-31, 24)]), (88, [(-15, 7), (15, 7), (14, 26), (-14, 26)])]
    lay = [[(x, y, z) for x, y in q] for z, q in lv]
    tor = lambda g=0.0: fuse(*[hull(lay[i] + lay[i + 1], g) for i in range(3)])
    tcav = fuse(hull(lay[0] + lay[1], -WALL), hull(lay[1] + lay[2], -WALL), prism(inset_poly(lv[0][1], WALL), ZW - 1, ZW + 3), prism(inset_poly(lv[1][1], WALL + .6), 52, 62))
    rarm = fuse(chain([(32, 16, 77), (44, 13, 60), (45, -3, 43)], [10, 8.0, 6.4], 8), hull([(39, -13, 36), (50, -13, 36), (39, 0, 37), (51, 0, 37), (40, -12, 44), (50, -12, 44), (40, 0, 48), (51, 0, 48)]))
    ztop = P(0, 22, 0)[2]
    larm = fuse(chain([(-32, 16, 77), (-46, 10, 81.5), (-30, -11, 86.5)], [10, 7.6, 5.8], 8),
                hull([(-32, -17, 81), (-17, -17, 81), (-32, -4, 82), (-17, -4, 82), (-31, -15, 89), (-19, -15, 88), (-31, -6, 91), (-19, -6, 90)]),
                *[hull([(x, -15, 82), (x + 3.6, -15, 82), (x, -20.5, 81), (x + 3.6, -20.5, 81), (x, -20.5, 74), (x + 3.6, -20.5, 74), (x, -17.2, 74), (x + 3.6, -17.2, 74), (x, -15, 88), (x + 3.6, -15, 88)]) for x in (-31.4, -26.8, -22.2)])
    pad_ = lambda s: hull([(s * x, y, z) for x, y, z in ((22, 4, 84), (22, 28, 84), (41, 6, 78), (41, 26, 78), (43, 8, 70), (43, 24, 70), (30, 6, 88), (30, 26, 88), (30, 2, 74), (30, 30, 74))])
    torso = fuse(tor(), rarm, larm, pad_(1), pad_(-1))
    torso = cut(common(torso, box(-52, 52, -60, 60, 0, 200)), tcav)
    torso = fuse(torso, *[common(cyl((x, y, ZW), (0, 0, 1), 4.0, 12), tor(-0.5)) for x, y in ts])
    # lit fold: a slab over the chest, two LEDs load from behind through the torso
    slab_pts = [(10.5, -13.5, 53), (25, -13.5, 51), (13.5, -11.5, 82), (29, -10.5, 82), (10.5, 2, 51), (28, 2, 51), (12.5, 8, 82), (30, 8, 82)]
    slab = lambda g=0.0: hull(slab_pts, g)
    fold_led = [((18.0, -8.6, 60.3), (0, 1, 0)), ((20.6, -7.6, 74.6), (0, 1, 0))]
    torso = cut(torso, slab(0.15), slate_o(0.3), knee(0.25), hous(0.4), thigh(0.3),
                *[cyl((x, y, ZW - 1), (0, 0, 1), M3_TAP / 2, 11) for x, y in ts], cyl((0, 16, 78), (0, 0, 1), 6.5, 20),
                *[common(cyl((p[0], 0, p[2]), (0, 1, 0), 5.0, 14), big(0, 200)) for p, d in fold_led], big(-5, ZW))
    r.add("nightveil_torso", solid_only(torso), INDIGO, explode=(0, 12, 44), note="Print standing on the waist.")

    # ---- hood and mask
    hood_o = lambda g=0.0: hull([(s * x, y, z) for s in (-1, 1) for x, y, z in ((20, 5, 83), (18, 35, 84), (25, 0, 99), (23.5, 33, 101), (15, -7, 109), (0, -11, 118.5), (0, 12, 126), (13, 33, 114), (0, 41, 108), (17, -4, 87))], g)
    mouth = [(-13.5, 82), (13.5, 82), (18.4, 97.5), (11, 109), (0, 114.5), (-11, 109), (-18.4, 97.5)]
    opening = lambda g=0.0, y0=-40, y1=22: hull([(x, y, z) for x, z in mouth for y in (y0, y1)], g)
    hood = cut(hood_o(), opening(0, -40, 22), hull([(x * 0.8, 21, 97 + (z - 97) * .8) for x, z in mouth] + [(x * 0.45, 32, 97 + (z - 97) * .45) for x, z in mouth]),
               tor(0.1), cyl((0, 16, 76), (0, 0, 1), 7, 22))
    seams = [limb((0, -12, 119.5), 0.9, (0, 13, 127), 0.9, 6), limb((0, 13, 127), 0.9, (0, 42, 108), 0.9, 6)]
    hood = cut(hood, *seams)
    mo = lambda g=0.0: common(hull([(s * x, y, z) for s in (-1, 1) for x, y, z in ((0, -4.6, 93), (0, -1.5, 105), (6, -1.8, 84), (17.6, 5, 97.5), (10.6, 4, 108.4), (0, 3, 113.5), (12.8, 4, 82.6), (17.6, 18, 97.5), (10.6, 18, 108.4), (0, 18, 113.5), (12.8, 18, 82.6))], g), box(-40, 40, -40, 17.8, 82.8, 120))
    mask = cut(mo(), box(-13.6, 13.6, 5.2, 40, 90.2, 103.8), box(-6, 6, 9, 40, 80, 100), tor(0.15))
    leds = [((s * 6.8, 6.6, 97), (0, 1, 0)) for s in (-1, 1)]
    slit = lambda s, g=0.0: hull([(s * x, y, z) for y in (-30, 6) for x, z in ((2.6 - g, 95.0 - g), (12.8 + g, 98.8), (12.2 + g, 100.4 + g), (5.4, 98.0 + g))])
    wrap = [limb((-20, -1.2, z0), 0.8, (20, -1.2, z1), 0.8, 6) for z0, z1 in ((92.5, 90.0), (88.2, 87.2))]
    mask = cut(mask, slit(1), slit(-1), *[common(hull([(x, y, z + dz) for x, z in ((-20, a), (20, b)) for y in (-20, 10) for dz in (-.45, .45)]), cut(mo(1), mo(-0.8))) for a, b in ((92.6, 90.2), (87.4, 88.8))])
    eyes = fuse(box(-13.2, 13.2, 5.3, 6.5, 93.4, 101.6), *[common(slit(s, -0.12), mo(0.35)) for s in (-1, 1)])
    r.add("nightveil_hood", solid_only(hood), INDIGO, down=(0, 0, -1), explode=(0, 14, 82), note="Print standing.")
    r.add("nightveil_mask", solid_only(mask), DEEP, down=(0, 1, 0), explode=(0, -34, 82), note="Print with the back on the plate.")
    r.add("nightveil_eyes", solid_only(eyes), VIOLET, material="translucent PETG or PLA", down=(0, 1, 0), explode=(0, -14, 82), note="Eye diffuser, goes in from behind.")

    # ---- scarf
    cx, cyy = 0, 17
    ringp = [(cx + 25.5 * math.cos(a), cyy + 20.5 * math.sin(a), 85.5 + (-3.2 * math.sin(-a) if math.sin(a) < 0 else 0.0) * -1) for a in np.radians(np.arange(-90, 271, 30))]
    collar = chain(ringp, [6.4] * len(ringp), 8, squash=1.0)
    tail = chain([(12, 36, 86), (19, 38.5, 72), (25, 37, 56), (33, 30, 42)], [8.5, 9, 8.2, 3.0], 8, squash=0.55)
    scarf = fuse(collar, slab(), tail)
    arms_cut = [rarm, larm, pad_(1), pad_(-1)]
    scarf = cut(common(scarf, box(-52, 52, -60, 47.5, ZW + .4, 200)), *[a for a in arms_cut], tor(0.12), hood_o(0.15), slate_o(0.35), hous(0.3), mo(0.2))
    lit = lambda g=0.0, y0=-40.0, y1=-9.8: hull([(x, y, z) for y in (y0, y1) for x, z in ((13.4 - g, 53.5), (18.0 + g, 53.0), (26.0 + g, 80.4), (21.4 - g, 80.6))])
    lit_s = common(lit(-0.12), slab(0.5))
    scarf = cut(scarf, common(lit(0.0, -40, -8.5), slab(3)), *[led_pocket((p[0], p[1] - 0.6, p[2]), d, 30) for p, d in fold_led])
    r.add("nightveil_scarf", solid_only(scarf), PLUM, explode=(0, -8, 62), note="Accent panel. Print standing.")
    r.add("nightveil_scarf_light", solid_only(lit_s), VIOLET, material="translucent PETG or PLA", down=(0, 1, 0), explode=(0, -40, 62), note="Lit fold, press in from the front.")

    # ---- sash around the dial
    sash = plate(dial, [(-14.6, 14.6), (14.6, 14.6), (15.6, -9), (13.5, -27.6), (6.5, -15.5), (0.5, -27.8), (-7, -15), (-13, -26), (-15.6, -8)], 0.05, 1.8)
    sash = cut(sash, cyl((0, 0, -1), (0, 0, 1), 11.8, 5).moved(dial), slate_o(0.3))
    r.add("nightveil_sash", solid_only(sash), PLUM, down=neg(nd), explode=(12, -34, 0), note="Print flat. Swappable accent panel.")

    leds = leds + fold_led
    fit_core(r, lcd, dial, pause, tray, leds, knob(11.0, 15, 14, 1.8, 1.2, 2.6), "#a0527f", DEEP,
             ex=dict(lcd=(-14, -18, 12), clamp=(-14, -4, 12), dial=(12, -14, 0), pause=(-14, -56, 12), cap=(-14, -74, 12), knob=(12, -58, 0), tray=(0, 0, -30), led0=(0, 0, 82), led1=(0, 0, 82), led2=(0, -20, 62), led3=(0, -20, 62)))
    r.info.update(leds=leds, face=26, usb=tray)
    return r
