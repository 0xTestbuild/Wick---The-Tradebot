"""Nightveil: a cyber ninja on one knee, the order slate propped on the other."""
from .. import common as C
from .. import sculpt as S
from ..common import FLOOR, FIT, M3_CLR, M3_TAP, PANEL, Robot, knob, neg, nrm
from ..geo import V, cq, inset_poly, math, np, ring, tilt_loc, wpt
from ..sculpt import exact

INDIGO, SLATE, PLUM, VIOLET, MASK, DARK, RING = "#554f5a", "#504e56", "#814a5a", "#c69bff", "#3e3a44", "#26242a", "#8a4fd0"


def hexlimb(p1, r1, p2, r2, n=6, sq=1.0, turn=0.0, r=1.0):
    """Facetted limb with soft edges."""
    d = np.asarray(p2, float) - np.asarray(p1, float)
    return S.poly(ring(p1, d, r1, n, turn, sq) + ring(p2, d, r2, n, turn, sq), r)


def creased(f, lines):
    """Folds in cloth: grooves along line segments (a, b, width, depth)."""
    segs = [(S.A(*a), S.A(*b), w, h) for a, b, w, h in lines]

    def g(P):
        d = f(P)
        m = np.abs(d) < 6
        Q = P[m]
        add = np.zeros(len(Q), np.float32)
        for a, b, w, h in segs:
            ab = b - a
            t = np.clip((Q - a) @ ab / (ab @ ab), 0, 1)
            q = np.sqrt(((Q - a - t[:, None] * ab) ** 2).sum(1))
            taper = np.sqrt(np.maximum(4 * t * (1 - t), 0.02))
            add += h * taper * np.exp(-(q / w) ** 2)
        d = d.copy()
        d[m] += add
        return d
    return g


def p(px, py, y):
    """A point read off the reference picture (1220 x 1400 pixels) plus its depth."""
    return (round((px - 620) * 0.12, 2), y, round((1345 - py) * 0.12, 2))


def pp(*q):
    return [p(*t) for t in q]


def emblem():
    """The figure's own sign, a hooded face with two slanted eyes, as flat outlines in mm: hood, face, eyes."""
    hood = [(-7.6, 9.5), (-13.6, -3.0), (-10.8, -11.5), (-4.6, -16.0), (4.6, -16.0), (10.8, -11.5), (13.6, -3.0), (7.6, 9.5), (0, 18.5)]
    face = [(-9.2, -2.6), (-7.2, -9.4), (-2.8, -12.4), (2.8, -12.4), (7.2, -9.4), (9.2, -2.6), (0, 7.4)]
    eyes = [[(s * 1.5, -4.0), (s * 6.9, -.9), (s * 6.0, -4.9), (s * 3.0, -6.2)] for s in (-1, 1)]
    return hood, face, eyes


def build(figure=False):
    """figure: the desk figure without electronics. Closed slate with an emblem, closed back, dial on a printed peg."""
    r = Robot("nightveil_figure", "Nightveil desk figure") if figure else Robot("nightveil", "Nightveil")
    B = S.block
    lcd = tilt_loc((-41.0, -44.0, 68.5), 16, -4)
    at = lambda x, y, z=0: lcd * cq.Location(V(x, y, z))
    pause = at(-3.0, -25.6)
    dial = tilt_loc((32, -26.0, 55), 8, 8)
    n, nd = nrm(lcd), nrm(dial)
    L, LD = S.loc4(lcd), S.loc4(dial)
    tray = cq.Location(V(6, 43.0, FLOOR))
    big = lambda z0, z1: S.boxm(-150, 150, -150, 150, z0, z1)

    # ---- slate
    out = [(-31.6, 12.0), (-27.0, 16.6), (26.6, 16.6), (31.6, 12.0), (31.6, -17), (10.5, -38.4), (-17.5, -38.4), (-31.6, -20)]
    SB = -20.0
    sl = lambda g=0.0, z1=0.0: B(S.pts_at(L, [(x, y, z) for x, y in out for z in (SB, z1)]), 0, g)
    slate = B(S.pts_at(L, [(x, y, z) for x, y in out for z in (SB, 1.6)]), 3.2)
    recess = S.place(L, S.hullm([(sx * a, sy * b, z) for sx in (-1, 1) for sy in (-1, 1) for a, b, z in ((22.8, 12.6, 0), (24.0, 13.8, 1.7))]))
    hol = S.place(L, S.hullm([(x, y, z) for x, y in inset_poly(out, 2.4) for z in (-PANEL, SB - 1)]))
    sp = [(-25.8, -18.0), (19.5, -20.6)]
    ins = sl(-0.4)
    slate = S.add(S.sub(slate, hol, recess), exact(C.lcd_ribs(lcd)) ^ ins, exact(C.pause_add(pause)) ^ ins,
                  *[S.place(L, S.md.Manifold.batch_hull([S.cylm((x, y, SB), (0, 0, 1), 3.5, 14), S.cylm((x * 1.12, y * 1.05, SB), (0, 0, 1), 3, 16)])) ^ ins for x, y in sp])
    slate = S.sub(slate, C.clamp_room(lcd), exact(C.lcd_cuts(lcd)), exact(C.pause_cuts(pause)), *[S.place(L, S.cylm((x, y, SB - 1), (0, 0, 1), M3_TAP / 2, 13)) for x, y in sp])
    if figure:
        ccw = lambda q: q if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(q, q[1:] + q[:1])) > 0 else q[::-1]
        flat = lambda q, z0, z1, g=0.0: S.place(L, S.extrude([(x - 3.0, y - 10.5) for x, y in inset_poly(ccw(list(q)), g)], z0, z1))
        hood_e, face_e, eyes_e = emblem()
        slate = B(S.pts_at(L, [(x, y, z) for x, y in out for z in (SB, 1.6)]), 3.2)
        slate = S.sub(slate, hol, S.place(L, S.extrude(inset_poly(out, 4.6), .8, 5)), flat(hood_e, -.6, 5, -FIT))
        slate = S.add(slate, *[S.place(L, S.md.Manifold.batch_hull([S.cylm((x, y, SB), (0, 0, 1), 3.5, 19), S.cylm((x * 1.12, y * 1.05, SB), (0, 0, 1), 3, 19)])) ^ ins for x, y in sp])
        slate = S.sub(slate, *[S.place(L, S.cylm((x, y, SB - 1), (0, 0, 1), M3_TAP / 2, 13)) for x, y in sp])
        r.add("nightveil_emblem", S.sub(flat(hood_e, -.55, 1.7), flat(face_e, .6, 5, -.15)), RING, down=neg(n), explode=(-20, -66, 18), note="Print flat. Glue into the slate.")
        r.add("nightveil_emblem_face", S.sub(flat(face_e, .65, 1.7), *[flat(q, -2, 5) for q in eyes_e]), DARK, down=neg(n), explode=(-24, -86, 22), note="Print flat. The violet eyes show through.")
    r.add("nightveil_slate", S.keep(slate), SLATE, down=n, explode=(-14, -44, 12), support="tree", note="Print face down.")

    # ---- lower body, block by block along the picture
    P_ = S.poly
    base = P_([(-20, -8, 0), (-14, -20, 0), (30, -22, 0), (42, -8, 0), (46, 30, 0), (36, 48, 0), (-18, 48, 0), (-26, 36, 0),
               (-20, -8, 24), (-12, -18, 26), (30, -20, 26), (42, 0, 26), (42, 32, 26), (32, 46, 22), (-16, 46, 22), (-24, 36, 24), (-12, 2, 58), (30, 0, 58), (26, 32, 56), (-10, 32, 56)], 1.5)
    waist = P_([(x, y, z) for z, x0, x1, y0, y1 in ((46, -12, 34, -9, 34), (66, -8, 32, -8, 30)) for x, y in ((x0, y0 + 6), (x0 + 7, y0), (x1 - 7, y0), (x1, y0 + 6), (x1, y1 - 7), (x1 - 8, y1), (x0 + 8, y1), (x0, y1 - 7))], 1.2)
    knee_c = [B(S.pts_at(L, [(x * .97 - 1, y * .97, SB - .2) for x, y in out]).tolist() + pp((75, 640, 8), (330, 640, 8), (120, 625, -10), (45, 900, -2), (50, 985, -10), (120, 1060, -8), (230, 1100, -8), (330, 1060, 2), (420, 700, 10), (420, 900, 12)), 2.0),
              B(pp((60, 830, -40), (105, 700, -34), (42, 960, -36), (95, 1045, -34), (185, 930, -49), (150, 860, -49), (110, 690, -18), (50, 960, -10), (190, 1080, -30), (200, 1000, -46), (60, 1000, -10)), 1.4)]
    pleat = lambda q, t=7: B([a for x, y, d in q for a in (p(x, y, d), p(x, y, d + t))], 1.3)
    pleats = [pleat([(395, 800, -14), (450, 800, -18), (440, 1165, -24), (330, 1130, -20), (350, 1000, -22)], 14),
              pleat([(440, 790, -17), (500, 800, -19), (505, 1190, -27), (425, 1165, -23)], 14),
              pleat([(480, 800, -17), (560, 860, -19), (600, 1150, -27), (495, 1188, -27)], 14),
              pleat([(520, 800, -13), (640, 930, -16), (690, 1090, -24), (590, 1150, -26)], 12),
              pleat([(560, 800, -8), (720, 900, -14), (760, 1160, -22), (660, 1180, -23)], 14)]
    # boot, shin and strap; the foot points at the owner's left
    fm = S.frame((-46.5, -45, 0), rz=-24)
    G = lambda pts, c=1.0: B(S.pts_at(fm, pts), c)
    mirx = lambda pts: [(s * x, y, z) for s in (-1, 1) for x, y, z in pts]
    boot = [G(mirx([(8.0, -24, 0), (10.0, -18, 0), (9.4, 14, 0), (7.4, 17, 0), (8.0, -24, 5), (10.0, -18, 5), (9.4, 14, 5), (7.4, 17, 5)]), 0.8),
            G(mirx([(7.2, -23, 4.6), (9.2, -17, 4.6), (9.0, -6, 4.6), (6.6, -21, 9.6), (7.6, -7, 13.0), (8.6, -15, 8.5)]), 1.2),
            G(mirx([(9.2, -8, 4.6), (8.6, 15, 4.6), (7.4, -7.4, 13.4), (6.8, 1, 21), (6.8, 14, 21), (8.4, 15.5, 14)]), 1.2)]
    ank = np.array((-46.0, -40.5, 21.0))
    strap = [B(ring(ank + (0, -1, -3.6), (0.05, 0.22, 1), 11.8, 8, 22) + ring(ank + (0.6, 0, 4.2), (0.05, 0.22, 1), 12.4, 8, 22), 1.2)]
    knee_pt = np.array((-41, -27, 56.0))
    shin = [B(ring(ank, knee_pt - ank, 9.0, 6, 0) + ring(ank + (knee_pt - ank) * .75, knee_pt - ank, 14.0, 6, 0), 1.4),
            B(pp((205, 1130, -53), (262, 1095, -56.5), (330, 1130, -48), (180, 930, -46), (290, 930, -52), (375, 920, -40), (325, 1000, -50), (190, 1100, -40), (330, 1110, -36), (370, 960, -30)), 1.2)]
    # kneeling leg
    kn = [B(pp((800, 1080, -30), (905, 1003, -24), (1000, 1010, -18), (1110, 1075, -20), (1172, 1200, -26), (1050, 1120, -42), (1042, 1225, -46), (760, 1140, -36), (880, 1000, 6), (1040, 1010, 10), (1160, 1180, 8), (1170, 1230, 0), (1040, 1290, -30), (780, 1200, -20)), 1.8),
          B(pp((755, 1150, -33), (1040, 1215, -45), (1100, 1200, -40), (1172, 1215, -26), (1160, 1260, -28), (1100, 1330, -30), (1090, 1345, -26), (960, 1345, -40), (880, 1310, -42), (745, 1270, -30), (730, 1200, -26), (800, 1345, -20), (1110, 1345, 0), (1165, 1240, 6), (760, 1345, 4)), 2.2),
          B(pp((1100, 1100, -5), (1165, 1210, -5), (1100, 1340, -5), (960, 1345, -5), (980, 1100, -5), (1040, 1140, 44), (1060, 1240, 46), (1000, 1345, 46), (860, 1345, 46), (880, 1150, 44)), 2.2)]
    solid_m = [base, waist]
    fl = [(p(905, 1003, -26), p(1052, 1125, -44), .9, 1.1), (p(1052, 1125, -44), p(1042, 1225, -46), .9, 1.1), (p(800, 1235, -40), p(1000, 1330, -42), 1.8, 1.8), (p(840, 1190, -39), p(1050, 1240, -46), 1.8, 1.6),
          (p(1110, 1210, -40), p(1090, 1335, -32), 1.6, 1.4), (p(40, 1000, -30), p(110, 700, -30), 1.0, .8)]
    ground = S.plane((0, 0, 0), (0, 0, -1))
    ZW = 60.0
    lowb = S.carve(S.I(S.U(*solid_m, k=2), ground), (-60, -60, 0), (72, 54, 70))
    solid = S.add(lowb, *knee_c, *pleats, *boot, *strap, *shin, *kn) ^ big(0, 200)
    creases = []
    for a, b, w, d in fl:
        a, b = np.array(a), np.array(b)
        creases.append(S.md.Manifold.batch_hull([S.sm(a, .15, 8), S.sm((a + b) / 2, w * .8, 10), S.sm(b, .15, 8)]))
    solid = S.sub(solid, *creases)
    # hollow for the electronics
    cav = S.hullm([(-17.5, -6, -1), (-12, -16, -1), (28, -18, -1), (39, -6, -1), (43, 29, -1), (34, 45.2, -1), (-16.5, 45.2, -1), (-23, 35, -1), (-17, -5, 24), (-10, -14, 24), (28, -16, 24), (39, 1, 24), (39, 31, 24), (31, 43, 21), (-15, 43, 21), (-21, 34, 23), (-9, 5, 57), (27, 3, 57), (23, 29, 57), (-8, 29, 57)])
    knee_cav = S.hullm(S.pts_at(L, [(x, y, z) for x, y in ((-24, 10), (24, 10), (24, -12), (8, -30), (-14, -30), (-24, -16)) for z in (SB + 1, SB - 9)]).tolist() + [(-34, -8, 62), (-34, -8, 48), (-12, -2, 60), (-12, -2, 46)])
    duct = S.md.Manifold.batch_hull([S.sm((-20, -8, 52), 7, 24), S.sm((4, 8, 40), 8, 24)])
    hs = [(-15.4, 9), (-9, 15.4), (9, 15.4), (15.4, 9), (15.4, -9), (9, -15.4), (-9, -15.4), (-15.4, -9)]
    hip = B(S.pts_at(LD, [(x, y, z) for x, y in hs for z in (-26, 0)]), 1.2)
    hip_in = S.place(LD, S.hullm([(x * .86, y * .86, z) for x, y in hs for z in (-34, -PANEL)]))
    body = S.sub(S.add(solid, hip), cav, knee_cav, duct, hip_in ^ big(0, 90))
    rim = [(-23, -8), (-17, -17.0), (30, -19.4), (39.5, -8), (43.5, 29), (34.5, 45.6), (-17, 45.6), (-23.6, 35)]
    ls = [(-14.0, -11.0), (33.5, -12), (36, 34.5), (-17.5, 36.0)]
    door = S.extrude(rim, -1, FLOOR + 0.01)
    body = S.sub(body, door)
    body = S.add(body, *[S.md.Manifold.batch_hull([S.cylm((x, y, FLOOR), (0, 0, 1), 4.0, 9), S.cylm((x + (4 if x > 0 else -4), y + (3 if y > 0 else -3), FLOOR), (0, 0, 1), 3.5, 13)]) ^ solid for x, y in ls], exact(C.dial_ribs(dial)))
    ts = [(-3, 21), (21, 21)]
    shelf = S.boxm(-18, 38, 13, 29, ZW - 3.0, ZW) ^ solid
    body = S.add(body, shelf, *[S.place(L, S.cylm((x, y, SB - 4), (0, 0, 1), 5.0, 3.9)) ^ solid for x, y in sp])
    body = S.sub(body, sl(0.2, 1.8), S.place(L, S.boxm(-13, 7, -36, -15, -5, 9)), exact(C.dial_cuts(dial)), *([] if figure else [exact(C.usb_cut(tray, 16))]), S.boxm(28, 31.7, -12.2, -8.2, 2, 5.4), *([] if figure else [exact(C.dial_room(dial, (-1, 0))) ^ (S.place(LD, S.boxm(-13.2, 13.2, -13.2, 13.2, -30, 0)) + cav)]),
                 *[S.cylm((x, y, FLOOR - 1), (0, 0, 1), M3_TAP / 2, 9.5) for x, y in ls], *[S.place(L, S.cylm((x, y, SB - 40), (0, 0, 1), M3_CLR / 2, 42)) for x, y in sp],
                 *[S.place(L, S.cylm((x, y, SB - 60), (0, 0, 1), 3.4, 56)) for x, y in sp], *[S.cylm((x, y, ZW - 6), (0, 0, 1), M3_CLR / 2, 8) for x, y in ts], S.cylm((9, 21, ZW - 6), (0, 0, 1), 6.5, 9),
                 S.boxm(-19.0, 70, -60, 60, ZW, 100) - hip - B(S.pts_at(L, [(x * 1.1, y * 1.1, z) for x, y in out for z in (SB - 30, 5)]), 0))
    r.add("nightveil_robe", S.keep(body), INDIGO, support="tree", note="Print standing. The longest print of the set.")
    lidm = S.sub(S.extrude(inset_poly(rim, C.LID), 0, FLOOR), *[S.cylm((x, y, -1), (0, 0, 1), M3_CLR / 2, 6) for x, y in ls], *([] if figure else [exact(C.carrier_floor_holes(tray))]))
    r.add("nightveil_service_cover", lidm, DARK, explode=(0, 0, -60), note="Print flat.")

    # ---- torso and arms
    chest_p = [(x, y, z) for z, x0, x1, y0, y1 in ((58, -8, 31, -8, 29), (72, -8, 32, -10, 30), (98, -21, 41, -15, 32), (108, -16, 36, -6, 30), (114, -4, 24, 2, 24)) for x, y in ((x0, y0 + 7), (x0 + (x1 - x0) * .28, y0), (x1 - (x1 - x0) * .28, y0), (x1, y0 + 7), (x1, y1 - 8), (x1 - 9, y1), (x0 + 9, y1), (x0, y1 - 8))]
    cp = np.array(chest_p).reshape(5, 8, 3)
    lay = lambda g=0.0, c=1.2: S.add(*[B(np.vstack([cp[i], cp[i + 1]]), c if g == 0 else 0, g) for i in range(4)])
    chest = lay()
    lines = [[(620, 650, -15), (760, 745, -12)], [(760, 745, -12), (835, 640, -17)], [(640, 690, -14), (700, 760, -11)], [(560, 590, -16), (640, 690, -14)], [(770, 740, -11), (765, 780, -10)]]
    # viewer's right arm, straight down, armour plates over cloth
    ar = [B(pp((850, 590, -8), (930, 555, -12), (1000, 560, -10), (1050, 640, -8), (1062, 755, -12), (965, 700, -20), (880, 640, -18), (860, 600, 16), (990, 560, 18), (1055, 680, 16), (1050, 740, 12), (900, 660, 14)), 1.4),
          B(pp((880, 650, -12), (960, 700, -16), (1050, 740, -10), (1050, 830, -10), (980, 850, -14), (900, 760, -10), (900, 660, 12), (1040, 700, 12), (1045, 830, 10), (930, 800, 10)), 1.2),
          B(pp((972, 845, -16), (1058, 765, -14), (1082, 850, -12), (1090, 985, -18), (1040, 1010, -22), (1010, 990, -20), (985, 900, -19), (985, 840, 8), (1060, 780, 8), (1092, 960, 0), (1015, 990, -2), (1010, 860, 10)), 1.4),
          B(pp((1040, 1010, -25), (1070, 988, -25), (1112, 990, -22), (1122, 1030, -21), (1055, 1045, -26), (1045, 1000, -4), (1110, 990, -3), (1120, 1035, -4), (1050, 1045, -5)), 1.0),
          B(pp((1055, 1045, -26), (1115, 1035, -24), (1160, 1110, -27), (1150, 1130, -32), (1090, 1110, -33), (1060, 1050, -10), (1120, 1040, -8), (1165, 1115, -12), (1100, 1120, -14)), 1.2)]
    fr = [B(pp((1093 + 24 * i, 1098, -31 + 6 * i), (1118 + 20 * i, 1096, -32 + 6 * i), (1112 + 18 * i, 1130 + 8 * i, -36 + 6 * i), (1134 + 14 * i, 1126 + 10 * i, -35 + 6 * i), (1126 + 13 * i, 1165 + 5 * i, -33 + 6 * i), (1145 + 9 * i, 1160 + 5 * i, -32 + 6 * i), (1097 + 22 * i, 1110, -26 + 6 * i), (1126 + 16 * i, 1160, -28 + 6 * i), (1140 + 12 * i, 1125, -28 + 6 * i)), .8) for i in range(3)]
    # viewer's left arm: elbow out, forearm across the top of the slate
    al = [B(pp((290, 445, -8), (385, 405, -4), (440, 390, 0), (500, 470, -14), (500, 560, -14), (400, 540, -22), (310, 480, -18), (380, 410, 22), (480, 400, 24), (500, 560, 18), (320, 470, 14)), 1.6),
          B(pp((225, 455, -10), (310, 430, -8), (420, 470, -18), (400, 545, -22), (250, 500, -20), (230, 460, 12), (330, 440, 14), (420, 520, 12)), 1.4),
          B(pp((112, 570, -20), (215, 457, -14), (325, 495, -24), (170, 490, -26), (135, 620, -26), (120, 565, 4), (225, 460, 6), (320, 500, 0), (150, 610, -4)), 1.4),
          B(pp((160, 545, -36), (185, 492, -30), (330, 500, -40), (420, 530, -48), (365, 600, -50), (160, 612, -36), (170, 500, -12), (330, 500, -18), (430, 540, -28), (390, 618, -28), (160, 615, -14)), 1.4)]
    sh = lambda q: [(a + 62, b - 6, c) for a, b, c in q]
    al += [B(pp((345, 575, -49), (395, 528, -45), (470, 560, -50), (460, 590, -53), (400, 640, -56), (380, 540, -28), (470, 555, -30), (420, 640, -34)), 1.3),
           B(pp(*sh([(395, 615, -55), (440, 560, -50), (480, 575, -52), (478, 600, -55), (415, 650, -58), (440, 560, -32), (480, 580, -32), (420, 650, -34)])), 1.0),
           B(pp(*sh([(410, 625, -56), (480, 585, -53), (530, 640, -52), (525, 660, -54), (440, 675, -58), (425, 630, -34), (490, 585, -32), (532, 645, -34), (450, 675, -36)])), 1.2),
           B(pp(*sh([(440, 668, -57), (530, 655, -53), (535, 690, -52), (455, 700, -57), (445, 668, -40), (530, 655, -38), (535, 690, -40), (455, 700, -42)])), 1.0)]
    fg = []
    for i, (x0, x1, y1) in enumerate(((440, 478, 765), (478, 512, 785), (510, 540, 780))):
        d = -57 + 2.2 * i
        fg += [B(pp(*sh([(x0, 690, d), (x1, 688, d), (x0 + 6, 735, d - 1), (x1 + 6, 735, d - 1), (x0, 690, d + 7), (x1, 688, d + 7), (x0 + 6, 735, d + 7), (x1 + 6, 735, d + 7)])), .9),
               B(pp(*sh([(x0 + 6, 733, d - 1), (x1 + 6, 733, d - 1), (x0 + 12, y1, d + 1), (x1 + 6, y1 - 3, d + 1), (x0 + 6, 733, d + 7), (x1 + 6, 733, d + 7), (x0 + 12, y1, d + 7), (x1 + 6, y1 - 3, d + 7)])), .9)]
    al = al[:1] + [m.translate((0, 0, -3.0)) for m in al[1:]]
    fg = [m.translate((0, 0, -3.0)) for m in fg]
    core_arm = [B(pp((455, 560, -56), (520, 560, -56), (455, 630, -57), (520, 640, -57), (455, 560, -40), (520, 560, -40), (455, 625, -40), (520, 630, -40)), 0), B(pp((1070, 1030, -28), (1105, 1030, -28), (1075, 1080, -30), (1125, 1075, -30), (1070, 1030, -10), (1105, 1030, -10), (1080, 1075, -12), (1120, 1070, -12)), 0), B(ring((-24, 6, 104), (-1, 0, 0), 9, 8) + ring((-52, -8, 95), (-1, -.6, -.2), 8, 8), 0), B(ring((-52, -10, 95), (1, -.8, 0), 7, 8) + ring((-22, -38, 92), (1, -.8, 0), 7, 8), 0)]
    topm = S.add(chest, *ar, *fr, *al, *fg, *core_arm)
    topm = S.sub(topm, *[S.md.Manifold.batch_hull([S.sm(p(*a), .5, 10), S.sm(p(*b), .5, 10)]) for a, b in lines])
    topm = S.sub(topm, S.boxm(-150, 150, -150, 150, -10, ZW + 0.1) - S.boxm(38.0, 90, -60, 40, 0, 90), solid.translate((0, 0, 0.0)), sl(0.25, 1.6), B(S.pts_at(LD, [(x, y, z) for x, y in hs for z in (-26, 0)]), 0, .2))
    topm = S.sub(topm, lay(-2.8) ^ big(ZW - 1, 112), S.hullm([(x, y, z) for x, y in inset_poly([(-8, -1), (3, -8), (20, -8), (31, -1), (31, 21), (22, 29), (1, 29), (-8, 21)], 2.8) for z in (ZW - 2, ZW + 6)]))
    chest_in = lay(-0.5)
    topm = S.add(topm, *[(S.cylm((x, y, ZW + .1), (0, 0, 1), 4.2, 12) + S.boxm(x - 1.2, x + 1.2, y, 31, ZW + .1, ZW + 12)) ^ (chest_in + S.boxm(-6, 29, 0, 28, ZW, ZW + 5)) for x, y in ts])
    fold_led = [((24.0, -9.4, 90.5), (0.05, 1, 0.0)), ((37.5, -3.0, 99.0), (-0.45, 0.9, 0))]
    topm = S.sub(topm, *[S.cylm((x, y, ZW - 1), (0, 0, 1), M3_TAP / 2, 12) for x, y in ts], S.cylm((9, 13, 96), (0, 0, 1), 7.0, 28), *[S.cylm(np.array(q) - 18 * np.array(d) / np.linalg.norm(d), d, C.LED_POCKET / 2, 18 + C.LED_T + .3) for q, d in fold_led], *[S.cylm(q, d, 4, 16) for q, d in fold_led])
    torso_at = len(r.parts)
    r.add("nightveil_torso", S.keep(topm), INDIGO, explode=(0, 12, 44), support="tree", note="Print standing on the waist.")

    # ---- hood, a shade turned to the owner's left
    hf = S.frame((5.0, 3.0, 122.5), rx=-7, ry=-3, rz=-9)
    hf[:3, :3] *= 1.08
    H = lambda M: S.place(hf, M)
    mir = lambda pts: [(s * x, y, z) for s in (-1, 1) for x, y, z in pts]
    rimp = [(0, -25.5, 18.5), (29.5, -19, 0.5), (18.5, -20.5, -13), (0, -24.5, -27)]
    hood_b = [B(mir([(0, -25.5, 18.5), (29.5, -19, 0.5), (0, -9, 36), (19, 2, 24), (29.5, 6, 0), (25, 20, 0), (0, 20, 33), (0, 30, 10), (22, 18, -12)]), 1.6),
              B(mir([(0, -9, 36), (0, 3, 41), (19, 2, 24), (0, 20, 33), (15, 14, 22), (8, 0, 14)]), 1.4),
              B(mir([(29.5, -19, 0.5), (18.5, -20.5, -13), (0, -24.5, -27), (28, 4, 4), (24, 16, -14), (12, 8, -23), (0, 26, -18), (26, 18, 4), (0, 28, 6)]), 1.3)]
    kx = lambda q, k, y, dz=-4: [(x * k, y, (z - dz) * k + dz) for x, _, z in q]
    hollow_h = [S.hullm(mir([(x * .83, y0, (z + 4) * .83 - 4) for x, y, z in rimp for y0 in (-50, y + 4)])), S.hullm(mir(kx(rimp, .83, -17) + kx(rimp, .80, 4) + kx(rimp, .5, 18))), S.hullm(mir([(15, -14, 11), (15, 9, 12), (17, -14, -14), (16, 9, -14), (0, -13, 17), (0, 9, 18)]))]
    seams = [S.md.Manifold.batch_hull([S.sm(a, .42, 8), S.sm(b, .42, 8)]) for s in (-1, 1) for a, b in (((s * 21.5, -5.5, 19.5), (s * 26.0, -20.5, 4.0)),)]
    hood = S.sub(S.add(*hood_b), *hollow_h, *seams)
    hood_w = H(S.add(*[S.hullm(np.asarray(h.to_mesh().vert_properties)[:, :3]) for h in hood_b]))
    hood = S.sub(H(hood), lay(0.1), S.cylm((9, 13, 92), (0, 0, 1), 9.5, 22))
    r.parts[torso_at].shape = topm = S.keep(S.sub(topm, hood))
    r.add("nightveil_hood", S.keep(hood), INDIGO, explode=(0, 14, 96), support="tree", note="Print standing.")
    # face: wrapped mask, dark eye band, brow cloth
    lowmask = [B(mir([(0, -21.0, -1.6), (0, -21.5, -5.5), (12.4, -12.5, .4), (13.2, -10, -4), (0, -18.0, -8), (13.0, 2, 3), (13, 2, -6)]), .7),
               B(mir([(0, -20.0, -3.6), (0, -14.5, -16.5), (12.4, -10.5, -3.0), (6.5, -11.5, -12.5), (0, 2, -17), (12, 2, -4), (8, 2, -13)]), .7)]
    brow = B(mir([(0, -17.4, 9.0), (0, -16.6, 15), (13.2, -10.8, 11.6), (13.0, -8, 14), (0, 2, 17), (14, 2, 9), (14, 2, 14)]), .7)
    band_f = B(mir([(0, -17.2, -3), (0, -16.8, 8), (13.4, -10.0, -2), (13.4, -10.0, 11), (15.4, 2, -2), (15.4, 2, 12)]), .4)
    leds_l = [((s * 6.9, -7.2, 2.6), (0, 1, 0)) for s in (-1, 1)]
    slit = lambda s, w=0.0: S.hullm([(s * x, y, z) for y in (-32, -8.6) for x, z in ((2.4 - w, .8), (4.2, -1.2 - w), (8.8, -.2 - w), (11.8 + w, 5.6 + w), (7.0, 3.9 + w))])
    bar = S.boxm(-11.7, 11.7, -8.9, -7.4, -2.6, 7.4)
    bar_c = S.boxm(-11.9, 11.9, -9.0, -5, -2.8, 7.6) + S.boxm(-13.6, 13.6, -7.6, 6, -4.2, 9.4)
    allf = S.add(*lowmask, brow, band_f)
    mask = S.sub(allf, slit(1), slit(-1), bar_c)
    r.add("nightveil_mask", S.keep(S.sub(H(mask), lay(.1), hood)), MASK, down=(0, 1, 0), explode=(0, -44, 92), support="tree", note="Print with the back on the plate.")
    eyes = S.add(bar, *[slit(s, -0.12) ^ (allf - S.md.Manifold() if False else allf) for s in (-1, 1)])
    r.add("nightveil_eyes", H(S.keep(eyes)), VIOLET, "translucent PETG or PLA", down=(0, 1, 0), explode=(0, -24, 92), note="Eye diffuser, goes in from behind.")
    leds = [(tuple(S.pts_at(hf, [q])[0]), tuple(hf[:3, :3] @ np.array(d, float))) for q, d in leds_l]

    # ---- scarf: soft swaths laid over each other, one lit hem
    T = lambda q, n=6, **k: S.Tube([p(a, b, c) for a, b, c, _ in q], [t[3] for t in q], n=n, **k)
    sw = [T([(500, 470, 0, 4), (545, 560, -16, 6.5), (640, 618, -23, 7.5), (780, 592, -26, 8.2), (920, 545, -23, 8.8), (1022, 535, -10, 9), (1040, 520, 8, 8), (960, 470, 24, 6)]),
          T([(505, 470, 4, 4), (575, 530, -15, 5.2), (680, 552, -26, 5.8), (800, 512, -26, 6.4), (930, 462, -19, 7), (1010, 452, -4, 7), (1000, 440, 14, 6)]),
          T([(535, 490, -2, 3), (640, 508, -20, 4.4), (760, 470, -25, 5), (880, 420, -17, 6), (965, 392, 0, 7), (930, 380, 18, 6.5), (700, 380, 27, 6), (500, 410, 14, 5), (500, 450, 0, 4)]),
          T([(610, 640, -21, 2), (700, 655, -25, 3.8), (820, 622, -28, 5.4), (930, 585, -26, 6.4), (1020, 580, -15, 7), (1062, 600, 0, 6.6), (1040, 600, 14, 5)])]
    cloth = lambda t: S.bump(t, lambda P: (lambda u, a, q: (.30 * q * (1 - np.abs(np.sin(1.5 * a + .035 * u + .5))) - .10 * q) * S.step(3, 14, u) * S.step(0, 10, t.s[-1] - u))(*t.uv(P)))       # sharp folds along the cloth
    sc = S.U(*[cloth(t) for t in sw], k=0.35)
    lineS = [(a, b, c) for a, b, c in ((590, 600, -28), (740, 590, -34), (880, 545, -33), (1000, 505, -20))]
    sbx = ((-30, -46, 60), (66, 44, 126))
    scarf = S.carve(creased(sc, [(p(*lineS[i]), p(*lineS[i + 1]), .8, .8) for i in range(3)]), *sbx)
    band = S.Tube(pp((690, 666, -28.6), (770, 632, -33.6), (880, 588, -34.4), (980, 556, -28.6), (1045, 552, -17.5), (1075, 575, -7)), [0.5, 0.95, 1.2, 1.3, 1.2, 0.8], n=10)
    hq = min(.33, S.QUALITY["h"])
    band_m = S.carve(S.I(band, S.off(sc, 0.8)), *sbx, h=hq)
    well = [S.md.Manifold.batch_hull([S.cylm(np.array(q) - np.array(d) / np.linalg.norm(d) * .15, -np.array(d), 5.6, .1), S.sm(e, 1.6, 20)]) for (q, d), e in zip(fold_led, (p(800, 620, -31.5), p(985, 556, -24.5)))]
    torso_c = S.add(lay(0.12), *[S.hullm(np.asarray(m.to_mesh().vert_properties)[:, :3]).translate((0, 0, .1)) for m in ar[:2] + al[:3]], *core_arm)
    lit = S.keep(S.sub(S.add(band_m, *[w ^ S.carve(S.off(sc, .3), *sbx, h=.8) for w in well]), torso_c))
    lit_c = S.add(S.carve(S.off(band, 0.12), *sbx, h=hq), *[S.md.Manifold.batch_hull([S.cylm(np.array(q) + np.array(d) * .5, -np.array(d), 5.8, .1), S.sm(e, 1.8, 20)]) for (q, d), e in zip(fold_led, (p(800, 620, -31.5), p(985, 556, -24.5)))])
    face_c = H(S.hullm(mir([(14.5, 3, 16), (14.5, 3, -18), (14, -13, 12), (13.6, -13, -5), (7, -13, -13), (0, -23, 8), (0, -23, -5), (0, -16, -18)])))
    scarf = S.sub(scarf, torso_c, hood_w, lit_c, sl(0.4, 1.6), face_c, S.cylm((9, 13, 90), (0, 0, 1), 9, 40), *[S.cylm(np.array(q) - .2 * np.array(d), d, C.LED_POCKET / 2, 8) for q, d in fold_led], lit)
    collar = H(B(mir([(15.5, -18.5, -9.5), (0, -23.0, -22.5), (0, -19.5, -11.5), (15.5, -6, -9.5), (0, -6, -23), (0, -6, -11.5), (9, -20.0, -12)]), 1.0))
    collar = S.sub(collar, topm, hood, H(allf), scarf, S.cylm((9, 13, 92), (0, 0, 1), 9.5, 22))
    r.add("nightveil_collar", S.keep(collar), PLUM, explode=(0, -40, 66), support="tree", note="Glue inside the lower edge of the hood.")
    r.add("nightveil_scarf", S.keep(scarf), PLUM, explode=(0, -8, 66), support="tree", note="Accent panel. Print standing.")
    r.add("nightveil_scarf_light", lit, VIOLET, "translucent PETG or PLA", down=(0, 1, 0), explode=(0, -44, 66), support="tree", note="Lit fold, press in from the front.")

    # ---- sash with knot, two tails and a flap
    strands = [S.Tube(pp((562, 775 + d, 4), (590, 782 + d, -9), (660, 795 + d * .9, -14.5), (740, 800 + d * .7, -16), (830, 778 + d, -14), (890, 775 + d, -6), (900, 780 + d, 12), (840, 785 + d, 31), (640, 785 + d, 31), (560, 780 + d, 18)), [rr] * 10, n=5) for d, rr in ((0, 3.6), (28, 3.9), (56, 3.7))]
    knot = S.U(S.ell(p(735, 842, -20), (5.4, 6, 8.0), ry=12), S.ell(p(718, 880, -20), (4.0, 5, 6.5), ry=-20), k=1.2)
    pl = lambda q, t, rr=.7: S.poly([a for x, y, d in q for a in (p(x, y, d), p(x, y, d + t))], rr)
    tails = [pl([(700, 890, -23), (722, 900, -25.5), (612, 1128, -35), (575, 1112, -32)], 4), pl([(716, 895, -25), (742, 905, -24), (655, 1142, -33), (608, 1128, -35.5)], 4),
             pl([(712, 900, -26), (735, 905, -27.5), (690, 1245, -39.5), (640, 1260, -37)], 4), pl([(728, 900, -27.5), (757, 905, -25), (746, 1226, -37), (686, 1246, -39.5)], 4)]
    flap = [pl([(752, 950, -27), (880, 930, -32), (880, 1035, -37), (792, 1050, -36), (752, 1000, -30)], 6), pl([(870, 930, -32), (960, 928, -26), (1015, 1015, -25), (1010, 1030, -26), (880, 1037, -37)], 8)]
    sashf = S.U(S.U(*strands, k=.8), knot, S.U(*flap, k=.3), S.U(*tails, k=.2), k=.5)
    sash = S.carve(S.I(sashf, S.plane((0, 0, 5), (0, 0, -1))), (-14, -46, 5), (52, 40, 76))
    hipc = B(S.pts_at(LD, [(x, y, z) for x, y in hs for z in (-26, 0)]), 0, 0.15)
    solid_c = S.add(*[S.hullm(np.asarray(m.to_mesh().vert_properties)[:, :3]) for m in pleats + kn]).translate((0, -.1, .1))
    sash = S.sub(sash, lay(0.12), lowb.translate((0, -.12, 0)), solid, solid_c, hipc, S.place(LD, S.cylm((0, 0, 0), (0, 0, 1), 13.4, 60)), sl(0.35, 1.6), topm)
    r.add("nightveil_sash", S.keep(sash), PLUM, explode=(12, -34, 0), support="tree", note="Swappable accent panel.")
    leds = leds + fold_led
    rg = S.place(LD, S.sub(S.cylm((0, 0, 12.25), (0, 0, 1), 11.0, 1.6), S.cylm((0, 0, 0), (0, 0, 1), 9.65, 30)))
    if figure:
        cy = lambda z0, z1, q: S.cylm((0, 0, z0), (0, 0, 1), q, z1 - z0)
        peg = S.sub(S.add(cy(-PANEL - 3, .2, C.DIAL_HOLE / 2 - .15), cy(.1, 1.3, 9.0), cy(.1, 5.2, 7.0), cy(.1, 12.3, 2.9)), S.boxm(1.45, 9, -9, 9, 5.3, 20))
        r.add("nightveil_dial_peg", S.place(LD, peg), DARK, down=nd, explode=(12, -30, 0), note="Holds the dial. Glue both ends.")
        r.add("nightveil_dial_knob", S.place(LD, sash_dial()), "#66636a", "silk PLA", down=neg(nd), explode=(12, -58, 0), note="Print bore down, face up. Glued, it does not turn.")
        r.add("nightveil_dial_ring", rg, RING, down=neg(nd), explode=(12, -70, 0), note="Press onto the dial.")
        for q in r.parts:
            q.name = q.name.replace("nightveil_", "figure_").replace("_eyes", "_face_inlay").replace("scarf_light", "scarf_inlay").replace("service_cover", "base")
            if q.color == VIOLET:
                q.color, q.material, q.note = RING, "PLA or PETG, matte", "Plain violet inlay, not lit."
        r.info.update(lcd=lcd, dial=dial, pause=pause, tray=tray, leds=[], face=16, usb=None, feet=[(-50, -54), (50, -26), (36, 38), (-16, 40)])
        return r
    C.fit_core(r, lcd, dial, pause, tray, leds, sash_dial(), "#66636a", "#26262c", knob_mat="silk PLA",
               ex=dict(lcd=(-14, -18, 12), clamp=(-14, -4, 12), dial=(12, -14, 0), pause=(-14, -56, 12), cap=(-14, -74, 12), knob=(12, -58, 0), tray=(0, 0, -30), led0=(0, 0, 92), led1=(0, 0, 92), led2=(0, -20, 66), led3=(0, -20, 66)))
    r.add("nightveil_dial_ring", rg, "#8a4fd0", down=neg(nd), explode=(12, -70, 0), note="Press onto the dial.")
    r.info.update(leds=leds, face=16, usb=tray, feet=[(-50, -54), (50, -26), (36, 38), (-16, 40)])
    return r


def sash_dial():
    """Dark dial with a fine grip, a satin face and a groove for the violet ring."""
    k = S.exact(knob(11.5, 13.5, 40, 0.6, 0.0, 0.7))
    return S.sub(k, S.sub(S.cylm((0, 0, 12.2), (0, 0, 1), 20, 9), S.cylm((0, 0, 0), (0, 0, 1), 9.55, 30)))
