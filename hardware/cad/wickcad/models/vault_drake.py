"""Vault Drake: a jade dragon that guards a glowing amber crystal."""
from ..common import *
from ..console import Console, DECK_Z as D
from ..geo import *

JADE, BRONZE, BRASS, STONE, AMBER = "#1f7a55", "#a9743a", "#c89b4a", "#4b4a52", "#ffab2e"
DX, DY = 0.0, 1.0


def mir(pts, s):
    return [(s * x, y, z) for x, y, z in pts]


def build():
    r = Robot("vault_drake", "Vault Drake")
    con = Console(half=52, corner=9.5, deck_in=4, dial_xy=(DX, DY), tray_x=-4, lcd_x=-14, pause_x=28.5)
    ld = [con.deck_led(DX - 14.4, DY), con.deck_led(DX + 14.4, DY)]
    screws = [(-13, 37), (13, 37)]
    wires = cyl((0, 37, D - 5), (0, 0, 1), 6, 10)
    base = con.body(adds=[t[0] for t in ld], cuts=[c for t in ld for c in t[1]] + [wires, dial_room(con.dial, (0, -1))] +
                    [cyl((x, y, D - 9), (0, 0, 1), M3_CLR / 2, 12) for x, y in screws])
    r.add("drake_plinth", base, STONE, note="Print standing. The slope and the window print without support.")
    r.add("drake_service_cover", con.cover(), STONE, explode=(0, 0, -62), note="Print flat.")

    # ---- body: seated behind the crystal
    prof = [((0, 36.2, D), 25, 11.8), ((0, 36.2, D + 16), 23, 11.5), ((0, 35.5, D + 31), 18.5, 11), ((0, 34.5, D + 41), 13.5, 10), ((0, 31, D + 52), 11.5, 9.5)]
    sect = lambda c, a, b, n=10: [(c[0] + a * math.cos(t), c[1] + b * math.sin(t), c[2]) for t in np.radians(18 + 36 * np.arange(n))]
    segs = [sect(*p) for p in prof]
    trunk = fuse(*[hull(segs[i] + segs[i + 1]) for i in range(len(segs) - 1)])
    spikes = [hull([(-1.6, y, z), (1.6, y, z), (0, y + 1, z + 9), (0, y + 6.5, z + 9.5), (0, y - 3, z + 5)]) for y, z in ((44.0, D + 20), (43.2, D + 31), (41, D + 41))]
    chan = fuse(cyl((0, 37, D - 1), (0, 0, 1), 5.0, 38), limb((0, 37, D + 34), 5.0, (0, 30, D + 58), 5.0))
    scale = lambda i, g=0.0: hull([(sx * w, y, z) for sx in (-1, 1) for w, y, z in (
        (13.5 - 1.6 * i, 25.4 + .25 * i, D + 1.0 + 8.4 * i), (12.5 - 1.6 * i, 22.6 + .32 * i, D + 1.6 + 8.4 * i), (10.6 - 1.6 * i, 23.0 + .42 * i, D + 8.8 + 8.4 * i), (11.6 - 1.6 * i, 26.6 + .42 * i, D + 9.2 + 8.4 * i))], g)
    collar_keep = cyl((DX, DY, D - 1), (0, 0, 1), 22.6, 80)

    # ---- head
    hz = D + 60.0
    skull = [(sx * x, y, z) for sx in (-1, 1) for x, y, z in ((12, 9, hz - 8), (18.4, 13, hz - 4), (18.6, 13, hz + 6), (11, 9.5, hz + 10.5), (17, 32, hz - 6), (17, 33, hz + 5), (9, 36, hz + 9), (9, 34, hz - 9), (9, 20, hz + 13))]
    snout = [(sx * x, y, z) for sx in (-1, 1) for x, y, z in ((10, 12, hz - 8), (10.0, 12, hz + 4), (6.8, -7, hz - 8), (8.0, -7, hz - 2.5), (5, -8.5, hz - 4), (5.2, -4, hz + 0.6), (9, 0, hz - 7))]
    jaw = [(sx * x, y, z) for sx in (-1, 1) for x, y, z in ((8.5, 14, hz - 11.5), (9, 14, hz - 7), (5.4, -4.5, hz - 10.6), (6, -4.5, hz - 7.5))]
    nostr = [cyl((sx * 3.4, -5.0, hz + 1.5), (0, 0.4, -1), 1.0, 3.2) for sx in (-1, 1)]
    frill = [hull(mir([(16, 24, hz - 5), (16, 30, hz + 3), (16, 24, hz + 3), (13, 28, hz - 3), (29, 37, hz + 6 - 8 * k), (27, 38, hz + 4 - 8 * k)], s)) for s in (-1, 1) for k in (0, 1)]
    brow = [hull(mir([(4.5, 6.5, hz + 8.0), (18.8, 10.0, hz + 11.6), (19.6, 18, hz + 11.2), (5, 16, hz + 13.2), (18.6, 13, hz + 6.6), (6.0, 9.6, hz + 5.2)], s)) for s in (-1, 1)]
    crest = [hull([(-1.5, y, hz + 9), (1.5, y, hz + 9), (-1.5, y + 9, hz + 7), (1.5, y + 9, hz + 7), (0, y + 11, hz + 19)]) for y in (17, 26)]
    head = fuse(hull(skull), hull(snout), hull(jaw), *frill, *brow, *crest)
    eyes, leds = [], []
    for s in (-1, 1):
        d = np.array((-s * 0.30, 0.95, 0.10)); d /= np.linalg.norm(d)
        c = np.array((s * 11.65, 8.4, hz + 1.4))
        eyes.append((c, d))
        leds.append((tuple(c + d * 3.6), tuple(d)))
        head = cut(head, cyl(c - d * 7, d, 6.9, 10.4), led_pocket(c + d * 3.3, d, 3.2), limb(c + d * 5, 2.6, (0, 27, hz - 2), 3.2))
    head = cut(head, limb((0, 30, D + 46), 4.8, (0, 25, hz), 4.8), *nostr, hull(segs[4] + segs[3], 0.15))
    horn_path = [(9, 21, hz + 9), (13, 27, hz + 15), (17, 33, hz + 18), (19.5, 37, hz + 25)]
    horns = lambda s, g=0.0: chain(mir(horn_path, s), [4.4, 3.9, 2.9, 0.9], 8, g)
    head = cut(head, *[horns(s, 0.15) for s in (-1, 1)])

    # ---- arms: claws stand beside the collar and leave its front free
    arms = []
    for s in (-1, 1):
        path = mir([(17, 33, D + 31), (32, 26, D + 21), (31, 14, D + 9)], s)
        a = [chain(path, [8.0, 6.8, 5.2], 8), hull(ring(path[2], (0, -1, 0), 6.0, 8) + [(s * x, 5, z) for x in (25.5, 34) for z in (D, D + 8)] + [(s * x, 18, D) for x in (26, 35)])]
        for ang, zt in ((8, D + 21), (24, D + 22), (40, D + 21)):
            u = np.radians(ang)
            bx, by = s * 26.5 * math.cos(u), DY + 26.5 * math.sin(u) * 0.9
            a.append(chain([(bx, by, D + 4), (bx * 0.985, by, D + 14), (s * 22.4 * math.cos(u), DY + 22.4 * math.sin(u), zt)], [2.9, 2.4, 0.8], 6))
        arms.append(a)
    legs = [chain(mir([(22, 38, D + 11), (36, 26, D + 9), (37, 12, D + 4)], s), [12, 9.5, 5.5], 8) for s in (-1,)]
    body = fuse(trunk, *spikes, *[x for a in arms for x in a], *legs)
    body = common(body, box(-51, 51, -60, 48.0, D, 200))
    body = cut(body, chan, *[scale(i, 0.15) for i in range(4)], collar_keep,
               *[cyl((x, y, D - 1), (0, 0, 1), M3_TAP / 2, 11) for x, y in screws])

    # ---- wings: flat prints, folded against the back
    wing_o = [(8, D + 41), (30, D + 62), (50.5, D + 57), (51.5, D + 36), (47, D + 14), (34, D + 3), (12, D + 7)]
    y0, y1 = 45.2, 48.6
    def wing(s, g=0.0):
        return hull([(s * x, y, z) for x, z in wing_o for y in (y0, y1)], g)
    fingers = lambda s: [limb((s * 12, y0 + .4, D + 38), 2.6, (s * x, y0 + .4, z), 1.5, 6) for x, z in ((49.5, D + 55), (50, D + 35), (45, D + 14.5), (32, D + 5))]
    def notch(s):
        n = []
        for (x, z), rr in (((55.6, D + 46), 8.5), ((54, D + 23.5), 8.5), ((42.5, D + 5), 7.0)):
            n.append(cyl((s * x, 40, z), (0, 1, 0), rr, 20))
        return n
    wings = []
    back_flat = box(-60, 60, y0 - 1.15, 80, D - 5, 200)
    for s in (-1, 1):
        w = fuse(cut(wing(s), *notch(s)), *fingers(s))
        w = common(w, box(-60, 60, y0 - 2.2, y1, D + 0.3, 200))
        web = []
        for a, b in (((49.5, D + 55), (50, D + 35)), ((50, D + 35), (45, D + 14.5)), ((45, D + 14.5), (32, D + 5))):
            c = np.array((12, D + 38)); a, b = np.array(a), np.array(b)
            tri = [c + (a - c) * .42 + (b - a) * .14, c + (b - c) * .42 + (a - b) * .14, c + (b - c) * .80 + (a - b) * .16, c + (a - c) * .80 + (b - a) * .16]
            web.append(tri)
        wings.append((s, w, web))
    pegs = lambda s, g=0.0: cyl((s * 14, y0 + 0.5, D + 30), (0, -1, 0), 2.0 + g, 5.5 + g)
    body = cut(body, back_flat, *[pegs(s, 0.15) for s in (-1, 1)], *[limb((s * 12, y0 + .4, D + 38), 2.85, (s * 49.5, y0 + .4, D + 55), 1.75, 6) for s in (-1, 1)],
               *[f for s in (-1, 1) for f in [limb((s * 12, y0 + .4, D + 38), 2.85, (s * x, y0 + .4, z), 1.75, 6) for x, z in ((50, D + 35), (45, D + 14.5), (32, D + 5))]])
    tail_path = [(20, 38, D + 8), (36, 33, D + 7.5), (44.5, 19, D + 6), (43.5, 2, D + 4.8), (35, -11.5, D + 3.6), (24.5, -16.6, D + 2.6)]
    tail = fuse(chain(tail_path, [9, 8.2, 6.6, 5.2, 3.9, 2.2], 8),
                hull([(26.5, -15.5, D), (24, -20.0, D), (14.5, -20.2, D), (22, -23.0 + 2, D), (26, -15.5, D + 3), (23.5, -18.5, D + 4)]),
                *[hull([(x - 1.2, y, z), (x + 1.2, y, z), (x, y - 1.4, z), (x, y + 1.4, z), (x + dx, y + dy, z + 5.4)]) for x, y, z, dx, dy in ((37, 32, D + 13.5, 2, 1), (45, 18.5, D + 11, 1.5, -1), (43.5, 2.5, D + 8.6, 0, -2))])
    tail = common(tail, box(-60, 51, -60, 44.8, D, 200))
    tail = cut(tail, trunk, collar_keep, back_flat)
    body = cut(body, *[cut(chain(tail_path, [9.2, 8.4, 6.8, 5.4, 4.1, 2.4], 8), trunk)])
    r.add("drake_body", solid_only(body), JADE, explode=(0, 26, 40), note="Print standing. The wire channel in the back is vertical.")
    r.add("drake_head", solid_only(head), JADE, explode=(0, 10, 92), down=(0, 0, -1), note="Print standing, 0.12 mm layers look best here.")
    for s, n in ((-1, "left"), (1, "right")):
        r.add(f"drake_horn_{n}", cut(horns(s), box(-60, 60, -60, 60, 0, hz + 8.5)), BRONZE, explode=(s * 12, 16, 116), support="brim", note="Print standing on the root.")
    for i in range(4):
        r.add(f"drake_belly_scale_{i + 1}", cut(scale(i), chan), BRASS, down=(0, 1, 0), explode=(0, -36, 56), note="Print flat, glue in from the bottom up.")
    for (c, d), n in zip(eyes, ("left", "right")):
        w1, w2 = np.cross(d, (0, 0, 1)), None
        w1 = w1 / np.linalg.norm(w1)
        w2 = np.cross(w1, d)
        out = 1 if n == "right" else -1
        out = out if w1[0] * out > 0 else -out
        eye_o = lambda q, z: c + d * z + w1 * out * q[0] + w2 * q[1]
        lid_poly = [(-5.4, -1.2), (-1.5, -4.3), (3.0, -3.6), (5.2, 1.8), (5.0, 3.0), (0.5, 1.9)]
        lidp = cut(hull(ring(c + d * 0.9, d, 6.7, 24) + ring(c - d * 1.2, d, 6.0, 24)), hull([eye_o(q, z) for q in lid_poly for z in (-3, 2)]))
        e = cyl(c + d * 1.1, d, 6.7, 2.1)
        r.add(f"drake_eyelid_{n}", solid_only(lidp), JADE, down=tuple(d), explode=(0, -56, 92), note="Print flat. Gives the eye its scowl.")
        r.add(f"drake_eye_{n}", e, AMBER, material="translucent PETG or PLA", down=tuple(d), explode=(0, -40, 92), note="Draw the slit with a black marker. Sits between LED and eyelid.")
    for s, w, web in wings:
        n = "left" if s < 0 else "right"
        pan = [hull([(s * x, y, z) for x, z in t for y in (y0 - 1.0, y0 + 1.2)]) for t in web]
        gr = [hull([(s * x, y, z) for x, z in t for y in (y0 - 2.0, y0 + 1.2)], 0.15) for t in web]
        w = fuse(cut(w, *gr), common(pegs(s), box(-60, 60, 0, y0 + 0.4, 0, 200)))
        r.add(f"drake_wing_{n}", solid_only(w), JADE, down=(0, 1, 0), explode=(s * 26, 62, 46), note="Print flat on the outside. A pin and glue hold it to the back.")
        for i, p in enumerate(pan):
            r.add(f"drake_membrane_{n}_{i + 1}", p, BRASS, down=(0, 1, 0), explode=(s * 34, 36, 50), note="Print flat, accent panel.")
    r.add("drake_tail", solid_only(tail), JADE, explode=(34, -10, 34), note="Print flat side down.")

    # ---- collar and crystal turn together
    k = lambda *a, **q: cyl(*a, **q)
    c0 = cut(cyl((0, 0, KNOB_GAP), (0, 0, 1), 21, 14), cyl((0, 0, 0), (0, 0, 1), 17.2, 20))
    c0 = cut(c0, *[cyl((22.3 * math.cos(a), 22.3 * math.sin(a), KNOB_GAP + 1.8), (0, 0, 1), 2.0, 10.2) for a in np.radians(np.arange(0, 360, 12))])
    hub = cut(cyl((0, 0, KNOB_GAP), (0, 0, 1), 9.0, 12.4), shaft_bore())
    spokes = [box(8, 18, -1.8, 1.8, KNOB_GAP, KNOB_GAP + 5).rotate(V(0, 0, 0), V(0, 0, 1), a) for a in (45, 135, 225, 315)]
    lugs = [box(16.0, 17.8, -2, 2, KNOB_GAP + 3, KNOB_GAP + 7).rotate(V(0, 0, 0), V(0, 0, 1), a) for a in (45, 135, 225, 315)]
    collar = solid_only(fuse(c0, hub, *spokes, *lugs))
    lv = [(8.4, 17.0, 10, 0), (15.6, 17.0, 10, 0), (22, 19.6, 9, 18), (30, 16.0, 8, 0), (39.5, 7.0, 6, 25)]
    ring_pts = lambda sel: [(q * math.cos(t), q * math.sin(t), z) for z, q, n, o in sel for t in np.radians(o + 360 / n * np.arange(n))]
    gem = fuse(hull(ring_pts(lv[1:]) + [(2.0, -1.5, 42), (-1.5, 1.8, 41.6), (-1, -2, 41.8)]), cyl((0, 0, 8.4), (0, 0, 1), 16.9, 7.4))
    gem = cut(gem, cyl((0, 0, 0), (0, 0, 1), 9.3, 14.4), cone((0, 0, 14.4), (0, 0, 1), 9.3, 1.0, 8.3),
              *[box(15.6, 19, -2.2, 2.2, 0, 8.8).rotate(V(0, 0, 0), V(0, 0, 1), a) for a in (45, 135, 225, 315)])
    r.add("drake_crystal", solid_only(gem.moved(con.dial)), AMBER, material="translucent PETG, 10 % infill", explode=(0, -40, 74), note="Swappable. Lifts out of the collar upwards. Print point up.")
    leds = leds + [ld[0][2], ld[1][2]]
    fit_core(r, con.lcd, con.dial, con.pause, con.tray, leds, collar, BRONZE, "#cbb894", rune=True,
             ex=dict(lcd=(0, -34, 0), clamp=(0, -14, -24), dial=(0, 0, -14), pause=(0, -30, 0), cap=(0, -46, 0), knob=(0, -40, 44), tray=(0, 0, -40),
                     led0=(0, -22, 92), led1=(0, -22, 92), led2=(0, 0, -12), led3=(0, 0, -12)))
    r.info.update(leds=leds, face=35, usb=con.tray)
    return r
