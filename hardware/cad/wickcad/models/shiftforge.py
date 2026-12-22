"""Shiftforge: a pit crew mech that looks ready to fold into a race car."""
from ..common import *
from ..geo import *

STEEL, DARK, ORANGE, TYRE, CYAN = "#8b8c90", "#3a3c42", "#d9601a", "#1c1d20", "#35e6ee"
PZ = 20.0           # top of the launch pad


def build():
    r = Robot("shiftforge", "Shiftforge")
    lcd = tilt_loc((0, -21, 86), 10)
    at = lambda x, y, z=0: lcd * cq.Location(V(x, y, z))
    dial, pause = at(6, -24.4), at(-15.8, -26.2)
    n = nrm(lcd)
    L = lambda pts, g=0.0: hull(wpts(lcd, pts), g)

    # ---- launch pad: controller, underglow, weight
    foot = [(-52, -34), (-40, -47), (40, -47), (52, -34), (52, 38), (43, 48), (-43, 48), (-52, 38)]
    tray = cq.Location(V(-3, 48 - PANEL - 0.6, FLOOR))
    pad = prism(foot, 0, PZ - 4)
    pad = fuse(pad, hull([(x, y, PZ - 4) for x, y in foot] + [(x, y, PZ) for x, y in inset_poly(foot, 4)]))
    inner = inset_poly(foot, PANEL)
    cav = fuse(prism(inner, -1, PZ - 4.6), hull([(x, y, PZ - 4.6) for x, y in inner] + [(x, y, PZ - WALL) for x, y in inset_poly(inner, 2.4)]))
    pad = cut(pad, cav)
    lid_pts = [(-44, -30), (44, -30), (-43.5, 36), (43.5, 36)]
    glow_leds = [((sx * 9.5, -40.4, 9.6), (0, 1, 0)) for sx in (-1, 1)]
    glow_box = box(-20, 20, -46, -36.6, FLOOR + 0.3, PZ - 1)
    legs_scr = [(sx * x, y) for sx in (-1, 1) for x, y in ((31, -26), (31, -8))]
    spine_scr = [(-20, 39.5), (20, 39.5), (0, 20.5)]
    pad = fuse(pad, common(glow_box, fuse(pad, cav)), common(fuse(lid_bosses(lid_pts, 11.0), *[box(min(x, 1.12 * x), max(x, 1.12 * x), y - 1.2, y + 1.2, FLOOR, FLOOR + 11) for x, y in lid_pts]), fuse(prism(inset_poly(foot, 1), 0, PZ - 1))))
    pad = cut(pad, box(-17, 17, -44.4, -40.4, 5.4, 13.8), box(-15.5, 15.5, -50, -40, 7.0, 12.2), *[led_pocket(p, d, 10) for p, d in glow_leds],
              usb_cut(tray), box(-13, 13, 27, 40, 5, PZ + 1), lid_taps(lid_pts, 11.0),
              *[cyl((x, y, 5), (0, 0, 1), M3_CLR / 2, 30) for x, y in legs_scr + spine_scr])
    r.add("shiftforge_pad", solid_only(pad), DARK, down=(0, 0, 1), explode=(0, 0, -34), note="Print upside down, the top face on the plate.")
    r.add("shiftforge_service_cover", lid(inner, lid_pts, tray), DARK, explode=(0, 0, -100), note="Print flat. Glue 12 to 16 coins to its inside front as weight.")
    r.add("shiftforge_underglow", fuse(box(-16.8, 16.8, -44.3, -43.1, 5.6, 13.6), box(-15.3, 15.3, -47.2, -43.2, 7.2, 12.0)), CYAN, material="translucent PETG or PLA",
          down=(0, 1, 0), explode=(0, -40, -34), note="Status light bar.")

    # ---- chest: front half carries the panel, back half carries the spine
    outl = [(-34, 23.4), (34, 23.4), (35, -10), (31, -40.2), (-31, -40.2), (-35, -10)]
    bk = [(-29, 17), (29, 17), (30, -10), (25, -33), (-25, -33), (-30, -10)]
    tor_pts = [(x, y, 0) for x, y in outl] + [(x, y, -22) for x, y in outl] + [(x, y, -31) for x, y in bk]
    torso = lambda g=0.0: L(tor_pts, g)
    half = lambda z0, z1: L([(sx * 80, sy * 90, z) for sx in (-1, 1) for sy in (-1, 1) for z in (z0, z1)])
    SEAM = -22.0
    chest = common(cut(torso(), torso(-PANEL)), half(SEAM, 5))
    posts = [(-28.0, 17.0), (28.0, 17.0), (-27.0, -34.2), (27.0, -34.2)]
    P = lambda x, y, z: wpt(lcd, (x, y, z))
    back_dir = neg(n)
    post = [common(hull(list(ring(P(x, y, -14.5), n, 3.9, 12)) + list(ring(P(x, y, SEAM), n, 3.9, 12)) + [P(x * 1.2, y + (5 if y > 0 else -5), -9.0)]), common(torso(-0.6), half(SEAM, 0))) for x, y in posts]
    arm_y, arm_z = 0.0, 92.0
    chest = fuse(chest, *post, common(lcd_ribs(lcd), torso()), dial_ribs(dial), pause_add(pause))
    arm_holes = [cyl((sx * 25, y, z), (sx, 0, 0), M3_CLR / 2, 14) for sx in (-1, 1) for y, z in ((-5.5, 97), (-5.5, 85))]
    chest = cut(chest, lcd_cuts(lcd), dial_cuts(dial), pause_cuts(pause), *arm_holes,
                *[cyl(P(x, y, SEAM - 1), n, M3_TAP / 2, 9.5) for x, y in posts],
                cyl((0, -6, 95), (0, 0, 1), 5, 30), *[cyl((sx * 11, -3, 95), (0, 0, 1), M3_CLR / 2, 30) for sx in (-1, 1)])
    r.add("shiftforge_chest", solid_only(chest), STEEL, down=n, note="Print face down.")

    # orange V: two nose panels split around the display, screwless inlays
    zp = (0.05, 1.9)
    left = [(-33.6, 22.6), (-2.5, 22.6), (-6.5, 16.4), (-24.8, 16.4), (-24.8, -14.4), (-4.4, -14.4), (-4.4, -48), (-9, -48), (-29.5, -35.5), (-34.6, -10)]
    right = [(33.6, 22.6), (2.5, 22.6), (6.5, 16.4), (24.8, 16.4), (24.8, -14.4), (-3.8, -14.4), (-3.8, -48), (9, -48), (29.5, -35.5), (34.6, -10)]
    for side, polys, sgn in (("left", left, -1), ("right", right, 1)):
        pl = plate(lcd, polys, *zp)
        a = MX_WELL / 2
        pl = cut(pl, box(-a, a, -a, a, -2, 4).moved(pause), cyl((0, 0, -2), (0, 0, 1), 11.0, 8).moved(dial))
        r.add(f"shiftforge_nose_{side}", solid_only(pl), ORANGE, down=back_dir, explode=(sgn * 16, -34, 0), note="Print flat. The swappable accent panel.")

    # back half with the spine that carries the cables down to the pad
    bcol = lambda g=0.0: hull([(sx * x, y, z) for sx in (-1, 1) for x, y, z in ((16, 18, PZ), (16, 46, PZ), (15, 40, 60), (13, 6, 62), (13, 6, 84), (12, 26, 88))], g)
    flange = prism([(-25, 34.5), (25, 34.5), (22, 45.5), (-22, 45.5)], PZ, PZ + 4)
    toe = prism([(-6, 15), (6, 15), (8, 26), (-8, 26)], PZ, PZ + 5)
    back = common(cut(torso(), torso(-PANEL)), half(-60, SEAM - 0.15))
    colh = cut(bcol(), torso(0.0))
    back = fuse(back, colh, flange, toe)
    chan = hull([(sx * x, y, z) for sx in (-1, 1) for x, y, z in ((12.5, 27, PZ - 1), (12.5, 42, PZ - 1), (12, 37, 60), (10.5, 9.5, 57), (10.5, 2, 66), (10.5, 2, 80), (9.5, 23, 84))])
    back = cut(back, chan, *[cyl((x, y, PZ - 1), (0, 0, 1), M3_TAP / 2, 12) for x, y in spine_scr],
               *[cyl(P(x, y, -60), n, M3_CLR / 2, 60) for x, y in posts], *[cyl(P(x, y, -24.7), back_dir, M3_HEAD / 2 + 0.3, 40) for x, y in posts])
    fins = [box(-9.5, 9.5, 20, 60, z, z + 1.6) for z in range(30, 58, 5)]
    back = cut(back, *[common(f, cut(bcol(1), bcol(-0.9))) for f in fins])
    r.add("shiftforge_back_spine", solid_only(back), DARK, down=(0, 1, 0), explode=(0, 62, 0), note="Four M3 screws from behind open the chest.")

    # ---- legs
    for sx, side in ((-1, "left"), (1, "right")):
        m = lambda pts: [(sx * x, y, z) for x, y, z in pts]
        boot = hull(m([(13, -42, PZ), (49, -42, PZ), (50, -4, PZ), (14, 2, PZ), (17, -42, PZ + 6), (45, -42, PZ + 6), (46, -6, PZ + 13), (17, -2, PZ + 13), (18, -28, PZ + 13), (44, -28, PZ + 13)]))
        shin = hull(m([(19, -30, PZ + 11), (43, -30, PZ + 11), (43, -4, PZ + 11), (19, -4, PZ + 11), (17, -31, PZ + 25), (46, -31, PZ + 25), (45, 0, PZ + 27), (18, 0, PZ + 27)]))
        hip = hull(m([(31, -20, PZ + 22), (46, -20, PZ + 22), (45, 3, PZ + 22), (30, 3, PZ + 22), (34, -15, PZ + 48), (43, -15, PZ + 48), (42, 4, PZ + 48), (34, 4, PZ + 48)]))
        knee = hull(m([(24, -34.5, PZ + 18), (39, -34.5, PZ + 18), (22, -29, PZ + 12), (41, -29, PZ + 12), (26, -31, PZ + 26), (37, -31, PZ + 26)]))
        leg = fuse(boot, shin, hip, knee)
        x0 = 35.4
        A = lambda pts, g=0.0: hull(m([(x0 + a, y, z) for a, y, z in pts]), g)
        fore = lambda g=0.0: A([(0, -8, 74), (0, 9, 72), (0, 5, 56), (0, -20, 58), (13.4, -8, 74), (13.4, 7, 72), (15.8, 2, 58), (15.8, -18, 58), (0, -14, 53), (13, -14, 53), (4, 0, 53)], g)
        fist = lambda g=0.0: A([(0.0, -23, 58), (0.0, -10, 50), (0, -20, 47), (11, -23, 58), (12.5, -10, 52), (11, -20, 47), (0, -26.5, 52), (11, -26.5, 52)], g)
        leg = cut(leg, fore(0.3), fist(0.3), torso(0.25), plate(lcd, left, -0.2, 2.4), plate(lcd, right, -0.2, 2.4), *[cyl((sx * x, y, PZ - 1), (0, 0, 1), M3_TAP / 2, 12) for x, y in ((31, -26), (31, -8))])
        cap = lambda g=0.0: hull(m([(15, -46.3, PZ + 0.4), (47, -46.3, PZ + 0.4), (17.5, -46.3, PZ + 4.6), (44.5, -46.3, PZ + 4.6), (18.5, -31, PZ + 13.6), (43.5, -31, PZ + 13.6), (14, -34, PZ + 0.4), (48, -34, PZ + 0.4), (18.5, -31, PZ + 8), (43.5, -31, PZ + 8)]), g)
        fender = lambda g=0.0: hull(m([(43.5, -33, PZ + 10), (51.5, -26, PZ + 8), (53, 2, PZ + 7), (52.5, 8, PZ + 34), (43.5, 4, PZ + 36), (43.5, -26, PZ + 27), (43.5, 6, PZ + 9), (48, -29, PZ + 24)]), g)
        cap_s = common(cap(), box(-60, 60, -60, 60, PZ + 0.4, 80))
        leg = cut(leg, cap(0.15), fender(0.15))
        fen = cut(fender(), fist(0.3), fore(0.3), cap(0.15), *[box(-60, 60, y, y + 1.4, PZ + 11 + k * 0, PZ + 30).rotate(V(0, y, PZ + 20), V(1, y, PZ + 20), -18).intersect(cut(fender(1), fender(-0.8))) for k, y in enumerate((-15, -9, -3))])
        r.add(f"shiftforge_leg_{side}", solid_only(leg), STEEL, explode=(sx * 30, 0, -14), note="Print standing on the boot sole.")
        r.add(f"shiftforge_toe_cap_{side}", solid_only(cut(cap_s, *[cyl((sx * 31, -26, PZ - 1), (0, 0, 1), 1.6, 14)])), ORANGE, explode=(sx * 30, -34, -14), note="Print on the sole.")
        r.add(f"shiftforge_fender_{side}", solid_only(fen), ORANGE, down=(-sx, 0, 0), explode=(sx * 54, 0, -14), note="Print with the inside on the plate.")

        # ---- arm, shoulder cowl, tyre
        cowl = A([(0, 14, 88), (0, 14, 108), (0, -6, 112), (0, 10, 112), (12, 12, 110), (12, -4, 113), (17.4, 9, 100), (17.4, -2, 106), (17.4, 8, 90), (0, -8, 82), (0, 10, 82), (13, 8, 84), (13, -4, 84), (17.4, -6, 98), (0, -12, 104)])
        upper = A([(0, -8, 86), (0, 8, 86), (12, 7, 86), (12, -7, 86), (1, -8, 68), (1, 6, 68), (12, 6, 68), (12, -8, 68), (0, -8, 70), (0, 6, 70)])
        ty_c = (sx * (x0 + 1.4), -9.5, 97)
        tyre = cyl(ty_c, (sx, 0, 0), 14.0, 12.6)
        well = cyl((sx * (x0 + 0.8), -9.5, 97), (sx, 0, 0), 14.6, 14.4)
        knock = [cyl((sx * (x0 - 3), y, z), (sx, 0, 0), M3_TAP / 2, 13.5) for y, z in ((-5.5, 97), (-5.5, 85))]
        arm = fuse(cowl, upper, fore(), fist())
        hubp = cyl((sx * x0, -9.5, 97), (sx, 0, 0), 5.2, 13.4)
        knuck = [box(sx * (x0 + 6) - 7, sx * (x0 + 6) + 7, -40, -21, z, z + 0.9) for z in (50.4, 53.4)]
        arm = fuse(cut(arm, well), hubp)
        fplate = lambda g=0.0: A([(12.5, -10, 73), (12.5, 6, 71), (12.5, 1, 58), (12.5, -17, 59.5), (17.4, -8, 70), (17.4, 3, 69), (17.8, -1, 60), (17.8, -14, 61)], g)
        top_p = lambda g=0.0: A([(1.5, 11, 109), (1.5, -7, 111), (11.5, 11, 108.5), (11.5, -5, 111.5), (1.5, 9, 114), (1.5, -6, 114.8), (11, 8, 113), (11, -4, 114.6), (18.6, 4, 101), (18.6, -1, 104), (15, 9, 101), (15, -4, 105)], g)
        arm = cut(arm, fplate(0.15), top_p(0.15), *knock, *knuck, torso(0.2))
        arm = common(arm, box(min(sx * x0, sx * 60), max(sx * x0, sx * 60), -60, 60, 0, 200))
        treads = []
        for k in range(18):
            t = 2 * math.pi * k / 18
            treads.append(box(-20, 20, -0.8, 0.8, 12.9, 16).rotate(V(0, 0, 0), V(1, 0, 0), math.degrees(t)).translate(V(sx * (x0 + 7.7), -9.5, 97)))
        tyre = cut(tyre, *treads, cyl(ty_c, (sx, 0, 0), 5.45, 20), cut(cyl((ty_c[0] + sx * 5.6, -9.5, 97), (sx, 0, 0), 20, 1.4), cyl((ty_c[0] + sx * 5, -9.5, 97), (sx, 0, 0), 13.0, 3)))
        tyre = cut(tyre, cut(cyl((ty_c[0] + sx * 11.4, -9.5, 97), (sx, 0, 0), 10.4, 3), cyl((ty_c[0], -9.5, 97), (sx, 0, 0), 7.4, 20)))
        r.add(f"shiftforge_arm_{side}", solid_only(arm), STEEL, down=(-sx, 0, 0), explode=(sx * 34, 0, 10), note="Print with the flat inside on the plate.")
        r.add(f"shiftforge_tyre_{side}", solid_only(tyre), TYRE, down=(-sx, 0, 0), explode=(sx * 34, -34, 10), note="Print flat. Slides on the hub, glue it.")
        r.add(f"shiftforge_forearm_plate_{side}", solid_only(cut(fplate(), well)), ORANGE, down=(-sx, 0, 0), explode=(sx * 58, 0, 6), note="Print flat.")
        r.add(f"shiftforge_shoulder_plate_{side}", solid_only(cut(top_p(), well)), ORANGE, down=(-sx, 0, 0), explode=(sx * 54, 0, 30), note="Print on its flat inner side.")

    # ---- head
    hz = float(P(0, 23, -14)[2]) - 0.8
    H = lambda pts, g=0.0: hull([(sx * x, y, z + hz) for sx in (-1, 1) for x, y, z in pts], g)
    helm = H([(15.5, -17, 0), (17.5, 6, 0), (18, -15, 10), (17.5, 8, 14), (14, -12, 21), (13, 6, 22), (15, 10, 4)])
    crest = H([(3, -19, 17.5), (3, 7, 20), (2.0, -13, 26), (1.8, 6, 25.5), (4.5, -10, 19)])
    chin = H([(6, -21.0, -0.0), (9.5, -17, 5.4), (6, -21, 4.6), (9, -14, 0)])
    head = fuse(helm, crest, chin)
    head = cut(head, H([(14.2, -13.6, 2.4), (14.2, 6, 2.4), (14.2, -12, 13.5), (14.2, 5, 15.5), (11, -8, 18.5), (11, 4, 19)]), cyl((0, -6, hz - 3), (0, 0, 1), 5.0, 8), torso(0.1), plate(lcd, left, -0.2, 2.1), plate(lcd, right, -0.2, 2.1),
               *[cyl((sx * 11, -3, hz - 3), (0, 0, 1), M3_TAP / 2, 5) for sx in (-1, 1)])
    head = fuse(head, *[cut(cyl((sx * 11, -3, hz + 0.6), (0, 0, 1), 3.3, 7), cyl((sx * 11, -3, hz - 1), (0, 0, 1), M3_TAP / 2, 7)) for sx in (-1, 1)])
    head = cut(head, box(-14.2, 14.2, -30, -9, hz + 5.2, hz + 16.0), torso(0.1))
    leds = [((sx * 6.9, -12.7, hz + 9.2), (0, 1, 0)) for sx in (-1, 1)]
    head = cut(head, *[cyl((p[0], p[1] - 1.9, p[2]), (0, 1, 0), 6.55, 8) for p, d in leds])
    head = cut(head, *[cyl((sx * 11, -3, hz - 6), (0, 0, 1), M3_TAP / 2, 12.5) for sx in (-1, 1)])
    face = common(H([(14.0, -19.5, 5.4), (14.0, -13.2, 5.4), (14.0, -19.0, 15.8), (14.0, -13.2, 15.8), (13.0, -20.4, 9.0)]), box(-60, 60, -60, 60, 0, 200))
    slots = [hull([(sx * x, y, z + hz) for y in (-30, -10) for x, z in ((2.0, 7.6), (12.4, 9.4), (12.4, 12.4), (2.0, 10.2))]) for sx in (-1, 1)]
    recess = box(-13.0, 13.0, -14.6, -13.0, hz + 6.4, hz + 13.8)
    face = cut(face, *slots, recess)
    bar = fuse(box(-12.8, 12.8, -14.4, -13.25, hz + 6.6, hz + 13.6), *[common(hull([(sx * x, y, z + hz) for y in (-30, -14.0) for x, z in ((2.2, 7.8), (12.2, 9.55), (12.2, 12.2), (2.2, 10.0))]), H([(14.0, -18.9, 5.4), (14.0, -13.2, 5.4), (14.0, -18.4, 15.8), (14.0, -13.2, 15.8), (13.0, -19.8, 9.0)])) for sx in (-1, 1)])
    r.add("shiftforge_head", solid_only(head), STEEL, explode=(0, 0, 42), note="Print standing on the neck.")
    r.add("shiftforge_face", solid_only(face), DARK, down=(0, 1, 0), explode=(0, -52, 42), note="Print with the back on the plate.")
    r.add("shiftforge_eye_bar", solid_only(bar), CYAN, material="translucent PETG or PLA", down=(0, 1, 0), explode=(0, -36, 42), note="Eye diffuser for two LEDs.")
    for sx, side in ((-1, "left"), (1, "right")):
        fin = hull([(sx * x, y, z + hz) for x, y, z in ((17.9, -8, 4), (17.9, 5, 6), (17.6, -6, 14), (17.6, 7, 15), (20.5, -6, 6), (20.5, 3, 7), (22.8, 5, 28), (24.0, 7, 28), (22.8, 8, 27), (20.8, -4, 14))])
        fin = cut(fin, helm)
        r.add(f"shiftforge_ear_{side}", solid_only(fin), ORANGE, down=(-sx, 0, 0), explode=(sx * 24, 0, 50), note="Print flat, glue to the helmet.")

    rim = lambda: cut(cyl((0, 0, KNOB_GAP + 11.4), (0, 0, 1), 11.0, 3.0), cyl((0, 0, 0), (0, 0, 1), 9.0, 30))
    kn = knob(10.4, 15, 28, 0.8, 1.2, 0.8)
    kn = cut(kn, cut(cyl((0, 0, KNOB_GAP + 11.2), (0, 0, 1), 14, 6), cyl((0, 0, 0), (0, 0, 1), 8.85, 30)))
    kn = cut(kn, *[cyl((5.6 * math.cos(a), 5.6 * math.sin(a), KNOB_GAP + 13.2), (0, 0, 1), 1.3, 5) for a in np.radians(np.arange(0, 360, 72))])
    r.add("shiftforge_wheel_rim", rim().moved(dial), ORANGE, down=n, explode=(0, -96, 0), note="Print flat, press onto the wheel.")
    leds = leds + glow_leds
    fit_core(r, lcd, dial, pause, tray, leds, kn, DARK, DARK,
             ex=dict(lcd=(0, 24, 0), clamp=(0, 38, 0), dial=(0, 24, 0), pause=(0, -52, 0), cap=(0, -72, 0), knob=(0, -72, 0), tray=(0, 0, -72), led0=(0, -22, 42), led1=(0, -22, 42), led2=(0, -20, -34), led3=(0, -20, -34)))
    r.info.update(leds=leds, face=10, usb=tray)
    return r
