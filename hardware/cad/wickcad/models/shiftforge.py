"""Shiftforge: a pit crew mech that looks ready to fold into a race car."""
from .. import common as C
from .. import sculpt as S
from ..common import FLOOR, M3_CLR, M3_HEAD, M3_TAP, PANEL, Robot, knob, neg, nrm
from ..geo import V, cq, inset_poly, math, np, tilt_loc, wpt
from ..sculpt import exact

STEEL, DARK, BLACK, ORANGE, TYRE, CYAN = "#736d6a", "#2f2e31", "#1d1d20", "#c65a1e", "#252527", "#7ff3f5"
B = S.block
LEG = 9.0            # mm added to the shins


GUN = "silk PLA"


def both(pts):
    return [(s * x, y, z) for s in (-1, 1) for x, y, z in pts]


def settle(r):
    """Plates listed later give way to the ones before them."""
    fixed = {}
    order = ["frame", "chest", "nose", "console", "pelvis", "flank", "rib", "belly", "axle", "tyre", "cowl", "hip", "toe", "calf", "fender", "forearm", "hand", "knuckle"]
    rank = lambda n: min([i for i, o in enumerate(order) if n.startswith("shiftforge_" + o)] or [99])
    todo = sorted([x for x in r.parts if isinstance(x.shape, S.md.Manifold) and rank(x.name) < 99], key=lambda x: rank(x.name))
    for x in todo:
        near = []
        for y in fixed.values():
            a, b = x.shape.bounding_box(), y.bounding_box()
            if all(a[i] < b[i + 3] and b[i] < a[i + 3] for i in range(3)) and (x.shape ^ y).volume() > .3:
                near.append(y)
        if near:
            x.shape = S.keep(S.sub(x.shape, *near))
        fixed[x.name] = x.shape


def build():
    r = Robot("shiftforge", "Shiftforge")
    lcd = tilt_loc((0, -26, 115), 5)
    at = lambda x, y, z=0: lcd * cq.Location(V(x, y, z))
    dial, pause = at(12.2, -26.6), at(-14.4, -25.6)
    n = nrm(lcd)
    L = S.loc4(lcd)
    tray = cq.Location(cq.Plane(origin=V(3.5, 23.0, 73.6), xDir=V(-1, 0, 0), normal=V(0, -1, 0)))       # stands upright, USB down
    dup = lambda name, M, col, *a, ex=(0, 0, 0), **k: [r.add(f"shiftforge_{name}_{nm}", S.keep(M if s > 0 else S.flipm(M)), col, *a, explode=(s * ex[0], ex[1], ex[2]), **k) for s, nm in ((-1, "left"), (1, "right"))]

    # ---- torso tub: display, dial and Pause in front, controller on the back cover
    out = [(-30.8, 16.8), (30.8, 16.8), (32.0, 10), (31.6, -12), (28.0, -32), (22, -41.5), (-22, -41.5), (-28.0, -32), (-31.6, -12), (-32.0, 10)]
    yb = 23.0
    side = [(x, yb, z) for x, z in ((30.0, 131.0), (31.0, 124), (30.5, 100), (27.5, 76), (22, 71.2))]
    tub = lambda g=0.0, c=1.2: B(S.pts_at(L, [(x, y, 0) for x, y in out]).tolist() + both(side), c if g == 0 else 0, g)
    torso = S.sub(tub(), tub(-2.5), S.boxm(-26.5, 26.5, 15, 40, 74.2, 128.6))
    skin = tub(-0.6)
    posts = [(-24.5, 126.5), (24.5, 126.5), (-24.0, 88), (24.0, 82)]
    torso = S.add(torso, exact(C.lcd_ribs(lcd)) ^ skin, exact(C.dial_ribs(dial)) ^ skin, exact(C.pause_add(pause)) ^ skin,
                  *[S.md.Manifold.batch_hull([S.cylm((x, 13.5, z), (0, 1, 0), 3.8, 9.4), S.cylm((x * 1.2, 11, z), (0, 1, 0), 3, 12)]) ^ skin for x, z in posts],
                  *[S.cylm((sx * 10, -7, 71.5), (0, 0, 1), 4.2, 9) for sx in (-1, 1)])
    # intake behind the head: closes the chest above the upright controller and its plug
    intake = lambda g=0.0: B([(sx * x, y, z) for sx in (-1, 1) for x, y, z in ((16.5, 6.0, 131), (16.5, 25.4, 131), (15.0, 6.8, 137.6), (15.0, 24.8, 137.6))], .8 if g == 0 else 0, g)
    torso = S.add(torso, S.sub(intake(), tub(-0.1)))
    ax = (-4.0, 119.0)                                  # shoulder axle: y, z
    torso = S.sub(torso, C.clamp_room(lcd), exact(C.dial_room(dial, (-1, 0))) ^ tub(-.15), exact(C.lcd_cuts(lcd)), exact(C.dial_cuts(dial)), exact(C.pause_cuts(pause)), *[S.cylm((x, 15, z), (0, 1, 0), M3_TAP / 2, 9) for x, z in posts],
                  *[S.cylm((sx * 10, -7, 70), (0, 0, 1), M3_TAP / 2, 9.5) for sx in (-1, 1)], exact(C.usb_cut(tray, 8)), exact(C.carrier_room(tray, 14.5)),
                  *[S.cylm((sx * 20, ax[0], ax[1]), (sx, 0, 0), M3_CLR / 2, 20) for sx in (-1, 1)], S.cylm((0, -6, 120), (0, 0, 1), 5.5, 20),
                  *[S.cylm((sx * 24, -11, 127.6), (sx, 0, 0), 2.2, 14) for sx in (-1, 1)])            # wires of the shoulder lamps, hidden above the tyre
    r.add("shiftforge_chest", S.keep(torso), DARK, down=n, support="tree", note="Print face down.")
    cov = [(x, z) for x, z in ((-29.6, 130.4), (29.6, 130.4), (30.2, 124), (29.8, 100), (27, 76.5), (21.6, 71.6), (-21.6, 71.6), (-27, 76.5), (-29.8, 100), (-30.2, 124))]
    cover = B([(x, yb + .1, z) for x, z in cov] + [(x * .9, yb + 5.4, (z - 101) * .92 + 101) for x, z in cov], 1.2)
    cover = S.sub(cover, S.boxm(-60, 60, yb - 1, yb + .05, 0, 200), *[S.cylm((x, 0, z), (0, 1, 0), M3_CLR / 2, 40) for x, z in posts], *[S.cylm((x, yb + 2.6, z), (0, 1, 0), M3_HEAD / 2 + .2, 9) for x, z in posts])
    fins = [S.boxm(-13, 13, yb + 3.6, yb + 9, z, z + 2.2) for z in range(84, 122, 6)]
    tl = S.loc4(tray)
    cover = S.sub(cover, *fins, *[S.place(tl, S.cylm((x, y, 4), (0, 0, -1), M3_CLR / 2, 20)) for x, y in C.CARRIER_SCREWS], *[S.place(tl, S.cylm((x, y, -2.5), (0, 0, -1), M3_HEAD / 2 + .2, 9)) for x, y in C.CARRIER_SCREWS])
    r.add("shiftforge_service_cover", S.keep(cover), STEEL, GUN, down=(0, 1, 0), explode=(0, 60, 0), support="tree", note="Radiator back. Carries the controller, four screws open the robot.")

    # ---- V shaped nose, split around the console
    T = 2.4
    ply = lambda q, z0, z1, c=.9: S.place(L, S.sub(S.extrude(q, z0, z1), S.md.Manifold()))
    left = [(-34.6, 24.5), (-12, 17.0), (0, 16.4), (0, 14.1), (-26.2, 14.1), (-26.2, -14.3), (-3.2, -14.3), (-1.4, -38), (-4.6, -42), (-5.2, -60), (-23.5, -37), (-28.6, -24), (-31.6, -8)]
    right = [(34.6, 24.5), (12, 17.0), (0, 16.4), (0, 14.1), (26.2, 14.1), (26.2, -14.3), (26.2, -22), (28.6, -24), (31.6, -8)]
    tip = [(5.2, -60), (4.6, -42.4), (15.5, -41.2), (24.8, -34.6)]
    def nose(q):
        cs = S.md.CrossSection([np.asarray(q, float) if S.md.CrossSection([np.asarray(q, float)]).area() > 0 else np.asarray(q[::-1], float)])
        lay = [S.md.Manifold.extrude(cs.offset(-d, S.md.JoinType.Miter, 4.0), h).translate((0, 0, z)) for d, z, h in ((0, 0.05, T - 1.0), (0.35, T - .96, .36), (.7, T - .61, .36), (1.05, T - .26, .3))]
        return S.place(L, S.add(*lay))
    kcut = S.place(L, S.cylm((12.2, -26.6, -2), (0, 0, 1), 13.7, 9))
    pcut = S.place(L, exact(C.rbox(-14.4, -25.6, 21.0, 21.0, -2, 9, 3.6)))
    wing = lambda s: B([(s * x, y, z) for x, y, z in S.pts_at(L, [(34.5, 24.4, T), (12, 16.9, T), (26.4, 14.3, T), (31.6, 14.3, T), (33.6, 23.4, -3), (31.0, 14.5, .1), (13, 16.9, .1), (28.0, 24.0, -15), (15.5, 19.6, -10), (31.5, 19.0, -13)])], .9)
    head_room = S.boxm(-13.2, 13.2, -40, 20, 128.8, 170)
    for s, nm, q in ((-1, "left", left), (1, "right", right)):
        m = S.sub(S.add(nose(q), wing(s)), tub(0.02, 0), kcut, pcut, head_room)
        m = S.sub(m, S.boxm(-90, 0.02, -90, 90, 0, 300) if s > 0 else S.boxm(-0.02, 90, -90, 90, S.pts_at(L, [(0, 0, 0)])[0][2], 300))
        r.add(f"shiftforge_nose_{nm}", S.keep(m), ORANGE, down=neg(n), explode=(s * 16, -40, 0), support="tree", note="The swappable accent panel, glue or tape.")
    tp = S.sub(nose(tip), kcut, tub(.02, 0))
    r.add("shiftforge_nose_tip", S.keep(tp), ORANGE, down=neg(n), explode=(14, -40, -8), support="tree", note="Glue or tape under the dial.")
    con_q = [(-2.9, -14.6), (25.9, -14.6), (28.4, -23.6), (24.6, -34.2), (15.2, -40.8), (4.3, -42.2), (4.7, -53), (-4.7, -53), (-4.3, -41.8), (-1.1, -37.8)]
    console = S.sub(S.place(L, S.md.Manifold.extrude(S.md.CrossSection([np.asarray(con_q[::-1], float)]), 1.5).translate((0, 0, .05))), S.place(L, S.cylm((12.2, -26.6, -2), (0, 0, 1), 5.9, 9) + S.cylm((12.2, -26.6, -2), (0, 0, 1), 12.6, 12)), pcut, tub(.02, 0))
    console = S.sub(console, S.place(L, S.md.Manifold.batch_hull([S.boxm(-2.6, 2.6, -50, -44.5, .9, 4)])), tp, nose(right))
    r.add("shiftforge_console", S.keep(console), "#5d5b5c", down=neg(n), explode=(0, -34, 0), note="Print flat. Fills the V under the dial.")
    r.add("shiftforge_display_frame", C.lcd_liner(lcd, 25.9, 14.0, 2.6, 0.0 - .03, 2.0) if False else S.sub(S.place(L, S.extrude([(-26, -14), (26, -14), (26, 12.6), (-26, 12.6)], .05, 2.2)), S.place(L, S.hullm([(sx * (21.7 + e), sy * (11.7 + e), z) for sx in (-1, 1) for sy in (-1, 1) for e, z in ((0, -1), (0, .4), (1.6, 2.4))])), S.place(L, S.hullm([(x, y, z) for x, y in ((-27, 12.7), (27, 12.7)) for z in (1.6, 3)] + [(x, 11.8, 3) for x in (-27, 27)]))),
          BLACK, down=neg(n), explode=(0, -30, 0), note="Print flat.")

    # ---- side armour of the torso
    dup("flank", S.sub(B([(27.5, -23, 113), (35.2, -16, 114), (37.0, -4, 108), (34.5, -9, 94), (29.0, -21, 88), (27, -21, 92), (30, -2, 112), (30, -2, 94)], 1.0), tub(.1, 0), nose(right), nose(left), wing(1)), ORANGE, down=(-1, 0, 0), ex=(20, -10, 0), support="tree", note="Glue to the side of the chest.")
    dup("rib", S.sub(S.add(B([(28, -19, 91), (33.5, -8, 95), (33.8, 5, 92), (29, 5, 78), (24.6, -8, 74), (23, -19, 79), (25, -5, 92)], 1.0), B([(31, 8, 100), (34, 9, 118), (34, 20, 118), (33, 20, 90), (30, 9, 88), (28, 14, 118), (28, 14, 90)], .8), B([(29, 2, 80), (34, 9, 94), (31, 16, 92), (28, 14, 80), (28, 4, 95)], .4), B([(30, 3, 93), (32, 10, 95), (31, 10, 90), (29, 2, 86), (27, 6, 92), (32, 4, 92)], 0)), tub(.1, 0)), STEEL, GUN, down=(-1, 0, 0), ex=(22, 6, -6), support="tree", note="Glue to the side of the chest.")

    for i, q in enumerate(([(-33.5, 6, 100), (-35.5, -8, 97), (-28, -25.5, 86.5), (-21.5, -34, 79.5), (-21, -35, 85), (-27.5, -27, 93), (-33, -12, 103)], [(-31.5, 4, 87), (-31, -10, 86), (-25, -26, 75), (-15.5, -34.5, 65.5), (-14.5, -36, 70.5), (-22.5, -31, 80), (-30.5, -12, 91)])):
        up = B(q + [(x * .8, y * .6, z) for x, y, z in q], .9)
        dup(f"belly_{i + 1}", S.sub(S.flipm(up), tub(.1, 0), nose(right), nose(tip), nose(left), S.place(L, S.md.Manifold.extrude(S.md.CrossSection([np.asarray([(0, 24), (0, -60), (5.2, -60), (24.8, -34.6), (28.6, -24), (31.6, -8), (34, 24)], float)]), 9).translate((0, 0, -.2)))), STEEL, GUN, down=(-1, 0, 0), ex=(26, -18, -4), support="tree", note="Glue to the side of the chest.")

    # ---- dark frame: pelvis, legs and soles in one print
    q = 0.86
    def W(p):
        """Wide stance: longer shins, feet further out."""
        x, y, z = p
        return x + 8 * min(1, max(0, (62 - z) / 34)), y, z - LEG * min(1, max(0, (52 - z) / 24))
    LB = lambda pts, c=1.0, g=0.0: B([W(p) for p in pts], c, g)
    LX = lambda x0, x1, y0, y1, z0, z1: S.hullm([W((x, y, z)) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)])
    LC = lambda c, *a: S.cylm(W(c), *a)
    G = lambda pts, c=1.0, g=0.0: LB([(x, y, z * q) for x, y, z in pts], c if g == 0 else 0, g)
    pelvis = B(both([(15, -19, 70.8), (15, 2, 70.8), (12, -20, 52), (12, 1, 48), (17, -12, 60)]), 1.0)
    hipj = LB([(8, -15, 48), (8, 0, 48), (8, -15, 65), (8, 0, 65), (30, -18, 40), (30, -2, 38), (31, -17, 58), (30, 0, 60)], 1.0)
    thighj = LB([(24, -20, 40), (36, -22, 38), (24, -4, 40), (36, -4, 38), (22, -17, 58), (33, -18, 60), (22, -2, 58), (33, -2, 60), (30, -20, 30), (42, -20, 30), (30, -4, 30), (42, -4, 30)], 1.0)
    calfj = LB([(25, -17, 45), (47, -17, 45), (25, 9, 44), (47, 9, 44), (27, -15, 8), (50, -15, 8), (27, 14, 8), (50, 14, 8)], 1.2)
    sole = S.add(LB([(22, -34, 0), (54, -34, 0), (20, -14, 0), (57, -14, 0), (22, 22, 0), (55, 22, 0), (22, -34, 5), (54, -34, 5), (20, -14, 7), (57, -14, 7), (23, 22, 7), (54, 22, 7)], .8),
                 LB([(17, -13, 0), (27, -15, 0), (17, 24, 0), (28, 27, 0), (20, -9, 17), (28, -11, 18), (21, 16, 14), (28, 18, 15)], 1.2), LB([(50, -15, 0), (61, -13, 0), (50, 27, 0), (61, 24, 0), (50, -11, 18), (57, -9, 17), (50, 18, 15), (57, 16, 14)], 1.2),
                 LB([(30, 8, 0), (47, 8, 0), (32, 30, 0), (45, 30, 0), (31, 6, 22), (46, 6, 22), (33, 22, 13), (44, 22, 13)], 1.2))
    disc = lambda c, d, ro, h: S.sub(S.cylm(c, d, ro, h) , S.cylm(np.array(c) + np.array(d) * (h - 1.4), d, ro * .72, 3))
    knee = S.add(LC((22, -11, 46), (1, 0, 0), 7.5, 28), LC((44, -11, 46), (1, 0, 0), 6, 8))
    ring_in = S.sub(LC((18.5, -3, 23), (0, -1, 0), 8.0, 7) + LC((18.5, 6, 23), (0, -1, 0), 6.0, 12), LC((18.5, -8, 23), (0, -1, 0), 4.0, 5)) + LX(18, 29, -6, 5, 18, 28)
    half = S.add(hipj, thighj, calfj, sole, knee, ring_in)
    toe = LB([(22, -36, 0), (28, -46, 0), (46.5, -46, 0), (54.5, -36, 0), (54.5, -17, 0), (22, -17, 0), (31, -29, 14.6), (45, -29, 14.6), (49.5, -17.5, 16), (27.5, -17.5, 16), (22.6, -34, 6), (28.4, -44, 5.4), (46.4, -44, 5.4), (54, -34, 6)], 1.1)
    toe = S.sub(toe, LX(32, 43.4, -60, -42.6, -1, 4.4))
    toe_in = LX(26, 50.5, -33, 30, -1, 5.6) + LX(27, 49, -26, 40, -1, 12.5)
    toe = S.sub(toe, toe_in)
    dark_toe = LX(32.2, 43.2, -43.8, -30, 0, 4.2) + LX(26.2, 50.3, -32.8, -14, 0, 5.4) + LX(27.2, 48.8, -25.8, -14, 0, 12.3)
    sole = S.sub(sole, toe) 
    half = S.add(S.sub(half, toe), dark_toe)
    frame_m = S.add(pelvis, half, S.flipm(half))
    frame_m = S.sub(frame_m, tub(.15, 0), *[S.cylm((sx * 10, -7, 40), (0, 0, 1), M3_CLR / 2, 40) for sx in (-1, 1)], *[S.cylm((sx * 10, -7, 40), (0, 0, 1), M3_HEAD / 2 + .3, 24.5) for sx in (-1, 1)],
                    S.boxm(-9, 18, 4.5, 40, 30, 80), S.boxm(-200, 200, -200, 200, -40, -LEG))
    # ---- leg armour
    ankle = G([(28.5, -35, 13.5), (47.5, -35, 13.5), (34, -26, 26.5), (43, -26, 26.5), (32, -13, 26), (45, -13, 26), (28.4, -20, 13.5), (48, -20, 13.5), (31, -34, 19), (45, -34, 19)], 1.1)
    ankle = ankle.translate((0, 0, 2.4))
    calf_o = G([(37.2, -30, 52), (50, -26, 55), (59, -8, 56), (57, 10, 52), (59, 8, 26), (63, -10, 20), (57, -24, 14.5), (52, -28, 17), (45, -34.5, 30), (37.2, -37, 33), (37.2, -35, 47), (38, 10, 50), (40, 8, 28)], 1.2)
    calf_i = G([(36.8, -30, 52), (26, -27, 58), (18.6, -10, 58), (18.4, 8, 54), (19, 8, 30), (15.4, -10, 30), (20, -24, 14.5), (23.5, -28, 18), (28.6, -34.5, 30), (36.8, -37, 33), (36.8, -35, 47), (35, 10, 50), (34, 8, 28)], 1.2)
    kn_slot = G([(30, -60, 43), (44, -60, 43), (30, -60, 80), (44, -60, 80), (30, -20, 40), (44, -20, 40), (30, -20, 80), (44, -20, 80)], 0)
    ank_slot = G([(19, -60, 5), (56, -60, 5), (31.5, -60, 33), (43.5, -60, 33), (19, 0, 5), (56, 0, 5), (31.5, 0, 33), (43.5, 0, 33)], 0)
    core = calfj.translate((0, 0, 0))
    fender = G([(54, -20, 58), (59, -8, 63), (57, 8, 57), (66, -14, 38), (72, -2, 20), (74, 8, 17), (71, 14, 20), (67, 14, 38), (61, -20, 36), (66, -12, 21), (55, 4, 40)], 1.0)
    fender = S.sub(fender, calf_o, G([(40, -60, 70), (75, -60, 70), (40, -60, 10), (75, -60, 10), (40, -9, 70), (62, -13, 70), (40, -9, 10), (80, -13, 10)], 0), G([(40, -30, 10), (64, -24, 10), (69, 4, 10), (66, 20, 10), (40, 20, 10), (58, -20, 40), (60, 12, 44), (40, -20, 44), (40, 12, 44)], 0))
    cc = lambda M: S.sub(M, kn_slot, ank_slot, core.translate((0, 0, .1)), core, LX(36.85, 37.15, -60, -20, -5, 60), half)
    calf = cc(calf_o)
    calf_in = S.sub(cc(calf_i), calf)
    fin = G([(14.4, -4, 52), (19, -8, 56), (19, 4, 54), (14.6, 6, 38), (12.6, -4, 38), (19, -6, 34), (19, 6, 36)], .8)
    calf_in = S.add(calf_in, S.sub(fin, half, pelvis, calf))
    calf_in = S.sub(calf_in, LC((18.5, 0, 23), (0, -1, 0), 8.3, 30))
    thigh = G([(29.6, -30.5, 45), (41.4, -30.5, 45), (30, -20, 44), (41.4, -19, 44), (24, -24.5, 70), (34.6, -26.5, 70), (24.4, -12, 72), (36, -12, 72), (29, -32, 54), (40.4, -32, 54), (25.6, -29, 64), (36, -30.4, 64)], 1.1)
    hip = S.add(G([(11.5, -21, 82), (24, -24, 83), (34.5, -14, 80), (39, -5, 72), (33, -27.4, 70), (13.4, -28.6, 70), (12, 0, 81), (33, 3, 78), (38, 4, 70), (12, 2, 68)], 1.2),
                G([(8.6, -28.6, 71), (20.6, -29.4, 71), (19, -27, 55.5), (11.4, -25, 54), (8.8, -14, 71), (20.6, -14, 71), (18.6, -14, 56), (11, -14, 55)], 1.0),
                G([(30.6, -27.8, 71.5), (39, -14, 73), (44, -4, 60), (39, -15, 53.5), (34, -25, 60), (40, 5, 71), (43, 5, 60), (33, -10, 70)], 1.0))
    thigh = S.sub(thigh, half, hip)
    hip = S.sub(hip, half, pelvis, tub(.2, 0), nose(right), nose(left), nose(left).translate((0, -.4, -.4)), nose(right).translate((0, -.4, -.4)), S.place(L, S.cylm((12.2, -26.6, 0), (0, 0, 1), 14, 20)))
    pel = B(both([(9.4, -27, 62), (12.6, -23, 57), (6.4, -26, 49.4), (4, -20, 47), (11, -12, 63), (7, -12, 48)]), 1.0)
    glow = S.sub(B([(-6, -40, 54.2), (6.6, -40, 55.4), (5.4, -40, 58), (-6.4, -40, 57.4), (-6, -24, 54.2), (6.6, -24, 55.4), (5.4, -24, 58), (-6.4, -24, 57.4)], 0))
    pel = S.sub(pel, S.flipm(half), half, pelvis, hip, S.flipm(hip), nose(left), nose(right), nose(left).translate((0, -.4, -.4)), nose(right).translate((0, -.4, -.4)), tub(.2, 0))
    glow_p = glow ^ pel.translate((0, -.35, 0))
    r.add("shiftforge_frame", S.keep(S.sub(frame_m, toe, S.flipm(toe), pel, nose(left), nose(right))), DARK, explode=(0, 0, -30), support="tree", note="Print standing. Two M3 x 12 screws from below hold the chest.")
    r.add("shiftforge_pelvis", S.keep(S.sub(pel, glow)), STEEL, GUN, down=(0, 1, 0), explode=(0, -34, -30), support="tree", note="Glue to the frame.")
    r.add("shiftforge_waist_light", S.keep(glow_p), CYAN, down=(0, 1, 0), explode=(0, -50, -30), note="Plain cyan inlay, not lit.")
    dup("toe", toe, ORANGE, ex=(30, -40, -30), note="Print on the sole.")
    dup("ankle", S.sub(ankle, half, toe, calf, calf_in), STEEL, GUN, ex=(34, -56, -26), support="tree", note="Glue on.")
    dup("calf", calf, STEEL, GUN, ex=(44, -10, -26), support="tree", note="Slides over the frame from the front.")
    dup("calf_inner", calf_in, STEEL, GUN, ex=(30, -14, -26), support="tree", note="Glue to the frame.")
    dup("fender", S.sub(fender, half, calf, calf_in), ORANGE, down=(1, 0, 0), ex=(66, 0, -26), support="tree", note="Accent panel, glue to the calf.")
    dup("thigh", S.sub(thigh, calf, calf_in), STEEL, GUN, down=(0, 1, 0), ex=(34, -44, -20), support="tree", note="Glue on.")
    dup("hip", S.sub(hip, S.md.Manifold()), STEEL, GUN, down=(0, 1, 0), ex=(34, -36, -10), support="tree", note="Glue on.")

    # ---- arms: tyre between chest and cowl, one long screw through all three
    ay, az = ax
    tyre = S.cylm((37.0, ay, az), (1, 0, 0), 14.6, 14.6) + S.cylm((35.8, ay, az), (1, 0, 0), 13.0, 17.0)
    tc = []
    for k in range(15):
        a = 2 * math.pi * k / 15
        c, s = math.cos(a), math.sin(a)
        for x0, x1, o in ((34, 41.6, 0), (42.6, 46.0, math.pi / 15), (47.0, 55, 0)):
            tc.append(S.boxm(x0, x1, -.6, .6, 13.2, 17).rotate((math.degrees(a + o), 0, 0)).translate((0, ay, az)))
    tyre = S.sub(tyre, *tc, *[S.sub(S.cylm((x, ay, az), (1, 0, 0), 17, 1.0), S.cylm((x, ay, az), (1, 0, 0), 13.4, 1.0)) for x in (41.6, 46.0)], S.cylm((30, ay, az), (1, 0, 0), 6.2, 40),
                 S.sub(S.cylm((34, ay, az), (1, 0, 0), 10.4, 3.4), S.cylm((34, ay, az), (1, 0, 0), 7.8, 3.4)))
    axle = S.sub(S.cylm((32.4, ay, az), (1, 0, 0), 6.0, 24.4) + S.cylm((31.0, ay, az), (1, 0, 0), 9.0, 4.4), S.cylm((20, ay, az), (1, 0, 0), M3_TAP / 2, 60), tub(.05, 0))
    ob = B([(41, -20, 143), (57, -22, 143.5), (70, -19, 126), (73, -21, 110), (67, -20, 101), (39, 14, 144), (57, 16, 143), (71, 14, 125), (72, 12, 110), (65, 12, 101), (38, 14, 104)], 1.4)
    op = S.hullm([(x, y, z) for x, z in ((20, 137.4), (52, 138.4), (59.2, 126), (59.2, 103), (55, 90), (20, 90)) for y in (-60, 5)] + [(x, 9, z) for x, z in ((20, 133), (50, 133), (56, 124), (56, 90), (20, 90))])
    trim_o = S.hullm([(x, y, z) for x, z in ((20, 139.6), (53.4, 140.6), (61.8, 126.6), (61.8, 103), (57, 90), (20, 90)) for y in (-60, -16.4)])
    lamp = B([(57.5, -26, 118), (74.6, -23, 114.6), (74, -22, 102.4), (59, -25, 101), (58, -8, 118), (73, -8, 114), (73, -8, 102), (59, -8, 101)], 1.2)
    lf = S.frame((66.2, -23.0, 109.0), rz=9, ry=5)
    led_c = (66.2 + 0.4, -18.4, 109.0)
    ld = np.array((-.156, .988, 0))
    lamp_hole = S.place(lf, S.boxm(-5.6, 5.6, -9, 6, -2.0, 2.0))
    pocket = S.cylm(led_c, ld, C.LED_POCKET / 2, 30)
    cowl = S.sub(S.add(S.sub(ob, op), lamp), lamp_hole, pocket)
    lamp_front = B([(57.5, -26, 118), (74.6, -23, 114.6), (74, -22, 102.4), (59, -25, 101), (58, -8, 118), (73, -8, 114), (73, -8, 102), (59, -8, 101)], 1.2)
    lens = S.sub(lamp_hole, S.place(lf, S.boxm(-9, 9, -30, -2.6, -9, 9)), S.cylm(led_c, ld, 20, 30)) ^ lamp_front.translate((0, -.5, 0))
    rimf = S.place(lf, S.sub(S.boxm(-8.4, 8.2, -6, .2, -6.6, 6.4), S.boxm(-7.0, 6.8, -9, 9, -4.9, 4.7))) 
    trim = S.sub(ob ^ trim_o, op, lamp.translate((0, 0, .1)), lamp)
    cowl = S.sub(cowl, trim_o - op) if False else S.sub(cowl, trim)
    rim_p = rimf ^ lamp_front
    cowl = S.sub(cowl, rim_p)
    upper = B([(40, -11, 108), (57, -11, 108), (41, 10, 108), (57, 11, 108), (43, -14.5, 97.5), (54.4, -14, 98.5), (44, 3, 96), (53.4, 3, 96), (40.5, -13, 103)], 1.1)
    bridge = S.hullm([(40, 8.6, 134), (60, 8.6, 134), (40, 13, 134), (60, 13, 134), (42, 5, 104), (55, 5, 104), (42, 11.5, 104), (55, 11.5, 104)])
    capm = S.add(B([(33.4, -19, 141), (44, -23, 149), (54, -16, 147.6), (50, 2, 149), (37, 6, 148), (33, -4, 143), (40, -24, 131), (47, -23, 133), (36, -18, 131), (52, -14, 143), (36, 2, 141)], 1.2))
    hubcut = S.cylm((30, ay, az), (1, 0, 0), 15.6, 25.2)
    capm = S.sub(capm, hubcut)
    cap_o = S.sub(B([(34, -8, 146), (46, -13, 151.6), (57, -9, 149), (55, 8, 147), (40, 10, 150), (34, 6, 146), (46, 0, 152.4), (40, -2, 143), (56, 0, 143)], 1.0), capm, ob)
    arm = S.sub(S.add(cowl, upper, bridge, S.sub(capm, S.md.Manifold())), hubcut, S.cylm((40, ay, az), (1, 0, 0), M3_CLR / 2, 60), S.cylm((62.4, ay, az), (1, 0, 0), M3_HEAD / 2 + .2, 30), tub(.6, 0), nose(right).translate((.4, 0, 0)), wing(1), wing(1).translate((.4, 0, .3)),
                S.cylm((60, 6, 112), (-.6, 0, .35), 2.2, 0.01))
    wire = S.md.Manifold.batch_hull([S.sm(np.array(led_c) + ld * 8, 2.2, 14), S.sm((57, 6, 116), 2.2, 14)])
    arm = S.sub(arm, wire)
    dup("hub_cap", S.sub(S.cylm((65.4, ay, az), (1, 0, 0), M3_HEAD / 2 + .05, 4.0) + S.hullm([(73.8, ay + 5.6 * math.cos(t), az + 5.4 * math.sin(t)) for t in np.arange(6) * math.pi / 3] + [(69, ay + 6.4 * math.cos(t), az + 6.4 * math.sin(t)) for t in np.arange(6) * math.pi / 3]), arm), STEEL, GUN, down=(1, 0, 0), ex=(90, 0, 0), note="Push in over the axle screw.")
    dup("axle", S.sub(axle, nose(right)), DARK, down=(-1, 0, 0), ex=(12, 0, 0), note="One M3 screw from inside the chest, one from the outside of the cowl.")
    dup("tyre", tyre, TYRE, "TPU or PLA, matte", down=(-1, 0, 0), ex=(26, 0, 0), note="Slides on the axle. TPU feels like a real tyre.")
    dup("cowl", arm, STEEL, GUN, ex=(50, 0, 0), support="tree", note="Shoulder and upper arm in one piece.")
    dup("cowl_trim", S.sub(trim, rim_p, arm), ORANGE, down=(0, 1, 0), ex=(50, -30, 0), note="Thin accent, glue in.")
    dup("lamp_rim", rim_p, ORANGE, down=(0, 1, 0), ex=(50, -34, 0), note="Thin accent, glue in.")
    dup("lamp", lens, CYAN, "translucent PETG or PLA", down=(0, 1, 0), ex=(50, -48, 0), note="Shoulder light, press in from the front.")
    dup("shoulder_plate", S.sub(cap_o, arm, tub(.6, 0), wing(1)), ORANGE, ex=(50, 0, 24), support="tree", note="Accent panel, glue on.")
    outw = lambda M: M.translate((3.5, 0, -3.5))
    elbow = S.add(S.cylm((41.6, -4.5, 90.6), (1, 0, 0), 5.6, 12.4), B([(43.6, -9, 97), (51, -9, 97), (47, -18, 66), (55, -18, 66), (47, -10, 66), (55, -10, 66), (43.6, 1, 97), (51, 1, 97), (45, -16, 74), (57, -16, 74), (46, -4, 74), (57, -4, 74)], .8))
    fore = S.add(B([(50, -11, 97), (60, -11, 95.5), (66, -13, 80), (64, -17, 67), (52.5, -19, 66), (47, -20, 78), (47.6, -15, 93), (51, 5, 95), (60, 5, 94), (65, 2, 80), (62, -1, 68), (50, 0, 72)], 1.3),
                 B([(39.4, -13, 92), (47, -20, 90), (52, -23.6, 82), (47, -23.6, 70), (40.4, -17, 76), (38.4, -9, 84), (41, 0, 90), (42, -1, 76), (52, -4, 80)], 1.1))
    fore = S.sub(fore, S.boxm(43, 51.6, -12, 6, 84, 100), S.hullm([(47.4, -40, 60), (47.9, -40, 60), (47.4, -40, 100), (47.9, -40, 100), (47.4, -17, 60), (47.9, -17, 60), (47.4, -17, 100), (47.9, -17, 100)]))
    fplate = S.sub(B([(60, -9, 96.5), (68, -11, 88), (69.6, -12, 75), (66.4, -14, 71.6), (61, 3, 95), (67.4, 2, 88), (69, 0, 75), (65, 0, 72), (60, -4, 80)], 1.0), fore)
    # fist: four curled fingers and a thumb, grey plate on the back of the hand
    ff = S.frame((52.0, -17.0, 60.0), rx=-12, rz=6)
    fist = [B([(sx * 5.0, sy * 5.6, z) for sx in (-1, 1) for sy in (-1, 1) for z in (-6, 7)], 1.6)]
    for i in range(4):          # knuckles up front, finger tips folded back towards the thigh
        z, k = 6.2 - 3.9 * i, 1 - .06 * abs(i - 1)
        fist += [B([(x, y * k, z + dz) for dz, e in ((-1.85, .5), (1.85, .5), (0, 0)) for x, y in ((4.6 - e, -8.6 + e), (-2.4, -9.8 + e), (4.6 - e, 0), (-2.4, 0))], .55),
                 B([(x, y * k, z + dz) for dz, e in ((-1.85, .5), (1.85, .5), (0, 0)) for x, y in ((-2.7, -9.6 + e), (-7.6 + e, -6.4), (-8.0 + e, -1), (-2.7, 0))], .55),
                 B([(x, y * k, z + dz) for dz, e in ((-1.85, .5), (1.85, .5), (0, 0)) for x, y in ((-7.8 + e, -.6), (-7.2 + e, 4.6), (-3, 5.6 - e), (-3, -.6))], .55)]
    fist += [B([(-9.6, -6.4, 3.0), (-5, -10.6, 3.6), (-9.6, -5.4, 7.6), (-5, -9.6, 8.2), (-8.6, 4, 5.4), (-4, 4, 5.4), (-8.6, 4, 10), (-3, 3, 10.4)], .9), S.boxm(-4, 5, -4, 6, 5, 13)]
    fist = S.place(ff, S.add(*fist))
    back = S.place(ff, B([(5.2, -7.6, -6), (8.6, -5, -5), (8.8, 5, -5), (5.2, 7.6, -6), (5.2, -7.6, 7), (9.4, -5, 6), (9.2, 6, 6), (5.2, 7.6, 7)], .9))
    hand = S.sub(S.add(elbow, fist), upper, fore, arm)
    hand, fore, fplate, back = outw(hand), S.sub(outw(fore), arm), outw(fplate), outw(back)
    hand = S.sub(S.add(hand, S.sub(S.cylm((42, -4.5, 93), (1, 0, 0), 4.6, 13) + B([(44, -8, 90), (52, -8, 90), (44, 0, 90), (52, 0, 90), (44, -7, 101), (51, -7, 101), (44, 0, 101), (51, 0, 101)], .6), fore)), arm, upper)
    dup("hand", hand, DARK, ex=(54, -14, -24), support="tree", note="Elbow and fist in one piece. Glue into the forearm.")
    dup("forearm", S.sub(fore, arm), STEEL, GUN, ex=(62, -10, -20), support="tree", note="Glue to the elbow.")
    dup("knuckle_plate", S.sub(back, fore, hand), STEEL, GUN, down=(-1, 0, 0), ex=(74, -10, -24), note="Glue on.")
    dup("forearm_plate", fplate, ORANGE, down=(-1, 0, 0), ex=(80, -10, -14), support="tree", note="Accent panel, glue on.")

    # ---- head
    hz = np.array((0, -1.0, 1.4))
    H = lambda pts, c=.8: B([tuple(np.array(p) + hz) for p in both(pts)], c)
    H1 = lambda s, pts, c=.8: B([tuple(np.array((s * x, y, z)) + hz) for x, y, z in pts], c)
    helm = S.add(H([(13.6, -15.4, 144), (15.6, -8, 141), (16.4, 6, 143), (14, 10, 133), (13, 8, 131), (9.4, -13, 150.5), (8, 6, 152.5), (13.6, 5, 149), (14, -6, 149)], 1.0),
                 H([(13.4, 8, 131), (13.4, -4, 131), (13.8, -6, 142), (14, 10, 142), (9, 10, 131)], .8))
    brow = H([(0, -23.4, 142.0), (15.2, -14.4, 145.8), (15.4, -13, 149), (0, -21.6, 150), (0, -10, 148), (13, -4, 148)], .8)
    crest = S.add(H([(3.6, -21.6, 149.4), (3.2, 5, 150), (2.6, -15.5, 156), (2.2, 3, 155.4)], .7), *[H1(s, [(4.6, -17.6, 149), (8.6, -14.6, 148.6), (5.2, 5, 150), (8.8, 5, 149), (5, -10.5, 154.2), (7.4, -9, 153), (5, 3, 153.6), (7, 3, 152.6)], .6) for s in (-1, 1)])
    band = H([(12.4, -14.0, 134.6), (12.4, -14.0, 145), (13.4, 2, 134.6), (13.4, 2, 145), (0, -17.2, 134.6), (0, -17.2, 145)], .3)
    jaw = H([(0, -21.4, 137.6), (8.6, -16.4, 138.4), (10.6, -11, 137.4), (0, -20.6, 129.4), (4.4, -18.4, 128.2), (8.4, -11, 129), (8, -2, 129), (10, -2, 137)], .8)
    jaw = S.sub(jaw, *[S.md.Manifold.batch_hull([S.sm(np.array(a) + hz, .4, 8), S.sm(np.array(b) + hz, .4, 8)]) for s in (-1, 1) for a, b in (((s * 4.2, -20.0, 138), (s * 3.0, -20.0, 128)),)])
    cheek = lambda s: H1(s, [(11.8, -15.4, 141.6), (16.2, -8, 142.8), (16.6, -1, 138), (13.4, -4, 128.6), (10.4, -13.4, 128.4), (9.6, -14.8, 134), (11, 0, 130), (12, 0, 141)], .8)
    slitc = lambda s, g=0.0, y1=-9.0: S.hullm([tuple(np.array((s * x, y, z)) + hz) for y in (-34, y1) for x, z in ((3.6 - g, 137.9 - g), (10.6 + g, 139.8 - g * .5), (10.4 + g, 142.1 + g), (3.3 - g, 140.3 + g))])
    leds = [(tuple(np.array((s * 6.7, -9.4, 140.0)) + hz), (0, 1, 0)) for s in (-1, 1)]
    neck = S.cylm((0, -6, 122), (0, 0, 1), 5.5, 22)
    room = S.boxm(-13.3, 13.3, hz[1] - 9.4, hz[1] + 1, hz[2] + 133.2, hz[2] + 146.8)
    barb = S.boxm(-12.0, 12.0, hz[1] - 11.0, hz[1] - 9.6, hz[2] + 135.4, hz[2] + 144.4)
    bar_c = S.boxm(-12.2, 12.2, hz[1] - 11.1, hz[1] - 5, hz[2] + 135.2, hz[2] + 144.6)
    solid_h = S.add(helm, brow, crest)
    face = S.sub(band, slitc(1), slitc(-1), bar_c, room, neck)
    front_b = band
    lens_h = S.add(barb, *[slitc(s, -.12, -10.6) ^ front_b.translate((0, -.4, 0)) for s in (-1, 1)])
    t_in = tub(.15, 0)
    helm_m = S.sub(solid_h, band, room, neck, bar_c, t_in)
    helm_m = S.keep(helm_m)
    helm_m = S.sub(helm_m, intake(0.25))
    for nm, M, col, ex, nt in (("helmet", helm_m, STEEL, (0, 0, 44), "Print standing on the neck."), ("face", S.sub(face, helm_m, t_in), BLACK, (0, -34, 40), "Print with the back on the plate."), ("jaw", S.sub(jaw, band, helm_m, t_in, room, neck, bar_c, *[cheek(s) for s in (-1, 1)]), STEEL, (0, -52, 36), "Glue on.")):
        r.add(f"shiftforge_{nm}", S.keep(M), col, down=(0, 1, 0) if nm != "helmet" else (0, 0, -1), explode=ex, support="tree", note=nt)
    r.add("shiftforge_eye_bar", S.keep(S.sub(lens_h, helm_m)), CYAN, "translucent PETG or PLA", down=(0, 1, 0), explode=(0, -22, 40), note="Eye diffuser for two LEDs.")
    dup("cheek", S.sub(cheek(1), helm_m, band, t_in, room, wing(1), nose(right)), ORANGE, down=(-1, 0, 0), ex=(16, -20, 40), support="tree", note="Glue on.")
    ear = B([(x, y, z + hz[2]) for x, y, z in ((13, -16, 145), (18, -10, 140), (19, 0, 142), (13.5, 2, 148), (13.6, -13.5, 152), (22.4, -7, 161.5), (24, -3, 162), (21.4, 2, 153), (20, -9, 151))], .7)
    disc_e = S.sub(S.cylm((14.4, 2.0, 140.6), (1, 0, 0), 5.6, 4.6), S.cylm((17.8, 2.0, 140.6), (1, 0, 0), 3.4, 5))
    dup("ear", S.sub(ear, helm_m, cheek(1)), ORANGE, down=(-1, 0, 0), ex=(18, 0, 50), support="tree", note="Glue to the helmet.")
    dup("ear_disc", S.sub(disc_e, helm_m, ear, cheek(1), t_in), DARK, down=(-1, 0, 0), ex=(26, 0, 40), note="Glue to the helmet.")

    rg = S.place(S.loc4(dial), S.sub(S.cylm((0, 0, 12.25), (0, 0, 1), 11.4, 1.6), S.cylm((0, 0, 0), (0, 0, 1), 10.05, 30)))
    r.add("shiftforge_dial_ring", rg, "#f0901c", down=neg(n), explode=(0, -84, 0), note="Press onto the dial.")
    leds = leds + [((s * led_c[0], led_c[1], led_c[2]), (s * ld[0], ld[1], ld[2])) for s in (-1, 1)]
    C.fit_core(r, lcd, dial, pause, tray, leds, hub(), "#66636a", BLACK, knob_mat="silk PLA",
               ex=dict(lcd=(0, 20, 0), clamp=(0, 32, 0), dial=(0, 20, 0), pause=(0, -52, 0), cap=(0, -72, 0), knob=(0, -72, 0), tray=(0, 44, 0), led0=(0, -10, 40), led1=(0, -10, 40), led2=(-50, 16, 0), led3=(50, 16, 0)))
    r.info.update(leds=leds, face=5, usb=tray, feet=[(-46, -30), (46, -30), (-47, 22), (47, 22)])
    settle(r)
    C.lift(r, LEG)
    return r


def hub():
    """Dark wheel hub with a satin face and a seat for the orange ring."""
    k = S.exact(knob(11.9, 13.5, 44, 0.6, 0.0, 0.7))
    return S.sub(k, S.sub(S.cylm((0, 0, 12.2), (0, 0, 1), 20, 9), S.cylm((0, 0, 0), (0, 0, 1), 9.95, 30)))
