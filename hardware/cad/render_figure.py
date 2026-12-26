#!/usr/bin/env python3
"""Pictures of the Nightveil desk figure: front, side, back and on a desk. Nothing in them is lit.

  python build.py --model nightveil_figure && python render_figure.py --dst FOLDER      (pip package bpy)
"""
import argparse
import math
import pickle
from pathlib import Path

import bpy
import mathutils
import numpy as np

import render as R

KEY = "nightveil_figure"
R.HERO[KEY] = (-14, 6)
R.CRISP[KEY] = 9


def figure(out, turn=0.0):
    d = pickle.load(open(out / KEY / "view.pkl", "rb"))
    m = mathutils.Matrix.Rotation(math.radians(turn), 4, "Z")
    for name, v, f, col, _, _, matname in d["view"]:
        o = R.add_mesh(name, v, f, R.material(name, col, **R.finish(name, col, matname)), sharp=9)
        o.matrix_world = m @ mathutils.Matrix.Translation((0, 0, R.FOOT))
    rubber = R.material("rubber", "#101012", 0.9)
    for x, y in d["feet"]:
        bpy.ops.mesh.primitive_cylinder_add(radius=4, depth=R.FOOT, location=m @ mathutils.Vector((x, y, R.FOOT / 2)))
        bpy.context.object.data.materials.append(rubber)


def label(path):
    from PIL import Image, ImageDraw, ImageFont
    im = Image.open(path).convert("RGB")
    d, k = ImageDraw.Draw(im, "RGBA"), im.width / 1600
    f = ImageFont.load_default(26 * k)
    x0, y0, x1, y1 = d.textbbox((im.width - 28 * k, im.height - 24 * k), "Computer render", font=f, anchor="rs")
    d.rounded_rectangle((x0 - 12 * k, y0 - 9 * k, x1 + 12 * k, y1 + 9 * k), 8 * k, fill=(20, 20, 24, 150))
    d.text((im.width - 28 * k, im.height - 24 * k), "Computer render", font=f, anchor="rs", fill="white")
    im.save(path)


def plain(out, path, yaw, el, res, samples):
    R.reset(samples)
    figure(out)
    R.sweep(R.BACK)
    bpy.data.objects["sweep"].rotation_euler = (0, 0, math.radians(yaw))
    R.world("#efeef2", 0.6)
    a = math.radians(yaw)
    k, s = np.array((math.sin(a), -math.cos(a), 0)), np.array((math.cos(a), math.sin(a), 0))
    R.light(tuple(k * 460 - s * 420 + (0, 0, 520)), (0, 0, 60), 3.6e6, 360, (1, 0.975, 0.95))
    R.light(tuple(k * 300 + s * 520 + (0, 0, 260)), (0, 0, 60), 0.8e6, 420, (0.93, 0.96, 1))
    lo, hi = R.bounds(KEY, out)
    c, e = (lo + hi) / 2, math.radians(el)
    p = c + 560 * np.array((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
    R.camera(tuple(p), tuple(c), 85)
    R.center(KEY, out, .84)
    R.shoot(path, res, res)


def wood():
    m = R.material("wood", "#9b6b43", 0.45)
    n, link = m.node_tree.nodes, m.node_tree.links.new
    t, mp, w, r = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeMapping"), n.new("ShaderNodeTexNoise"), n.new("ShaderNodeValToRGB")
    mp.inputs["Scale"].default_value = (.004, .09, .09)
    w.inputs["Scale"].default_value, w.inputs["Detail"].default_value, w.inputs["Distortion"].default_value = 1.0, 9, .6
    r.color_ramp.elements[0].position, r.color_ramp.elements[1].position = .32, .7
    r.color_ramp.elements[0].color, r.color_ramp.elements[1].color = R.rgb("#8a5a35"), R.rgb("#b98a5c")
    link(t.outputs["Object"], mp.inputs["Vector"])
    link(mp.outputs["Vector"], w.inputs["Vector"])
    link(w.outputs["Fac"], r.inputs["Fac"])
    link(r.outputs["Color"], n["Principled BSDF"].inputs["Base Color"])
    return m


def block(name, x0, x1, y0, y1, z0, z1, mat, bevel=2.0, turn=0.0):
    c = np.array(((x0 + x1) / 2, (y0 + y1) / 2, 0))
    o = R.add_mesh(name, *R.box_mesh(x0 - c[0], x1 - c[0], y0 - c[1], y1 - c[1], z0, z1), mat, smooth=False)
    o.location, o.rotation_euler = tuple(c), (0, 0, math.radians(turn))
    b = o.modifiers.new("b", "BEVEL")
    b.width, b.segments = bevel, 4
    return o


def mug(x, y, mat, inside):
    prof = [(0, 0), (36, 0), (39, 3), (39, 92), (37.6, 94), (36, 92), (36, 8), (0, 6)]
    n = 72
    v = [(x + r * math.cos(2 * math.pi * i / n), y + r * math.sin(2 * math.pi * i / n), z) for r, z in prof for i in range(n)]
    f = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(len(prof) - 1) for i in range(n)]
    R.add_mesh("mug", v, f, mat, sharp=50)
    bpy.ops.mesh.primitive_torus_add(location=(x + 44, y, 47), rotation=(math.pi / 2, 0, 0), major_radius=24, minor_radius=5, major_segments=64)
    bpy.context.object.data.materials.append(mat)
    bpy.context.object.data.shade_smooth()
    bpy.ops.mesh.primitive_cylinder_add(radius=36, depth=1, location=(x, y, 78), vertices=72)
    bpy.context.object.data.materials.append(inside)


def desk(out, path, w, h, samples):
    """A desk at true scale: mug 94 mm high, keyboard, closed notebook, a dark monitor behind."""
    s = R.reset(samples)
    figure(out, 8)
    block("desk", -900, 900, -500, 420, -30, 0, wood(), 3)
    R.add_mesh("wall", [(-2500, 900, -900), (2500, 900, -900), (2500, 900, 2000), (-2500, 900, 2000)], [(0, 1, 2, 3)], R.material("wall", "#c9c4be", .95), False)
    dark, grey = R.material("plastic", "#1b1c20", .45), R.material("alu", "#8d9096", .35, .8)
    block("monitor", -560, 60, 268, 292, 95, 455, dark, 4)
    block("glass", -550, 50, 266, 268.5, 105, 445, R.material("glass", "#07080b", .12), .3)
    block("stand", -285, -215, 285, 305, 0, 230, grey, 3)
    block("foot", -360, -140, 215, 345, 0, 8, grey, 3)
    block("keyboard", -420, -110, -125, 5, 0, 16, dark, 5, -3)
    cap = R.material("caps", "#3a3c43", .6)
    base = bpy.data.objects["keyboard"]
    for r in range(5):
        for c in range(15):
            q = block("cap", -148 + c * 19.8, -131.6 + c * 19.8, 34 - r * 19.8, 50.4 - r * 19.8, 16, 24, cap, 1.6)
            q.parent = base
    mug(205, 120, R.material("glaze", "#e9e4da", .25, coat=.4), R.material("coffee", "#23130b", .15))
    block("book", 135, 285, -150, 30, 0, 13, R.material("cover", "#2f4a43", .7), 2, -14)
    block("pages", 139, 284, -147, 27, 2, 11, R.material("paper", "#ece6d8", .9), .5, -14)
    R.world("#e8ecf4", .42)
    R.light((-900, -500, 900), (0, 0, 60), 1.35e7, 620, (1, .965, .91))
    R.light((800, -700, 600), (0, 0, 60), 2.6e6, 700, (.92, .95, 1))
    R.light((300, 600, 700), (0, 0, 90), 2.2e6, 260, (1, .98, .95))
    R.camera((110, -760, 235), (14, 0, 78), 76)
    d = s.camera.data
    d.dof.use_dof, d.dof.focus_distance, d.dof.aperture_fstop = True, 745, .009
    R.shoot(path, w, h)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    ap.add_argument("--dst", type=Path, required=True)
    ap.add_argument("--res", type=int, default=1600)
    ap.add_argument("--samples", type=int, default=96)
    ap.add_argument("--only", default="front,side,back,desk")
    a = ap.parse_args()
    a.dst.mkdir(parents=True, exist_ok=True)
    for v in a.only.split(","):
        p = a.dst / f"nightveil-figure-{v}.png"
        if v == "desk":
            desk(a.out, p, a.res, a.res * 4 // 5, a.samples)
        else:
            plain(a.out, p, *dict(front=(-12, 6), side=(68, 7), back=(160, 12))[v], a.res, a.samples)
        label(p)
