"""Keycap Cat: a sleepy robot cat loafing on a miniature keyboard."""
from ..common import *
from ..console import Console, DECK_Z as D
from ..geo import *

CREAM, MINT, LILAC, LAV, PINK, INK = "#efe3cf", "#8fcfb0", "#c9a7ee", "#a58be0", "#f2a3b3", "#1b1d22"


def build():
    r = Robot("keycap_cat", "Keycap Cat")
    con = Console(half=52, corner=7, dial_xy=(33.8, -4), tray_x=-4)
    # ---- keyboard base
    tl = [con.deck_led(-41, 17), con.deck_led(-35.5, 1.5)]
    screws = [(-20, 30), (12, 30)]
    wires = cyl((-5, 26, D - 5), (0, 0, 1), 7, 12)
    keys = [(-37.5 + 0, -13.6), (-19.5, -13.6), (-1.5, -13.6)]
    key = lambda x, y, g=0.0: hull([(x + sx * 7.8, y + sy * 6.6, D - 1.2) for sx in (-1, 1) for sy in (-1, 1)] +
                                   [(x + sx * 7.8, y + sy * 6.6, D + 1.4) for sx in (-1, 1) for sy in (-1, 1)] +
                                   [(x + sx * 5.6, y + 0.5 + sy * 4.8, D + 6.5) for sx in (-1, 1) for sy in (-1, 1)], g)
    base = con.body(adds=[t[0] for t in tl], cuts=[c for t in tl for c in t[1]] + [wires] + [key(*k, 0.2) for k in keys] +
                    [cyl((x, y, D - 9), (0, 0, 1), M3_CLR / 2, 12) for x, y in screws])
    r.add("cat_keyboard_base", base, CREAM, down=(0, 0, -1), note="Print standing. The slope and the window print without support.")
    r.add("cat_service_cover", con.cover(), MINT, explode=(0, 0, -62), note="Print flat.")
    for (x, y), n, col in zip(keys, ("mint", "pink", "lavender"), (MINT, PINK, LAV)):
        r.add(f"cat_dummy_key_{n}", key(x, y), col, explode=(0, -34, 26), note="Print flat, glue into its pocket.")

    # ---- body
    def torso(g=0.0):
        return fuse(ell((-7, 25.5, D + 13), (35, 19.5, 24), g), ell((-25, 24, D + 11), (22, 21, 19), g))
    clip = box(-60, 60, -60, 60, D, 200)
    paw_r = lambda g=0.0: fuse(ell((28.5, 20, D + 7), (9, 8.6, 7.4), g), ell((18, 23, D + 9), (14, 9, 9), g))
    paw_l = lambda g=0.0: fuse(ell((6, 4.5, D + 5.6), (8.5, 8.5, 6.2), g), ell((3, 12, D + 7), (9, 9, 8), g))
    body = common(torso(), clip)
    cav = common(torso(-WALL), box(-60, 60, -60, 60, D - 1, 200))
    body = cut(body, cav)
    body = fuse(body, *[common(cyl((x, y, D), (0, 0, 1), 4.2, 11), torso(-0.6)) for x, y in screws])
    body = cut(body, *[cyl((x, y, D - 1), (0, 0, 1), M3_TAP / 2, 10) for x, y in screws])
    # flank panel lines and a cream hip patch
    hip = lambda g=0.0: common(cut(ell((-25, 24, D + 11), (22, 21, 19), 0.7 + g), ell((-25, 24, D + 11), (22, 21, 19), -1.3 - g)),
                               hull([(-29 + (11.2 + g) * math.cos(a), y, D + 13 + (11.2 + g) * math.sin(a)) for y in (-26, 14) for a in np.radians(np.arange(15, 375, 30))]))
    hip_ok = hip()
    neck = cyl((-3, 20, D + 20), (0, 0, 1), 7, 30)

    # ---- head
    hc, hr = np.array((-3, 9.5, D + 44)), (28.5, 22.5, 21)
    head = lambda g=0.0: ell(hc, hr, g)
    zs = D + 34.5
    visor_area = lambda g=0.0: hull([(hc[0] + (21 + g) * math.cos(a), y, D + 45.5 + (9.6 + g) * math.sin(a)) for y in (-40, 4) for a in np.radians(np.arange(9, 369, 18))])
    visor = solid_only(common(cut(head(0.0), head(-2.0)), visor_area()))
    eyes = []
    leds = []
    for sx in (-1, 1):
        ex, ez = hc[0] + sx * 10.2, D + 44.0
        arch = lambda g=0.0, ex=ex, ez=ez: cut(common(cyl((ex, 30, ez), (0, -1, 0), 6.0 + g, 60), box(ex - 9, ex + 9, -60, 60, ez - g, ez + 9)), cyl((ex, 31, ez), (0, -1, 0), 3.4 - g, 62))
        eyes.append(arch)
        yy = hc[1] - hr[1] * math.sqrt(1 - (10.2 / hr[0]) ** 2) + 4.6
        leds.append(((ex, yy + 1.6, D + 46.0), (0, 1, 0)))
    ears = lambda g=0.0: [hull([(hc[0] + sx * 25.5, 12, D + 52), (hc[0] + sx * 7.5, 12, D + 61), (hc[0] + sx * 25, 20, D + 52), (hc[0] + sx * 9, 20, D + 60),
                                (hc[0] + sx * 23.6, 13.5, D + 80), (hc[0] + sx * 21.4, 13.5, D + 80), (hc[0] + sx * 22.6, 16, D + 79.5)], g) for sx in (-1, 1)]
    inner_ear = lambda sx, g=0.0: hull([(hc[0] + sx * 23.6, 10.6, D + 57), (hc[0] + sx * 12.0, 10.6, D + 62.5), (hc[0] + sx * 22.4, 11.9, D + 74.5),
                                        (hc[0] + sx * 23.6, 13.6, D + 57), (hc[0] + sx * 12.0, 13.6, D + 62.5), (hc[0] + sx * 22.4, 14.2, D + 74.5)], g)
    top = fuse(head(), *ears())
    top = cut(top, head(-WALL - 0.4), box(-60, 60, -60, 60, 0, zs))
    # shelf that holds the two LEDs behind the visor
    shelf = common(box(hc[0] - 20, hc[0] + 20, -12, leds[0][0][1] + 3.0, D + 36.8, D + 54), head(-1.0))
    top = fuse(top, shelf)
    top = cut(top, visor_area(0.2) .intersect(cut(head(3), head(-2.2))), *[led_pocket(p, d, 12) for p, d in leds], torso(0.15),
              *[cyl((p[0], p[1] + 0.1, p[2]), (0, -1, 0), 6.2, 9) for p, d in leds], *[inner_ear(s, 0.2) for s in (-1, 1)])
    r_top = solid_only(top)
    vis = cut(visor, *[e(0.12) for e in eyes])
    mouth = [cut(common(cyl((hc[0] + sx * 1.8, 0, D + 40.6), (0, -1, 0), 1.9, 60), box(-60, 60, -60, 60, 0, D + 40.8)), cyl((hc[0] + sx * 1.8, 1, D + 40.6), (0, -1, 0), 1.0, 62)) for sx in (-1, 1)]
    vis = cut(vis, *[common(m, cut(head(1), head(-0.7))) for m in mouth])
    low = cut(common(head(), box(-60, 60, -60, 60, 0, zs)), head(-WALL - 0.4), torso(0.15), clip.translate(V(0, 0, 200)))
    whisk = [box(hc[0] + sx * 17 - 6.5, hc[0] + sx * 17 + 6.5, -30, 6, -0.6, 0.6).rotate(V(hc[0] + sx * 17, 0, 0), V(hc[0] + sx * 17, 1, 0), sx * a).translate(V(0, 0, z)) for sx in (-1, 1) for z, a in ((D + 32, -6), (D + 28.6, 8))]
    low = cut(low, common(fuse(*whisk), cut(head(2), head(-0.9))))
    body = cut(body, neck, paw_r(0.15), paw_l(0.15), *[hip(0.12)])
    r.add("cat_body", solid_only(body), MINT, explode=(0, 30, 40), note="Print standing, open side down. The inside is a dome.")
    r.add("cat_hip_patch", solid_only(hip_ok), CREAM, explode=(-26, -46, 44), support="brim", note="Accent panel, print standing on its flat lower edge.")
    r.add("cat_head_top", r_top, MINT, explode=(0, 10, 104), note="Print standing on the seam, ears up.")
    r.add("cat_head_bottom", solid_only(low), CREAM, down=(0, 0, 1), explode=(0, -4, 72), note="Print upside down on the seam.")
    r.add("cat_visor", solid_only(vis), INK, explode=(0, -48, 104), support="brim", note="Print standing on its flat lower edge.")
    ed = [solid_only(common(cut(head(0.35), head(-2.0)), e())) for e in eyes]
    for e, n in zip(ed, ("left", "right")):
        r.add(f"cat_eye_{n}", e, "#58f0a8", material="translucent PETG or PLA", down=(0, 1, 0), explode=(0, -68, 104), note="Press in from the front.")
    for sx, n in ((-1, "left"), (1, "right")):
        r.add(f"cat_inner_ear_{n}", inner_ear(sx), PINK, down=(0, 1, 0), explode=(sx * 8, -26, 112), note="Print flat, glue in.")
    r.add("cat_paw_right", solid_only(cut(common(paw_r(), clip), *[box(x - .4, x + .4, -20, 14.5, D + 6, D + 20) for x in (26.4, 30.6)])), CREAM, explode=(30, -4, 46), note="Print flat side down. Rests just behind the dial and never touches it.")
    r.add("cat_paw_left", solid_only(cut(common(paw_l(), clip), paw_r(0.2), *[box(x - .4, x + .4, -20, 0.5, D + 4, D + 20) for x in (3.8, 8.2)])), CREAM, explode=(0, -34, 46), note="Print flat side down.")
    # ---- tail: a solid light pipe that sits over two LEDs
    path = cq.Workplane("XY", origin=(0, 0, D + 4.2)).spline([(-24, 40.5), (-38, 36.5), (-43.5, 24), (-41.5, 9), (-33.5, 0.2), (-22, 2.4)])
    t = cq.Workplane(cq.Plane(origin=V(-24, 40.5, D + 4.2), xDir=V(0, 0, 1), normal=path.val().tangentAt(0))).circle(6.0).sweep(path).val()
    tail = fuse(t, cq.Solid.makeSphere(6.0, V(0, 0, 0), V(0, 0, 1), -90, 90, 360).translate(V(-22, 2.4, D + 4.2)))
    tail = common(cut(tail, torso(0.3), paw_l(0.3), hip(0.3)), box(-51, 60, -60, 45.8, D, 200))
    tail = solid_only(tail)
    r.add("cat_tail", tail, LILAC, material="translucent PETG or PLA, 100 % infill", explode=(-34, -10, 30), note="Print flat side down. Light pipe for the two status LEDs.")
    leds = leds + [tl[0][2], tl[1][2]]
    fit_core(r, con.lcd, con.dial, con.pause, con.tray, leds, knob(13.6, 15.5, 30, 1.0, 1.6, 1.1), LAV, CREAM,
             ex=dict(lcd=(0, -34, 0), clamp=(0, -14, -24), dial=(0, 0, -14), pause=(0, -30, 0), cap=(0, -46, 0), knob=(24, 0, 34), tray=(0, 0, -40),
                     led0=(0, -28, 104), led1=(0, -28, 104), led2=(0, 0, -12), led3=(0, 0, -12)))
    r.info.update(leds=leds, face=35, usb=con.tray)
    return r
