"""Vault Drake: a jade dragon that guards a glowing amber crystal.

The crystal and its bronze collar are the dial. Heights in this file count from
the deck of the plinth; ``put`` lifts the finished solids.
"""
from .. import common as C
from .. import sculpt as S
from ..common import KNOB_GAP, M3_CLR, M3_TAP, Robot
from ..console import DECK_Z as DK, Console
from ..geo import math, np
from .keycap_cat import rrect, slab

JADE, BRONZE, GOLD, STONE, AMBER, BLACK = "#385240", "#94704a", "#c0923f", "#555257", "#f08a10", "#141416"
SILK = "silk PLA"
DX, DY = -21.0, -1.0
F = S.F


def crystal():
    """Cut gem: 34 mm wide, narrow foot, uneven facets."""
    rng = np.random.default_rng(7)
    pts = [(1.0, -1.5, 40.5)]
    for z, r, n, o in ((35.5, 8.6, 5, .2), (29.5, 14.2, 7, .5), (22.5, 16.9, 8, .1), (16.0, 14.4, 7, .4), (12.6, 11.6, 9, 0)):
        for k in range(n):
            a = 2 * math.pi * (k + o + rng.uniform(-.12, .12) * (z > 13)) / n
            pts.append((r * math.cos(a), r * math.sin(a), z + (rng.uniform(-1.3, 1.3) if 13 < z < 35 else 0)))
    return S.block(pts, .9)


def dial():
    """Knurled bronze collar with the shaft socket, open floor for the light."""
    h0, h1, R = KNOB_GAP, KNOB_GAP + 12.0, 22.4

    def ring(P):
        r = np.sqrt(P[:, 0] ** 2 + P[:, 1] ** 2)
        d = np.maximum(np.abs(P[:, 2] - (h0 + h1) / 2) - (h1 - h0) / 2 + 1.0, r - R + 1.0)
        q = np.sqrt(np.maximum(np.abs(P[:, 2] - (h0 + h1) / 2) - (h1 - h0) / 2 + 1, 0) ** 2 + np.maximum(r - R + 1, 0) ** 2)
        out = np.where(d > 0, q, d) - 1.0
        u, v = np.arctan2(P[:, 1], P[:, 0]) * 30 / (2 * math.pi), (P[:, 2] - h0) / 4.7
        tri = lambda t: np.abs(np.mod(t, 1) - .5) * 2
        k = np.maximum(S.step(.72, 1.0, tri(u + v)), S.step(.72, 1.0, tri(u - v)))
        band = S.step(h0 + 1.2, h0 + 1.8, P[:, 2]) * (1 - S.step(h1 - 2.4, h1 - 1.8, P[:, 2]))
        return out + band * (0.15 + 0.95 * k)
    c = S.sub(S.carve(ring, (-R, -R, h0), (R, R, h1)), S.cylm((0, 0, -1), (0, 0, 1), 18.3, 30))
    c = S.sub(c, S.cylm((0, 0, h1 - 1.2), (0, 0, 1), 18.2, 1.3, 19.6))
    spokes = [S.boxm(6, 19.5, -2.2, 2.2, h0, h0 + 4.5).rotate((0, 0, a)) for a in (45, 135, 225, 315)]
    hub = S.cylm((0, 0, h0), (0, 0, 1), 9.0, 10.8)
    return S.sub(S.add(c, hub, *spokes), S.exact(C.shaft_bore()))


def build():
    r = Robot("vault_drake", "Vault Drake")
    con = Console(half=64, style="stone", corner=(9, 24), top_in=3.0, dial_xy=(DX, DY), tray_x=22, lcd_x=-22, pause_x=22.5)
    ld = [con.deck_led(DX - 14.4, DY + 3), con.deck_led(DX + 14.4, DY + 3)]
    screws, wire = [(24, 30), (-6, 36)], (8, 30)
    base = con.body(adds=[t[0] for t in ld], cuts=[c for t in ld for c in t[1]] + [S.cylm((*wire, DK - 6), (0, 0, 1), 5, 12)] + [S.cylm((x, y, DK - 9), (0, 0, 1), M3_CLR / 2, 12) for x, y in screws] + [slab(S.loc4(con.lcd), rrect(25.6, 14.6, 3.2), -1.25, 4)], lined=True)
    r.add("drake_display_frame", C.lcd_liner(con.lcd, 25.4, 14.4), BLACK, "PLA, gloss", down=C.nrm(con.lcd), explode=(0, -64, 0), note="Print face down, push in from the front.")
    r.add("drake_plinth", base, STONE, "stone PLA, matte", note="Print standing. The slope and the window print without support.")
    r.add("drake_service_cover", con.cover(), STONE, "stone PLA, matte", explode=(0, 0, -62), note="Print flat.")
    up = lambda M: M.translate((0, 0, DK))

    # the crystal turns: everything keeps clear of it
    def turning(P):
        q = np.sqrt((P[:, 0] - F(DX)) ** 2 + (P[:, 1] - F(DY)) ** 2)
        z = P[:, 2]
        R = np.interp(z, (0, 14.4, 15.0, 17, 23, 30, 36, 41, 43), (24.0, 24.0, 16.2, 16.6, 18.4, 15.8, 10.4, 4.0, -3)).astype(F)
        return (q - R) * .9

    # ------------------------------------------------------------ body
    neck = S.Tube([(0, 26, 24), (-4, 23, 37), (-11, 19, 47), (-17, 14, 55)], [15, 12.2, 10.6, 10.5])
    core = S.U(S.ell((-3, 27, 21), (19, 13.5, 21)), S.ell((22, 28, 15), (25, 14, 16), ry=8), S.sph((14, 19, 29), 9.8), S.sph((-25, 21, 28), 9.0), neck, k=7)
    haunch = S.U(S.ell((39, 24, 15), (13.5, 15, 16), ry=-15), S.ell((-43, 24, 11), (10.5, 15, 13)), k=1)

    def skin(P):                                # scales run down from the neck
        x, y, z = P[:, 0] - F(4), P[:, 1] - F(30), P[:, 2]
        lean = np.clip(z - 34, 0, 30) * F(.45)
        a = np.arctan2(x + lean, -(y + lean * .4))
        return S.scales(60 - z + .25 * np.abs(x), a * 21, 8.0, 1.35)
    def thigh(P):
        q = P - S.A(41, 20, 17)
        return S.scales(np.sqrt((q ** 2).sum(1)) * .0 + 40 - P[:, 2] + .5 * (P[:, 0] - 39), P[:, 1] * 1.0 + .5 * P[:, 0], 8.2, 1.3)
    ra = S.Tube([(12, 19, 33), (25, 9, 27), (28, -2, 19), (18, -9, 17.5), (8, -10, 19)], [9.8, 8.8, 7.2, 5.6, 5.2])
    la = S.Tube([(-24, 21, 30), (-41, 18, 30), (-50, 9, 26), (-49, -1, 28), (-43.5, -7, 30)], [9, 7.6, 6.6, 5.4, 5.0])
    arm = lambda t: S.bump(t, lambda P, t=t: (lambda u, a, q: S.scales(u, a * q, 7.0, 1.2) * (1 - S.step(t.s[-1] - 9, t.s[-1] - 4, u)))(*t.uv(P)))
    fr = [[(4, -10, 21), (-1.5, -11.6, 23), (-4.6, -12.6, 19.5)], [(6, -12, 20), (2.6, -16.6, 21), (-.6, -18.6, 17)], [(9, -12.5, 18), (8, -18.6, 17.5), (5.4, -21.2, 13)]]
    fl = [[(-41, -8, 32.5), (-37.4, -13.5, 35.4), (-33.4, -15.4, 33.4)], [(-43, -9, 30.8), (-41, -15, 32.4), (-37.4, -17.4, 29.6)], [(-45, -8, 28.6), (-45.6, -14.4, 28.6), (-42.4, -17.4, 25.4)]]
    toes = [[(-48, 6, 4), (-50 + 4.6 * i, -4 - (1.4 if i == 1 else 0), 4.6), (-50.4 + 4.6 * i, -9 - (1.4 if i == 1 else 0), 2.8)] for i in range(3)]
    fin = [S.Tube(p, [3.4, 3.1, 2.5], 4) for p in fr + fl] + [S.Tube(p, [4.6, 3.6, 2.9], 4) for p in toes]
    knuckle = [S.bump(t, lambda P, t=t: .45 * np.maximum(np.sin(t.uv(P)[0] * 1.9), 0)) for t in fin]
    ct = [(-5.4, -13.2, 14.8), (-2.6, -20.0, 11.2), (3.4, -23.0, 7.6), (-31.4, -16.2, 29.0), (-34.8, -18.4, 24.4), (-39.8, -18.2, 20.2)] + [(p[2][0] - .3, p[2][1] - 4.6, .9) for p in toes]
    claws = []
    for t, tip in zip(fin, ct):
        a = t.p[-1]
        d = np.array(tip) - a
        mid = a + d * .55 + np.array((0, -.9, .5))
        claws.append(S.Tube([a - d * .12, mid, tip], [2.55, 1.9, .35], 6))
    foot = S.ell((-47, 7, 4.5), (6.5, 9, 6.0))

    # ---- tail
    tail = S.Tube([(30, 33, 11), (45, 27, 11), (52, 13, 10.6), (46, -2, 10), (33, -11, 8.6), (20, -17, 6.2), (10.5, -21, 3.4)], [11.5, 11, 10.4, 9.8, 8.2, 5.4, 2.4])
    tl = S.bump(tail, lambda P: (lambda u, a, q: S.scales(u, a * np.maximum(q, 5), 8.0, 1.35) * S.step(0, 8, u) * (1 - S.step(tail.s[-1] - 12, tail.s[-1] - 5, u)))(*tail.uv(P)))
    blade = S.Tube([(15, -19, 5.0), (8, -22.4, 3.8), (1.5, -24.2, 1.2)], [4.0, 3.4, .4], 8, squash=.75)
    tspk = []
    for i in (33, 27, 20.5, 14.5, 8.5):
        j = int(i)
        p, q, rr = tail.p[j], tail.p[min(j + 4, len(tail.p) - 1)], tail.r[j]
        d = (q - p) / np.linalg.norm(q - p)
        o = p + np.array((0, 0, rr * .86)) + np.array((-d[1], d[0], 0)) * rr * -.25
        L = 3.0 + rr * .62
        tspk.append(S.Tube([o - d * L * .6, o + d * L * .3 + (0, 0, 2.0), o + d * L * 1.2 + (0, 0, 2.6 - (rr - tail.r[min(j + 5, len(tail.r) - 1)]))], [1.2, 2.9, .35], 6))

    # ---- mane on the back of the neck
    mane = [S.Tube(p, q, 6, squash=.55, up=(.2, -.75, .6)) for p, q in (
        (((-4, 20, 55), (8, 20, 54), (21, 20, 47)), (4.8, 5.4, .4)), (((-1, 19, 48), (13, 16, 46), (30, 17, 39)), (5.2, 5.8, .4)), (((-8, 24, 62), (3, 27, 62), (13, 30, 57)), (3.6, 3.8, .4)), (((4, 26, 42), (16, 30, 42), (27, 33, 37)), (4, 4, .4)))]
    ridge = lambda t: S.groove(t, lambda P, t=t: np.sin(t.uv(P)[1]) * 3, .35, .5)

    # ------------------------------------------------------------ head, local frame, nose towards -Y
    M = S.frame((-18.5, 11, 57.5), rx=7, ry=-3, rz=-27)
    E, En = np.array((11.6, -11.4, 3.2)), np.array((.60, -.79, .06))
    ef = S.frame(tuple(E), rz=math.degrees(math.atan2(.60, .79)))
    skull = S.U(S.ell((0, 1, 2), (16.8, 16.5, 14.6)), S.mirror(S.ell((11.0, -3.5, -5.5), (7.6, 9, 7))), k=6)
    snout = S.U(S.ell((0, -16, -4.8), (10.6, 13.5, 7.6)), S.ell((0, -25.6, -3.6), (8.0, 6.4, 6.0)), S.cap((0, -10, 5), (0, -25, -.6), 6.5, 4.4), k=5)
    jaw = S.ell((0, -14.5, -11.2), (9.2, 13.4, 5.2))
    nose = S.mirror(S.U(S.ell((4.4, -28.2, -.6), (2.9, 3.4, 2.6)), k=0))
    lids = S.mirror(S.sph(tuple(E), 8.1))
    brow = S.mirror(S.Tube([(3.6, -18.4, 7.2), (9.5, -18.0, 11.4), (16.4, -12.4, 12.2), (20.6, -3, 9.4)], [1.6, 2.7, 2.9, .8], 6))
    under = S.mirror(S.Tube([(8.5, -20.0, -1.6), (14.4, -16.6, -3.4), (19.2, -8.6, -1.0)], [.9, 1.5, .8], 6))
    plates = S.mirror(S.Tube([(2.6, -19, 5.6), (3.4, -9, 13.6), (5.4, 2, 17.4)], [1.2, 2.4, 1.6], 6))
    head = S.U(skull, snout, jaw, k=4)
    head = S.U(head, nose, k=2.2)
    head = S.U(head, lids, k=2.5)
    head = S.U(head, brow, under, plates, k=1.6)
    def lip(P):
        y = P[:, 1]
        return P[:, 2] - (-9.0 + 5.6 * S.step(-17, -1, y) + 1.1 * np.exp(-(P[:, 0] / 3) ** 2) * S.step(-20, -28, y) - .9 * np.exp(-((y + 19) / 5) ** 2))
    mouthy = lambda P: S.step(1.5, -1.5, P[:, 1])
    head0 = head
    head = lambda P: head0(P) + .95 * np.exp(-(lip(P) / .55) ** 4) * mouthy(P)
    def hskin(P):
        a = np.arctan2(P[:, 0], P[:, 2] + 6)
        m = S.step(-9, 4, P[:, 1])
        return S.scales(P[:, 1] + 30, a * 15, 7.0, 1.0) * m + .28 * S.scales(P[:, 1] + 30, a * 12, 4.0, 1.0) * (1 - m) * S.step(-29, -22, P[:, 1]) * S.step(-7, -4, P[:, 2]) * (1 - S.step(5.8, 7.6, np.sqrt(((np.abs(P) * S.A(1, 0, 0) + P * S.A(0, 1, 1) - S.A(*E)) ** 2).sum(1))) * 0)
    head = S.bump(head, hskin)
    crest = [S.Tube(p, q, 6, squash=.6, up=(1, 0, .2)) for p, q in (
        (((0, -5, 15), (0, 6, 23), (0, 21, 27)), (3.4, 4.0, .4)), (((5.4, -2, 14), (6.4, 8, 20), (5.6, 21, 22)), (3.2, 3.6, .4)), (((-5.4, -2, 14), (-6.4, 8, 20), (-5.6, 21, 22)), (3.2, 3.6, .4)))]
    ears = [S.Tube(p, q, 6, squash=.42, up=(.55, -.75, .3)) for p, q in ((((14, 0, 5), (22, 7, 10), (31, 15, 16)), (3.6, 5.4, .4)), (((14, 2, -1), (22.5, 10, 2.0), (32, 18, 5.5)), (3.6, 5.2, .4)))]
    earf = S.mirror(S.U(*[ridge(t) for t in ears], k=.5))
    head = S.U(head, *[ridge(t) for t in crest], earf, k=1.4)
    nostr = S.mirror(S.ell((4.7, -31.0, -.9), (1.35, 2.6, 1.7), rz=25))
    slit = S.mirror(S.at(ef, S.ell((0, -8, -.4), (7.0, 6, 4.3), ry=-15)))
    ballp = S.mirror(S.sph(tuple(E), 6.55))
    inside = S.U(S.ell((0, 1.5, 1.0), (13.6, 13.4, 11.4)), k=0)
    inside = S.D(inside, S.mirror(S.sph(tuple(E), 8.1)), k=0)
    discs = S.mirror(S.cap(tuple(E - En * .6), tuple(E - En * 12), 6.65, 7.0))
    throat = S.cap((0, 5, -4), (3, 9, -24), 8.4)
    horn_t = S.Tube([(8.2, 0, 11), (11.4, 7, 17.4), (14.6, 18, 20.4), (17.0, 28.5, 22.4), (17.6, 34, 30.5)], [5.6, 5.3, 4.3, 2.9, .5], 8)
    horn = S.bump(horn_t, lambda P: (lambda u, a, q: .8 * np.minimum(q / 4.5, 1) * np.mod(u / 5.6, 1.0) ** 2 * S.step(0, 6, u))(*horn_t.uv(P)))
    spk_t = S.Tube([(13.5, 0, -8), (20, 5, -8.4), (26.5, 11, -7)], [3.2, 2.8, .35], 6, squash=.7, up=(0, 0, 1))
    lo, hi = np.array((-34, -36, -20)), np.array((34, 36, 34))
    hcut = S.U(nostr, slit, ballp, inside, discs, throat, S.mirror(S.off(horn_t, .8)), S.mirror(S.off(spk_t, .1)), k=0)
    chin = lambda P: np.maximum(np.maximum(lip(P) + .3, P[:, 1] + 3.5), -(P[:, 2] + 17.5))
    full = S.D(head, hcut)
    H = lambda f, a=lo, b=hi, **k: S.place(M, S.carve(f, a, b, **k))
    head_m = H(S.D(full, chin))
    chin_m = H(S.I(full, S.off(chin, -.08)), (-14, -36, -20), (14, 0, 0))
    r.add("drake_head", up(head_m), JADE, explode=(-10, -10, 60), support="tree", note="Print standing on the neck, 0.12 mm layers.")
    r.add("drake_chin", up(chin_m), GOLD, SILK, explode=(-22, -34, 48), support="tree", note="Glue under the snout.")
    for nm, fl_ in (("left", True), ("right", False)):
        k = (lambda f: S.flip(f)) if fl_ else (lambda f: f)
        s = -1 if fl_ else 1
        b = lambda a, c: ((min(s * a[0], s * c[0]), a[1], a[2]), (max(s * a[0], s * c[0]), c[1], c[2]))
        r.add(f"drake_horn_{nm}", up(H(k(horn), *b((0, -8, 4), (26, 40, 34)))), BRONZE, SILK, explode=(s * 14 - 10, 10, 84), support="tree", note="Glue into the head.")
        r.add(f"drake_cheek_spike_{nm}", up(H(k(S.D(spk_t, S.neg_(S.off(S.neg_(inside), 0)))), *b((8, -6, -14), (30, 16, 0)))), BRONZE, SILK, explode=(s * 34 - 10, 0, 60), note="Glue into the cheek.")
        n4 = np.array((s * En[0], En[1], En[2])); e4 = np.array((s * E[0], E[1], E[2]))
        ball = S.I(S.sph(tuple(e4), 6.45), S.plane(tuple(e4 - n4 * .5), tuple(-n4)))
        pupil = S.at(S.frame(tuple(e4), rz=math.degrees(math.atan2(s * .5, .86))), S.ell((0, -6.4, .3), (1.25, 1.15, 4.0)))
        r.add(f"drake_eye_{nm}", up(H(S.D(ball, pupil), tuple(e4 - 7), tuple(e4 + 7))), AMBER, "translucent PETG or PLA, gloss", explode=(s * 6 - 24, -40, 66), note="Drop in from behind, the LED disc follows.")
        r.add(f"drake_pupil_{nm}", up(H(S.I(S.off(pupil, -.05), S.sph(tuple(e4), 6.6)), tuple(e4 - 8), tuple(e4 + 8), h=.3)), BLACK, "PLA, gloss", down=(.4, .9, 0), support="flat", explode=(s * 6 - 28, -52, 66), note="Or a drop of black paint.")
    leds = [(tuple(S.pts_at(M, [np.array((s * E[0], E[1], E[2])) - np.array((s * En[0], En[1], En[2])) * .8])[0] + (0, 0, DK)), tuple(M[:3, :3] @ np.array((-s * En[0], -En[1], -En[2])))) for s in (-1, 1)]

    # ------------------------------------------------------------ put the body together
    headW = S.at(M, S.off(head, .08))
    paint = S.U(S.bump(core, skin), S.bump(haunch, thigh), k=1.5)
    # belly plates from the throat to the crystal
    cx = lambda z: np.interp(z, (0, 15, 30, 42, 52), (-3, -3, -5, -9, -14)).astype(F)
    wd = lambda z: np.interp(z, (0, 15, 30, 42, 52), (9.5, 11.5, 11, 8.6, 7.6)).astype(F)
    smooth = S.U(core, k=0)
    def lane(P):
        z = P[:, 2]
        return np.maximum(np.maximum(np.abs(P[:, 0] - cx(z) + .35 * (P[:, 1] - 12)) - wd(z), P[:, 1] - np.interp(z, (0, 30, 52), (24, 20, 15)).astype(F)), 6 - z)
    def plate(P):
        s = np.abs(P[:, 0] - cx(P[:, 2]) + .35 * (P[:, 1] - 12))
        u = (62 - P[:, 2] + .62 * (9 - s)) / 6.4
        return .35 + 1.0 * np.mod(u, 1.0) + .35 * np.exp(-(s / .5) ** 2)
    deep = S.off(smooth, -2.2)
    wing_root = S.Tube([(14, 32, 34), (20, 34.5, 50), (20.5, 35, 68)], [6.2, 4.0, 3.3], 8)
    parts = S.U(paint, arm(ra), arm(la), S.U(*knuckle[:3], k=1.2), S.U(*knuckle[3:6], k=1.2), S.U(foot, *knuckle[6:], k=1.8), tl, *[ridge(t) for t in mane], k=1.6)
    fold = S.U(S.ell((-22, 38, 25), (15, 5, 19), ry=28), k=0)          # the other wing, folded flat on the back
    fold = S.groove(fold, lambda P: np.sin((P[:, 0] * .8 + P[:, 2] * .45) * .62) * 1.6, .4, .8)
    parts = S.U(parts, fold, k=1.5)
    chan = S.U(S.cap((8, 30, -3), (4, 27, 26), 4.4), S.cap((4, 27, 26), (-17, 14, 58), 4.4), k=0)
    ground = lambda P: P[:, 2]
    cutters = S.U(turning, headW, S.off(S.I(lane, S.neg_(deep), S.off(smooth, 1.8)), .06), chan, *[S.off(c, .06) for c in claws], *[S.off(t, .06) for t in tspk], S.off(blade, .06), *[S.cap((x, y, -4), (x, y, 11), M3_TAP / 2) for x, y in screws], S.off(wing_root, .1), ground, S.at(M, throat), k=0)
    r.add("drake_body", up(S.carve(S.D(parts, cutters), (-60, -30, 0), (62, 44, 72))), JADE, explode=(0, 10, 26), support="tree", note="Print standing with tree support, 0.16 mm layers. Two M3 x 10 screws from below.")
    r.add("drake_belly", up(S.carve(S.D(S.I(S.bump(smooth, plate), lane, S.neg_(deep)), turning, headW, chan, S.off(ra, .9), S.off(la, .9)), (-30, -4, 5), (16, 30, 56))), GOLD, SILK, explode=(-6, -40, 20), support="tree", note="Glue to the chest.")
    names = [f"drake_claw_{n}_{i}" for n in ("right", "left", "foot") for i in (1, 2, 3)]
    for nm, t in zip(names, claws):
        r.add(nm, up(S.carve(S.D(t, turning, ground), t.p.min(0) - 3, t.p.max(0) + 3, h=.3)), BRONZE, SILK, explode=(0, -26, 22), note="Tiny part. A brim helps; or paint the claws.")
    for i, t in enumerate(tspk):
        r.add(f"drake_tail_spike_{i + 1}", up(S.carve(S.D(ridge(t), S.off(ridge(blade), .08)), t.p.min(0) - 4, t.p.max(0) + 4, h=.35)), BRONZE, SILK, explode=(12, -8, 44), note="Glue into the tail.")
    r.add("drake_tail_blade", up(S.carve(S.D(ridge(blade), ground), (-2, -30, 0), (22, -12, 12), h=.35)), BRONZE, SILK, explode=(0, -20, 26), note="Glue to the end of the tail.")

    # ------------------------------------------------------------ wing: green frame, golden membrane
    lead = S.Tube([(20.5, 35, 68), (31, 35.5, 64), (42, 35, 54), (51, 33.5, 37), (56.5, 31.5, 20), (58.5, 30.5, 7)], [3.4, 2.9, 2.5, 2.2, 1.8, .7], 8)
    rib1 = S.Tube([(21, 35, 67), (32, 35.4, 48), (37.5, 34.4, 24.5)], [1.9, 1.5, .8], 8)
    rib2 = S.Tube([(22, 35, 67), (41, 35.6, 46), (49.4, 33.6, 18)], [1.8, 1.4, .7], 8)
    Y = lambda P: 35.2 - .0018 * ((P[:, 0] - 30) ** 2) + .9 * np.sin((P[:, 0] - 20) * .42 + (68 - P[:, 2]) * -.12)
    poly2 = np.array([(20, 68), (31, 64), (42, 54), (51, 37), (56.5, 20), (58.3, 8), (49.4, 18), (37.5, 24.5), (22, 33), (18, 44)], float)
    dents = [((55.5, 6.5), 9.0), ((42.0, 15.0), 10.0), ((26.5, 21.0), 12.5)]

    def web(P):
        q = P[:, [0, 2]]
        d = np.full(len(q), 1e9, F)
        ins = np.zeros(len(q), bool)
        for a, b in zip(poly2, np.roll(poly2, -1, 0)):
            e = (b - a).astype(F)
            w = q - a.astype(F)
            t = np.clip(w @ e / (e @ e), 0, 1)
            d = np.minimum(d, np.sqrt(((w - t[:, None] * e) ** 2).sum(1)))
            c = (a[1] > q[:, 1]) != (b[1] > q[:, 1])
            ins ^= c & (q[:, 0] < (b[0] - a[0]) * (q[:, 1] - a[1]) / (b[1] - a[1] + 1e-9) + a[0])
        d = np.where(ins, -d, d)
        for (x, z), R in dents[1:]:
            d = np.maximum(d, R - np.sqrt((q[:, 0] - F(x)) ** 2 + (q[:, 1] - F(z)) ** 2))
        return np.maximum(d, np.abs(P[:, 1] - Y(P)) - 1.0)
    frame = S.U(lead, rib1, rib2, wing_root, S.ell((20, 34.6, 69.5), (4.4, 4.4, 5.2)), k=.8)
    body_keep = S.off(S.U(core, k=0), -.2)
    wl, wh = (6, 24, 0), (62, 42, 78)
    fr_m = S.carve(S.D(frame, S.off(S.I(parts, S.neg_(S.off(wing_root, .1))), .08), S.off(S.I(web, lambda P: 34.4 - P[:, 1] - 60), .08), S.sph((14, 32, 32), .1)), wl, wh)
    r.add("drake_wing", up(fr_m), JADE, down=(0, 1, 0), explode=(30, 34, 40), support="tree", note="The root goes into the socket in the back.")
    r.add("drake_wing_membrane", up(S.carve(S.D(web, parts, S.off(core, 1.2)), wl, wh)), GOLD, SILK, down=(0, 1, 0), explode=(40, 16, 44), support="tree", note="Print flat, glue into the frame. Translucent gold filament looks best.")

    # ------------------------------------------------------------ crystal
    gem = S.sub(crystal(), S.cylm((0, 0, 10), (0, 0, 1), 7.8, 9.0))
    d4 = S.loc4(con.dial)
    r.add("drake_crystal", S.place(d4, S.sub(gem, dial())), AMBER, "translucent PETG or PLA, gloss", explode=(-20, -70, 60), note="Print standing, 100 percent infill or 6 walls. Glue on the hub.")
    leds += [t[2] for t in ld]
    C.fit_core(r, con.lcd, con.dial, con.pause, con.tray, leds, dial(), BRONZE, "#a98d6d", rune=False, knob_mat=SILK,
               ex=dict(lcd=(0, -50, 0), clamp=(0, 0, -30), dial=(0, 0, -26), pause=(0, -50, 0), cap=(0, -72, 0), knob=(-20, -70, 40), tray=(0, 0, -44)))
    r.info.update(leds=leds, face=46, usb=con.tray, feet=[(-46, -36), (46, -36), (-46, 34), (46, 34)])
    return r
