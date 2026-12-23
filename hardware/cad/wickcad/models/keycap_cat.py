"""Keycap Cat: a sleepy robot cat loafing on a miniature keyboard."""
from .. import common as C
from .. import sculpt as S
from ..common import FIT, M3_CLR, M3_TAP, PANEL, Robot, neg, nrm
from ..console import Console, DECK_Z as D, PAN
from ..geo import V, cq, math, np, wpt
from ..sculpt import exact
from .raster import rrect, slab

CREAM, MINT, LILAC, LAV, PINK, INK, KEYMINT = "#e2d3bf", "#98b39b", "#cdaef2", "#9b8bbf", "#e59aa0", "#101312", "#8fb898"
WHISK = "#4a413b"


def build():
    r = Robot("keycap_cat", "Keycap Cat")
    con = Console(half=62, dial_xy=(43, -9.5), tray_x=-10, lcd_x=-24.5, pause_x=45.8, pause_y=-1.0)
    F = S.loc4(con.front)
    n = nrm(con.lcd)

    # ---- tail first: its path sets the LEDs under the deck
    tail = S.Tube([(-30, 38, D + 10), (-45, 33, D + 9), (-51.0, 18, D + 7.5), (-49.5, 1, D + 6.6), (-40, -11.0, D + 6.6), (-26, -13.8, D + 8.4), (-13, -13.5, D + 5.6)], [5.6, 6.2, 6.4, 6.4, 6.2, 5.9, 5.0], n=12)
    tl = [con.deck_led(-47, 21), con.deck_led(-41, -7)]
    screws = [(-22, 30), (14, 30)]
    keys = [(9.8, 2.4), (27.2, 2.4)]
    kf = lambda k: S.loc4(con.on(k[0], k[1]))
    def keycap(g=0.0, z0=-1.2):
        lay = lambda a, b, rr, z, y=0.0: [S.cylm((sx * (a - rr), y + sy * (b - rr), z), (0, 0, 1), rr + g, 0.02, n=32) for sx in (-1, 1) for sy in (-1, 1)]
        return S.md.Manifold.batch_hull(lay(8.5, 9.0, 1.4, z0 - g) + lay(8.5, 9.0, 1.4, 1.0) + lay(6.6, 7.0, 1.6, 7.2, 0.6) + lay(6.1, 6.5, 1.6, 7.8, 0.6))
    dish = S.sm((0, 0.6, 7.8 + 27.0), 27.9, 120)
    base = con.body(adds=[t[0] for t in tl], cuts=[c for t in tl for c in t[1]] + [S.cylm((-4, 24, D - 6), (0, 0, 1), 8, 12)] + [S.place(kf(k), keycap(0.2)) for k in keys] +
                    [S.cylm((x, y, D - 9), (0, 0, 1), M3_CLR / 2, 12) for x, y in screws] + [slab(S.loc4(con.lcd), rrect(25.6, 14.6, 3.2), -1.25, 4), S.place(S.loc4(con.lcd), S.boxm(-27.9, 0, -13.9, 13.9, -6.5, -PANEL - .05)) - exact(C.lcd_ribs(con.lcd)), S.place(S.loc4(con.pause), S.boxm(-8, 8, -8, 8, -C.MX_SINK - 9, -C.MX_SINK - C.MX_PLATE - .05))], lined=True)
    r.add("cat_keyboard_base", base, CREAM, support="tree", note="Print standing.")
    r.add("cat_display_frame", C.lcd_liner(con.lcd, 25.4, 14.4), INK, "PLA, gloss", down=neg(n), explode=(0, -40, 10), note="Print flat, glue into its pocket.")
    r.add("cat_service_cover", con.cover(), MINT, explode=(0, 0, -62), note="Print flat. Base pan with the controller.")
    for k, nm, col in zip(keys, ("mint", "pink"), (KEYMINT, PINK)):
        r.add(f"cat_dummy_key_{nm}", S.place(kf(k), keycap() - dish), col, explode=(0, -34, 26), note="Print flat, glue into its pocket.")

    # ---- body: one soft shape, cut into colours along its panel lines
    deck = S.plane((0, 0, D), (0, 0, -1))
    rump = S.ell((-24, 18, D + 21), (24, 21.5, 23))
    chest = S.ell((12, 16, D + 17), (22, 18, 19))
    back = S.ell((-6, 19, D + 23), (24, 19, 18.5))
    torso = S.U(rump, chest, back, S.ell((-20, 20, D + 7), (27, 21.5, 20)), S.ell((8, 19, D + 6), (24, 19, 18)), k=12)
    haunch = S.ell((-24.5, 5, D + 15.5), (19.0, 14.5, 18.5), ry=-14)
    whole = S.U(torso, haunch, k=2.0)
    hollow = S.carve(S.I(S.off(torso, -2.6), S.plane((0, 0, D - 1), (0, 0, -1))), (-60, -30, D - 1), (60, 50, D + 60))
    box = ((-60, -32, D), (60, 45, D + 60))
    # mint patch on the haunch and a mint collar
    patch = lambda g: S.off(S.poly([(x, y, D + z) for x, z in ((-42, 13), (-39, 27), (-27, 34), (-17.5, 28), (-20, 14.5), (-30, 12)) for y in (-40, 14)], 3.0), g)
    seam1 = lambda P: P[:, 0] - (-5.0 + 0.012 * (P[:, 2] - D - 20) ** 2)
    slit = S.U(*[S.cap((-12.0 + dx, -8 + dx, D + 11), (-9.0 + dx, -8 + dx, D + 20), 1.25) for dx in (0, 1.5, 3)])
    bm = S.carve(S.I(S.D(torso, S.off(haunch, 0.12)), deck), *box)
    lines = S.groove(torso, seam1, 0.4, 0.8)
    bm = bm ^ S.carve(S.I(lines, deck), *box)
    head_fr = S.frame((19.5, 5.5, D + 44.5), rx=5, ry=-8, rz=-14)
    head_fr[:3, :3] *= 1.09
    hm = S.carve(S.I(S.D(haunch, S.off(tail, 0.35)), deck, S.neg_(S.off(torso, -2.7))), *box)
    pm = S.carve(S.I(S.off(haunch, 0.35), S.neg_(S.off(haunch, -1.6)), S.neg_(S.off(tail, 0.35)), patch(0)), *box)
    hm = S.sub(hm, S.carve(S.I(S.off(haunch, 3), S.neg_(S.off(haunch, -1.75)), patch(FIT)), *box), S.carve(slit, (-14, -20, D + 8), (0, 4, D + 26)))

    # ---- legs
    def paw(c, yaw, s=1.0):
        fr = S.frame(c, rz=yaw)
        toes = S.U(*[S.ell((x * s, -4.6 * s - (0.9 if abs(x) < 3 else 0), -0.6), (3.5 * s, 5.0 * s, 5.0 * s)) for x in (-5.0, 0.0, 5.0)], k=1.0)
        return S.at(fr, S.U(S.ell((0, 0, 0), (8.6 * s, 8.0 * s, 6.6 * s)), toes, k=2.0))
    larm = S.Tube([(2, 9, D + 13), (1.5, -3, D + 9.5), (9, -9.5, D + 7.6), (17.5, -11.5, D + 6.8)], [9.5, 9.0, 7.8, 6.8], n=8)
    lpaw = paw((21.5, -12.0, D + 6.4), 68, 0.92)
    left = S.U(S.groove(larm, lambda P: S.cap((6, -60, D + 8), (4, 60, D + 10), 0.01)(P) * 0 + (P[:, 0] - 6.5), 0.4, 0.8), lpaw, k=2.5)
    KH = D + 1.4 + 14.2                            # top of the dial
    rarm = S.Tube([(26, 20, D + 14), (36, 17, D + 19), (43, 6, KH + 7.6)], [9.5, 8.2, 7.0], n=8)
    rpaw = paw((43.0, -2.5, KH + 7.2), 4, 0.95)
    leg = S.cap((37, 20, D + 4), (35, 18, D + 18), 9.0, 8.0)
    right = S.U(rarm, rpaw, leg, k=3)
    lm = S.carve(S.I(S.D(left, S.off(torso, 0.12), S.off(haunch, 0.12), S.off(tail, 0.3)), deck), *box)
    rm = S.carve(S.I(S.D(right, S.off(torso, 0.12)), deck), *box)
    knobroom = S.cylm((43, -9.5, D), (0, 0, 1), 14.1, KH - D + 1.2)
    lm, rm = lm - knobroom, rm - knobroom

    # ---- head, sculpted upright and then tilted
    hf = S.U(S.ell((0, 0, 2.0), (30.0, 24.0, 22.5)), S.ell((0, -3.0, -6.5), (28.0, 20.5, 14.5)), k=9)
    seamz = lambda P: P[:, 2] + 8.6 - 0.0058 * P[:, 0] ** 2 - 0.10 * (P[:, 1] + 20)
    def goggles(g):
        def f(P):
            x, z = np.abs(P[:, 0]), P[:, 2]
            e = (np.sqrt(((x - 10.8) / (12.6 + g)) ** 2 + ((z - 1.6) / (9.4 + g)) ** 2) - 1) * 9.4
            m = (np.sqrt((x / (13 + g)) ** 2 + ((z + 3.4) / (6.2 + g)) ** 2) - 1) * 6.2
            return S.smin(e, m, 5.0)
        return f
    front = S.plane((0, -4, 0), (0, 1, 0))
    vz = lambda g: S.I(goggles(g), front, lambda P: -(seamz(P)) - g)
    hb = ((-36, -30, -26), (36, 28, 46))
    rib = lambda P: np.where(P[:, 2] > 2, np.abs(P[:, 0]) - 0.0, 9.0)                       # centre line over the crown
    crown = lambda P: np.sqrt((P[:, 0] / 15.0) ** 2 + ((P[:, 1] - 2) / 13.0) ** 2) * 13.0 - 13.0
    hexa = lambda P: np.where(P[:, 2] > 8, crown(P), 9.0)
    brow = lambda P: np.where((P[:, 2] > 7) & (crown(P) > 0) & (P[:, 1] < 2), np.abs(P[:, 0]) - (4.0 + 0.42 * (P[:, 2] - 6)), 9.0)
    side = lambda P: np.where((np.abs(P[:, 0]) > 14) & (P[:, 2] > -8), P[:, 1] - 6.0 + 0.25 * np.abs(P[:, 0]) - 4, 9.0)
    skin = S.groove(S.groove(S.groove(hf, hexa, 0.42, 0.85), side, 0.42, 0.85), brow, 0.42, 0.85)
    earp = lambda s, a, b, y0, y1, rr: S.poly([(s * x, y, z) for x, z in ((3.6 + a, 14 + b), (30.5 - a, 5 + b)) for y in (y0, y1)] + [(s * x, y, z) for x, z in ((29.6 - a * .55, 41 - a * 1.5), (23.6 + a * .2, 42.4 - a * 1.5)) for y in (y0 + 1.5 if y0 > -5 else y0, min(y1, y0 + 5.5) if y0 > -5 else y1)], rr)
    ear = lambda s: S.at(S.frame((0, 0, 0), rx=-6), S.D(S.off(earp(s, 1.0, 0.8, -1.0, 9.0, 3.0), 2.0), S.off(earp(s, 3.4, 4.5, -12, 2.2, 1.5), 0.6), k=0.8))
    inner = lambda s, g=0.0: S.at(S.frame((0, 0, 0), rx=-6), S.off(earp(s, 3.4, 4.5, -0.6, 4.2, 1.5), 0.45 + g))
    cav = S.carve(S.off(hf, -2.6), *hb)
    full = S.carve(skin, *hb)
    top = S.carve(S.I(skin, lambda P: -seamz(P) + 0.0), *hb)
    lowm = S.carve(S.I(skin, lambda P: seamz(P) + 0.1), *hb)
    shell_v = lambda a, b, g: S.carve(S.I(S.off(hf, a), S.neg_(S.off(hf, b)), vz(g)), *hb)
    visor = shell_v(-0.35, -2.0, 0)
    vcut = shell_v(4, -2.05, FIT)
    seat = S.carve(S.I(S.off(hf, -1.0), goggles(3.0), S.plane((0, -9.5, 0), (0, 1, 0))), *hb)        # closes the shell behind the face
    leds_l = [((s * 9.6, -14.6, 1.0), (0, 1, 0)) for s in (-1, 1)]
    def arc(s, w):
        def f(P):
            q = np.stack([P[:, 0] - s * 11.0, P[:, 2] + 0.6], 1)
            ang = np.clip(np.arctan2(q[:, 1], q[:, 0]), 0.22, math.pi - 0.22)
            ang = np.where((q[:, 1] < 0), np.where(q[:, 0] > 0, 0.22, math.pi - 0.22), ang)
            return np.sqrt((q[:, 0] - 6.0 * np.cos(ang)) ** 2 + (q[:, 1] - 6.0 * np.sin(ang)) ** 2) - w
        return f
    def smile(w):
        def f(P):
            x, z = np.abs(P[:, 0]) - 2.0, P[:, 2] + 4.0
            ang = np.where(z < 0, np.arctan2(z, x), np.where(x > 0, 0.0, -math.pi))
            return np.sqrt((x - 2.0 * np.cos(ang)) ** 2 + (z - 2.0 * np.sin(ang)) ** 2) - w
        return f
    shapes = lambda w: S.U(arc(-1, w), arc(1, w), smile(w * 0.55))
    fine = min(0.32, S.QUALITY["h"])
    fb = ((-20, -30, -9), (20, -8, 9))
    marks = S.carve(S.I(shapes(1.45), S.off(hf, -0.25), S.neg_(S.off(hf, -2.6)), front), *fb, h=fine, n_bodies=3)
    marks_c = S.carve(S.I(shapes(1.55), S.off(hf, 3), S.neg_(S.off(hf, -2.6)), front), *fb, h=fine, n_bodies=3)
    plate = S.carve(S.I(S.off(hf, -2.1), S.neg_(S.off(hf, -3.4)), lambda P: goggles(-1.6)(P), lambda P: -seamz(P) + 1.6, front), *hb)
    plate_c = S.carve(S.I(S.off(hf, -2.0), S.neg_(S.off(hf, -3.5)), lambda P: goggles(-1.4)(P), lambda P: -seamz(P) + 1.4, front), *hb)
    light = S.keep(plate + marks)
    pock = [S.cylm((p[0], -24, p[2]), (0, 1, 0), C.LED_POCKET / 2, 24 + p[1] + C.LED_T + 0.3) for p, d in leds_l] + [S.cylm((p[0], p[1], p[2]), (0, 1, 0), 4.0, 12) for p, d in leds_l]
    ears = [S.carve(ear(s), (min(0, s * 34), -8, 5), (max(0, s * 34), 14, 48)) for s in (-1, 1)]
    inn = [S.carve(inner(s), (min(0, s * 34), -8, 5), (max(0, s * 34), 14, 48)) - S.carve(S.off(hf, 0.1), *hb, h=0.8) for s in (-1, 1)]
    inn_c = [S.carve(inner(s, 0.12), (min(0, s * 34), -8, 5), (max(0, s * 34), 14, 48)) for s in (-1, 1)]
    ears = [S.sub(e, i, full) for e, i in zip(ears, inn_c)]
    pegs = [S.cylm((s * 17.5, 6.2, 14.0), (s * 0.12, 0, 1), 2.2, 8.0) for s in (-1, 1)]
    inn = [i - S.cylm((s * 17.5, 6.2, 13.0), (s * 0.12, 0, 1), 2.4, 10.0) for s, i in zip((-1, 1), inn)]
    topm = S.sub(S.add(top - cav, seat ^ top), vcut, plate_c, marks_c, *pock, *[S.cylm((s * 17.5, 6.2, 13.0), (s * 0.12, 0, 1), 2.35, 10.0) for s in (-1, 1)], S.cylm((0, 6, -30), (0, 0, 1), 9.5, 36))
    ears = [S.keep(S.add(e, p)) for e, p in zip(ears, pegs)]
    whisk = []
    for s in (-1, 1):
        for k, (z, a) in enumerate(((-9.6, -4), (-13.4, 10))):
            w = S.U(S.cap((s * 15.0, -34, z), (s * 15.0, 0, z), 0.01), k=0)
            c = lambda P, s=s, z=z, a=a: np.maximum(np.abs((P[:, 2] - z) - math.tan(math.radians(a)) * (np.abs(P[:, 0]) - 18)) - 0.62, np.abs(np.abs(P[:, 0]) - 18.0 - k * 0.0) - 3.8)
            sd = lambda P, s=s: -s * P[:, 0]
            whisk.append((s, k, S.keep(S.carve(S.I(c, S.off(hf, -0.25), S.neg_(S.off(hf, -1.3)), sd, front, k=0.4), *hb, h=fine)), S.carve(S.I(S.off(c, 0.1), S.off(hf, 2), S.neg_(S.off(hf, -1.4)), sd, front), *hb, h=fine)))
    lowm = S.sub(S.add(lowm - cav, seat ^ lowm), vcut, plate_c, *pock, S.cylm((0, 6, -30), (0, 0, 1), 9.5, 36), *[w[3] for w in whisk])
    H = lambda m: S.place(head_fr, m)
    hf_w = S.at(head_fr, S.off(hf, 0.15))
    bodycut = S.carve(hf_w, (-30, -30, D + 8), (55, 45, D + 75))
    neck = H(S.cylm((0, 6, -30), (0, 0, 1), 9.0, 40))
    bm = S.sub(bm, hollow, neck)
    solid_posts = [S.cylm((x, y, D), (0, 0, 1), 4.4, 12) for x, y in screws]
    bm = S.add(bm, *[p ^ S.carve(S.I(S.off(torso, -0.5), deck), *box, h=0.8) for p in solid_posts])
    bm = S.sub(bm, *[S.cylm((x, y, D - 1), (0, 0, 1), M3_TAP / 2, 11) for x, y in screws], bodycut)
    seat_head = lambda m: m - bodycut
    lm, rm, hm = seat_head(lm), seat_head(rm), seat_head(hm)

    tm = S.carve(S.I(S.D(tail, S.off(torso, 0.3), S.off(haunch, 0.3)), deck), (-64, -30, D), (0, 45, D + 30))
    r.add("cat_body", S.keep(bm), MINT, explode=(0, 30, 40), support="tree", note="Print standing, open side down.")
    r.add("cat_haunch", S.keep(hm), CREAM, explode=(-20, -30, 44), support="tree", note="Glue to the body.")
    r.add("cat_haunch_patch", S.keep(pm), MINT, down=(0, 1, 0), explode=(-26, -56, 50), support="tree", note="Accent panel.")
    r.add("cat_head_top", H(S.keep(topm)), MINT, explode=(0, 10, 104), support="tree", note="Print standing on the seam.")
    r.add("cat_head_bottom", H(S.keep(lowm)), CREAM, down=(0, 0, 1), explode=(0, -4, 72), support="tree", note="Print upside down on the seam.")
    r.add("cat_visor", H(S.keep(visor - marks_c)), INK, "PLA, gloss", down=(0, 1, 0), explode=(0, -56, 104), support="tree", note="Print lying down.")
    r.add("cat_face_light", H(light), "#7dffb0", "translucent PETG or PLA", down=(0, 1, 0), explode=(0, -36, 104), support="tree", note="Eyes and mouth in one piece, sits behind the visor.")
    for s, nm, e, i in ((-1, "left", ears[0], inn[0]), (1, "right", ears[1], inn[1])):
        r.add(f"cat_ear_{nm}", H(e), CREAM, down=(0, 1, 0), explode=(s * 6, 10, 128), support="tree", note="Peg and glue.")
        r.add(f"cat_inner_ear_{nm}", H(S.keep(i)), PINK, down=(0, 1, 0), explode=(s * 8, -26, 128), note="Print flat, glue in.")
    for s, k, w, _ in whisk:
        r.add(f"cat_whisker_{'left' if s < 0 else 'right'}_{k + 1}", H(w), WHISK, down=(-s * .5, .8, 0), explode=(s * 6, -30, 72), support="flat", note="Or draw it with a brown marker.")
    r.add("cat_leg_left", S.keep(lm), CREAM, explode=(0, -34, 46), support="tree", note="Print flat side down.")
    r.add("cat_leg_right", S.keep(rm), CREAM, explode=(30, -4, 46), support="tree", note="The paw hovers 1.2 mm over the dial and never touches it.")
    r.add("cat_tail", S.keep(tm), LILAC, "translucent PETG or PLA, 100 % infill", explode=(-34, -10, 30), note="Print flat side down. Light pipe for the two status LEDs.")
    leds = [(tuple(S.pts_at(head_fr, [p])[0]), tuple(head_fr[:3, :3] @ np.array(d, float))) for p, d in leds_l] + [tl[0][2], tl[1][2]]
    C.fit_core(r, con.lcd, con.dial, con.pause, con.tray, leds, cap_dial(), LAV, CREAM,
               ex=dict(lcd=(0, -34, 0), clamp=(0, -14, -24), dial=(0, 0, -14), pause=(0, -30, 0), cap=(0, -46, 0), knob=(24, 0, 34), tray=(0, 0, -40),
                       led0=(0, -28, 104), led1=(0, -28, 104), led2=(0, 0, -12), led3=(0, 0, -12)))
    r.info.update(leds=leds, face=46, usb=con.tray, feet=[(-52, -38), (52, -38), (-52, 36), (52, 36)])
    return r


def cap_dial():
    """Large ridged keycap that turns."""
    b = S.md.Manifold.batch_hull([S.cylm((0, 0, 1.4), (0, 0, 1), 12.8, 11.6), S.cylm((0, 0, 1.4), (0, 0, 1), 12.2, 13.2), S.cylm((0, 0, 1.4), (0, 0, 1), 11.0, 14.2)])
    ribs = []
    for a in np.radians(np.arange(0, 360, 12)):
        ribs.append(S.md.Manifold.batch_hull([S.sm((12.9 * math.cos(a), 12.9 * math.sin(a), z), 0.62, 12) for z in (2.2, 11.8)]))
    b = S.sub(S.add(b, *ribs), S.sm((0, 0, 14.9 + 60), 60.0, 200), exact(C.shaft_bore()))
    return b
