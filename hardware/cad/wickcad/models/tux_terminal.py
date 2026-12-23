"""Tux Terminal: the Linux penguin with a tiny terminal in its flippers.

Tux was drawn by Larry Ewing (lewing@isc.tamu.edu) with The GIMP. This model is
a new three dimensional interpretation and keeps that credit.
"""
from .. import common as C
from .. import sculpt as S
from ..common import CARRIER_SCREWS, FIT, M3_CLR, M3_HEAD, M3_TAP, MX_WELL, Robot, knob, nrm, neg
from ..geo import V, cq, math, np, tilt_loc, wpt, wpts
from ..sculpt import exact

BLACK, WHITE, GOLD, YELLOW, MOUTH, ICE, GREY = "#2c2b2e", "#efece6", "#dda63f", "#ee981a", "#c4501a", "#d4ece4", "#4b484d"
Z0 = 11.0           # top of the ice floe
TOP = 144
K = 1.09


def build():
    r = Robot("tux_terminal", "Tux Terminal")
    lcd = tilt_loc((0, -44.5, 67.5), 12)
    at = lambda x, y, z=0: lcd * cq.Location(V(x, y, z))
    dial, pause = at(11.2, -26.2), at(-15.6, -26.0)
    n = nrm(lcd)
    tray = cq.Location(V(-2.5, 41.0, Z0))

    # ---- terminal: slim bevelled housing, its back stands inside the body
    q = [(-32.4, 13), (-28.4, 17.0), (28.4, 17.0), (32.4, 13), (32.4, -25), (28.0, -40.0), (-28.0, -40.0), (-32.4, -25)]
    back = -23.0
    lift = 1.6                                     # raised frame around display and keys
    def shell(g=0.0, z1=0.0, z0=back):
        c = np.mean(q, 0)
        return [tuple((np.array(p) - c) * (1 + g / 34) + c) + (z,) for p in q for z in (z0, z1)]
    L = S.loc4(lcd)
    term_o = lambda g=0.0: S.block(S.pts_at(L, shell()), 0.0, g)
    term = S.block(S.pts_at(L, shell(0, lift)), 3.4)
    recess = S.place(L, S.rhull([(x, y, 6.0) for x in (-23.5, 23.5) for y in (-13.0, 13.0)], 1.0) + S.hullm([(sx * a, sy * b, z) for sx in (-1, 1) for sy in (-1, 1) for a, b, z in ((23.6, 13.2, 0), (25.2, 14.8, 1.7))]))
    low = S.place(L, S.hullm([(x, y, z) for (x, y), z in [(p, 0.0) for p in ((-26.5, -15.9), (26.5, -15.9), (26.5, -27), (20.5, -37.5), (-20.5, -37.5), (-26.5, -27))] + [(p, 1.7) for p in ((-28.0, -14.7), (28.0, -14.7), (28.0, -27.3), (21.3, -38.7), (-21.3, -38.7), (-28.0, -27.3))]]))
    hollow = S.place(L, S.hullm([(x * 0.91, (y + 11) * 0.88 - 11, z) for x, y in q for z in (-C.PANEL, back - 1)]))
    term = S.sub(term, hollow, recess, low)
    inside = term_o(-0.4)
    ts = [(-23.0, -14.0), (23.0, -14.0)]           # screws from below through a shelf in the body
    zs = 31.0
    term = S.add(term, exact(C.lcd_ribs(lcd)) ^ inside, exact(C.dial_ribs(dial)) ^ inside, exact(C.pause_add(pause)) ^ inside)
    foot_blk = [S.boxm(x - 5.0, x + 5.0, y - 6.0, y + 5.2, zs, zs + 11) for x, y in ts]
    term = S.add(term, *[b ^ term_o(0.0) for b in foot_blk])
    term = S.sub(term, S.place(S.loc4(dial), S.cylm((0, 0, .02), (0, 0, 1), 12.4, 9)), C.clamp_room(lcd), S.place(L, S.boxm(-27.8, 23.8, -13.85, 13.85, -12, -C.PANEL - .05)) - exact(C.lcd_ribs(lcd)), exact(C.dial_room(dial, (0, -1))) ^ term_o(-.6), exact(C.lcd_cuts(lcd)), exact(C.dial_cuts(dial)), exact(C.pause_cuts(pause)), *[S.cylm((x, y, zs - 6), (0, 0, 1), M3_TAP / 2, 15.5) for x, y in ts])
    r.add("tux_terminal_box", S.keep(term), GREY, down=n, explode=(0, -44, 0), support="tree", note="Print face down.")

    # ---- body with flippers, one soft shape (sculpted in its own scale K)
    def W(f):
        return lambda P: f((P - S.A(0, 0, Z0)) / S.F(K) + S.A(0, 0, Z0)) * S.F(K)

    def up(p):
        return np.array((0, 0, Z0)) + (np.asarray(p, float) - (0, 0, Z0)) * K

    def cv(f, lo, hi, **k):
        return S.carve(W(f), up(lo), up(hi), **k)

    core = S.U(S.ell((0, 5, 45), (45.5, 40.5, 50)), S.ell((0, 5, 25), (43.5, 40, 30)), k=14)
    head = S.U(S.ell((0, 1, 112.5), (30.0, 27, 28.5)), S.ell((0, 2, 96), (29, 26, 24)), k=10)
    trunk = S.U(core, head, k=30)
    arm = S.Tube([(25, 5, 88), (39, 1, 73), (47.5, -9, 55), (44.5, -25, 45), (36.0, -35.5, 43)], [9, 13, 14.0, 12.0, 8.5], squash=0.92, n=14)
    armf = S.mirror(arm)
    crease = lambda P: 1.1 * np.exp(-((armf(P) - trunk(P)) / 1.6) ** 2) * S.step(86, 74, P[:, 2])
    floor = S.plane((0, 0, Z0), (0, 0, -1))
    full = S.bump(S.U(trunk, armf, k=7), lambda P: -crease(P))
    body = S.I(full, floor)
    lo, hi = (-64, -52, Z0), (64, 50, TOP + 1)
    wall = 2.6
    bodym = cv(body, lo, hi)
    cavity = cv(S.I(S.off(trunk, -wall), S.plane((0, 0, Z0 - 2), (0, 0, -1))), (-50, -45, Z0 - 2), (50, 48, TOP))

    # belly: white inlay that follows the round front
    oval = lambda g: (lambda P: (np.sqrt((P[:, 0] / (31.5 + g)) ** 2 + ((P[:, 2] - 49) / (46 + g)) ** 2) - 1) * 31)
    front = S.plane((0, -6, 0), (0, 1, 0))
    belly = cv(S.I(S.off(trunk, 0.5), S.neg_(S.off(trunk, -1.5)), oval(0), front, floor, k=0.8), (-36, -45, Z0), (36, 0, 99))
    belly_cut = cv(S.I(S.off(trunk, 3), S.neg_(S.off(trunk, -1.7)), oval(FIT), front), (-36, -48, Z0 - 3), (36, 0, 99))
    arm_keep = cv(S.off(armf, 0.25), (-64, -52, 25), (64, 25, 105))
    belly = belly - arm_keep
    bodym = S.sub(bodym, cavity, belly_cut - cv(armf, (-64, -52, 25), (64, 25, 105)))

    # eyes sit on the head like polished buttons
    eyes, leds = [], []
    for s in (-1, 1):
        c = np.array((s * 9.3, -22.6, 116.5))
        d = np.array((-s * 0.34, 0.93, 0.10)); d /= np.linalg.norm(d)
        yaw = math.degrees(math.atan2(-d[0], d[1]))
        e = lambda g=0.0, c=c, yaw=yaw: S.ell(c, (8.8 + g, 4.6 + g, 13.2 + g), rx=8, rz=yaw)
        pc = c + np.array((-s * 1.0, -2.6, -2.2))
        p = lambda g=0.0, pc=pc, yaw=yaw: S.ell(pc, (5.0 + g, 3.0 + g, 7.8 + g), rx=8, rz=yaw)
        eyes.append((s, c, d, e, p, pc))
        leds.append((tuple(up(c) + d * 5.4), tuple(d)))
    seats = [S.cylm(up(c) + d * 1.5, d, 8.3, 7.0) ^ cv(S.off(trunk, -0.6), (-32, -32, 95), (32, 10, 140), h=0.8) for s, c, d, *_ in eyes]
    bodym = S.add(bodym, *seats)
    for s, c, d, e, p, pc in eyes:
        bodym = S.sub(bodym, cv(e(0.15), c - 15, c + 15), S.cylm(up(c) + d * 1.5, d, 6.65, 9.5))
    brk = lambda P: np.c_[P[:, 0], P[:, 1], P[:, 2] - 0.015 * P[:, 0] ** 2].astype(np.float32)       # the smile
    upper = S.U(S.ell((0, -24, 100.4), (19.4, 16.5, 5.0)), S.ell((0, -23.5, 103.6), (10.5, 13.8, 6.8)), k=8)
    dn = S.ell((0, -20.5, 94.4), (17.0, 16.5, 9.6))
    gape = S.I(S.ell((0, -34, 97.8), (14.2, 18, 9.6)), S.plane((0, 0, 98.4), (0, 0, 1)), k=1.0)
    bk = S.D(S.U(upper, dn, k=3.5), gape, k=1.0)
    beakf = lambda P: bk(brk(P)) * 0.86
    beak = cv(beakf, (-24, -48, 82), (24, -4, 116), h=min(0.4, S.QUALITY["h"]))
    inner = cv(S.off(trunk, 0.15), (-30, -34, 78), (30, 10, 120), h=0.6)
    beak = beak - inner
    tong = lambda P: S.I(S.U(S.plane((0, -29.5, 0), (0, -1, 0)), S.ell((0, -29, 89.0), (8.5, 7.5, 4.5)), k=2), S.off(gape, .9))(brk(P)) * 0.86
    tongue = cv(tong, (-16, -42, 86), (16, -10, 104), h=0.35) - inner
    tongue_c = cv(S.off(tong, 0.15), (-16, -42, 86), (16, -10, 104), h=0.35)
    beak = S.keep(beak - tongue_c)
    pin = S.cylm(up((0, -18, 97.5)), (0, -1, 0), 2.0, 9)
    beak = S.add(beak, pin)
    beak_c = cv(S.off(beakf, 0.15), (-24, -48, 82), (24, -4, 116))
    bodym = S.sub(bodym, S.cylm(up((0, -10, 97.5)), (0, -1, 0), 2.15, 18), beak_c - inner)
    belly = S.sub(belly, beak_c, tongue_c)

    # shelf inside the body that carries the terminal
    shelf = S.boxm(-32, 32, -24, -4, zs - 3.0, zs - 0.2) ^ cv(S.off(trunk, -0.6), (-50, -45, 15), (50, 48, 40), h=0.8)
    shelf = S.sub(shelf, S.boxm(-16.5, 16.5, -30, -9, 0, 60))
    bs = [(-35.0, 16), (35, 16), (-30, -21), (30, -21)]
    bosses = [S.cylm((x, y, Z0), (0, 0, 1), 4.0, 11.5) for x, y in bs]
    webs = [S.hullm([(x + a * (0 if k else 1), y + b * (0 if k else 1), Z0 + (24 if k else z)) if not k else (x * 1.25, y * 1.25, Z0 + 26) for a, b, z in ((3, 3, 11), (-3, 3, 11), (3, -3, 11), (-3, -3, 11)) for k in (0, 1)]) for x, y in bs[:2]]
    in_skin = cv(S.I(S.off(trunk, -0.7), floor), (-50, -45, Z0), (50, 48, 70), h=0.8)
    bodym = S.add(bodym, shelf, *[b ^ in_skin for b in bosses + webs])
    bodym = S.sub(bodym, term_o(0.25), exact(C.usb_cut(tray, 14)), exact(C.lcd_room(lcd)) ^ S.boxm(-60, 60, -60, 60, zs, 90),
                  *[S.cylm((x, y, Z0 - 1), (0, 0, 1), M3_TAP / 2, 11.5) for x, y in bs],
                  *[S.cylm((x, y, Z0 - 1), (0, 0, 1), M3_CLR / 2, 30) for x, y in ts], *[S.cylm((x, y, Z0 - 1), (0, 0, 1), 3.4, zs - 3.0 - Z0 + 1) for x, y in ts])
    belly = S.sub(belly, term_o(0.25))

    # ---- big feet, soles to the owner
    feet = []
    for s in (-1, 1):
        fr = S.frame((s * 4.0, -46.5, Z0 - 11.0), rx=9, rz=s * 7)
        sole = S.flat([(s * x, z) for x, z in ((16.5, 20.6), (19, 13.6), (26, 10.6), (35, 10), (43.7, 17), (57.7, 33), (60.4, 41.7), (57.7, 47), (51.6, 47.9), (47.4, 45.8), (43.7, 49.6), (35.8, 52), (29.6, 49.6), (24.4, 43.5), (19, 33))], 6.6, 4.2)
        ankle = S.cap((s * 36, 4, 24), (s * 29, 26, 24), 10, 9)
        ff = S.at(fr, S.U(sole, ankle, k=6))
        feet.append((s, ff, fr))
    for s, ff, fr in feet:
        nm = "left" if s < 0 else "right"
        lo_, hi_ = (min(s * 14, s * 74), -62, Z0), (max(s * 14, s * 74), 0, 58)
        fm = cv(S.I(ff, floor), lo_, hi_)
        fm = S.sub(fm, cv(S.off(full, 0.2), lo_, hi_, h=0.6), term_o(0.4), S.place(L, S.hullm([(x * 1.02, y * 1.02, z) for x, y in q for z in (0, 2.5)])))
        fx = (s * 43, -43)
        fm = S.sub(S.keep(fm), S.cylm((*fx, Z0 - 1), (0, 0, 1), M3_TAP / 2, 13))
        r.add(f"tux_foot_{nm}", S.keep(fm), YELLOW, explode=(s * 24, -26, 8), support="tree", note="One screw from below through the floe.")
    r.add("tux_body", S.keep(bodym), BLACK, explode=(0, 14, 30), support="tree", note="Print standing, open side down.")
    for m in belly.decompose():
        b = m.bounding_box()
        if m.volume() < 60:
            continue
        nm, e = ("belly_low", (0, -30, -6)) if b[5] < 40 else ("belly", (0, -30, 40)) if b[0] * b[3] < 0 else (("belly_side_left", (-30, -30, 20)) if b[0] < 0 else ("belly_side_right", (30, -30, 20)))
        r.add(f"tux_{nm}", m, WHITE, down=(0, 1, 0), explode=e, support="tree", note="Accent panel, print lying on its back.")
    for s, c, d, e, p, pc in eyes:
        nm = "left" if s < 0 else "right"
        em = S.sub(cv(e(), c - 15, c + 15, h=0.3), cv(p(0.1), pc - 9, pc + 9, h=0.3), beak_c)
        em = S.sub(em, S.cylm(up(c) + d * 2.2, d, 20, 20))
        head_c = cv(S.off(trunk, .1), c - 16, c + 16, h=.35)
        r.add(f"tux_eye_{nm}", S.keep(em), WHITE, material="translucent white PETG or PLA", down=tuple(d), explode=(0, -56, 30), note="Diffuser, covers the eye LED.")
        glint = S.sph(pc + np.array((1.2, -3.4, 4.0)), 1.25)
        pm = S.sub(cv(p(), pc - 9, pc + 9, h=0.25), beak_c, head_c)
        gl = cv(glint, pc - 6, pc + 6, h=0.2) ^ pm
        r.add(f"tux_pupil_{nm}", S.keep(pm - cv(S.off(glint, 0.05), pc - 6, pc + 6, h=0.2)), "#1a1a1c", "PLA, matte", down=tuple(d), explode=(0, -74, 30), note="Glue into the eye.")
        r.add(f"tux_glint_{nm}", S.keep(gl), WHITE, down=tuple(d), explode=(0, -80, 30), note="A dot of white paint does the same job.")
    r.add("tux_beak", S.keep(beak), YELLOW, down=(0, 1, 0), explode=(0, -46, 30), support="tree", note="Print with the back on the plate. The pin centres it.")
    r.add("tux_mouth", S.keep(tongue), MOUTH, explode=(0, -62, 24), note="Slides in from the front.")

    # ---- ice floe: base plate, light guide and service cover in one
    out = [(-60, -20), (-55, -47), (-34, -61), (-14, -56.5), (9, -61), (27, -57), (55, -60), (63, -36), (57, -6), (61, 18), (46, 44), (18, 51), (-14, 48), (-40, 51), (-58, 30), (-55, 4)]
    top = [(x * 0.955, y * 0.955) for x, y in out]
    mid = [(x * (1.0 if i % 2 else 1.015), y * (1.0 if i % 2 else 1.015)) for i, (x, y) in enumerate(out)]
    wedge = lambda a, za, b, zb: S.add(*[S.hullm([(*a[i], za), (*a[i - 1], za), (0, 0, za), (*b[i], zb), (*b[i - 1], zb), (0, 0, zb)]) for i in range(len(a))])
    bot = [(x * 0.93, y * 0.93) for x, y in out]
    floe = S.add(wedge(bot, 0, mid, 3.4), wedge(mid, 3.3, top, Z0))
    floe_led = [((s * 15.5, -35.0, 4.6), (0, 0, 1)) for s in (-1, 1)]
    heads = [(x, y) for x, y in bs] + [(s * 43, -43) for s in (-1, 1)] + [tuple(wpt(tray, (x, y, 0))[:2]) for x, y in CARRIER_SCREWS]
    floe = S.sub(floe, *[S.cylm(p, d, C.LED_POCKET / 2, 8) for p, d in floe_led], S.boxm(-15.5, 15.5, -37, -33, 6, 12), S.boxm(-3, 3, -37, -20, 6, 12),
                 *[S.cylm((x, y, -1), (0, 0, 1), M3_CLR / 2, 14) for x, y in heads], *[S.cylm((x, y, -1), (0, 0, 1), M3_HEAD / 2 + 0.2, 1 + Z0 - 3.4) for x, y in heads],
                 *[S.cylm((x, y, -1), (0, 0, 1), 3.4, 14) for x, y in ts])
    r.add("tux_ice_floe", S.keep(floe), ICE, material="translucent PETG or PLA", explode=(0, 0, -44), note="Print flat. Service cover: screws from below open the robot.")
    leds = leds + floe_led
    C.fit_core(r, lcd, dial, pause, tray, leds, gold_dial(), GOLD, GREY, knob_mat="silk PLA, gold",
               ex=dict(lcd=(0, -22, 0), clamp=(0, -8, 0), dial=(0, -22, 0), pause=(0, -66, 0), cap=(0, -84, 0), knob=(0, -84, 0), tray=(0, 10, -14), led0=(0, -42, 30), led1=(0, -42, 30), led2=(0, 0, -30), led3=(0, 0, -30)))
    r.info.update(leds=leds, face=14, usb=tray)
    return r


def gold_dial():
    return knob(11.4, 13.5, 48, 0.55, 0.7, 0.6)
