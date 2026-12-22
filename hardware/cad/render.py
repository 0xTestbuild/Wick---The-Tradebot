#!/usr/bin/env python3
"""Render the exported robots with Blender (pip package bpy), from the same meshes as the STL files.

  python build.py && python render.py --model raster
  python render.py --lineup

The screens are the real 320 x 170 pixel pictures of the firmware emulator,
put into screens/<model>.png. They show the fictional $10.00 paper trade.
"""
import argparse
import math
import pickle
import sys
from pathlib import Path

import bpy
import mathutils
import numpy as np

HERE = Path(__file__).parent
MODELS = ["shiftforge", "nightveil", "tux_terminal", "raster", "keycap_cat", "vault_drake"]
GLOW = dict(shiftforge="#20e0ff", nightveil="#9a45ff", tux_terminal="#5dffc8", raster="#ff8a00", keycap_cat="#a86bff", vault_drake="#ff7400")
EYE = dict(tux_terminal="#fff4dd", keycap_cat="#30ff90")
FOOT = 3.0


def rgb(h, k=1.0):
    return tuple(min(1.0, ((int(h[i:i + 2], 16) / 255) ** 2.2) * k) for i in (1, 3, 5)) + (1.0,)


def reset(samples):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.engine = "CYCLES"
    s.cycles.samples = samples
    s.cycles.use_denoising = True
    s.cycles.max_bounces = 5
    s.cycles.use_adaptive_sampling = True
    s.cycles.adaptive_threshold = 0.05
    s.view_settings.view_transform = "Khronos PBR Neutral"
    s.world = bpy.data.worlds.new("w")
    s.world.use_nodes = True
    return s


def material(name, color, rough=0.62, metal=0.0, grain=0.0, coat=0.0, clear=False, glow=None, power=0.0, leds=(), reach=14.0, base=0.12):
    """Print material. grain = fine matte texture in mm; clear = translucent filament.

    A lit part is brightest at its LEDs and fades with the distance to them.
    """
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, link = m.node_tree.nodes, m.node_tree.links.new
    b = n.get("Principled BSDF")
    b.inputs["Base Color"].default_value = rgb(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = 0.12
    if clear:
        b.inputs["Subsurface Weight"].default_value = 0.6
        b.inputs["Subsurface Radius"].default_value = (6, 6, 6)
        b.inputs["Subsurface Scale"].default_value = 1.0
        b.inputs["Transmission Weight"].default_value = 0.35
    if grain:
        t = n.new("ShaderNodeTexCoord")
        w = n.new("ShaderNodeTexNoise")
        w.inputs["Scale"].default_value = 1.5
        w.inputs["Detail"].default_value = 3
        p = n.new("ShaderNodeBump")
        p.inputs["Strength"].default_value = 0.55
        p.inputs["Distance"].default_value = grain
        link(t.outputs["Object"], w.inputs["Vector"])
        link(w.outputs["Fac"], p.inputs["Height"])
        link(p.outputs["Normal"], b.inputs["Normal"])
    if glow and power:
        b.inputs["Emission Color"].default_value = rgb(glow)
        g = n.new("ShaderNodeNewGeometry")
        total = None
        for q in leds:
            d = n.new("ShaderNodeVectorMath")
            d.operation = "DISTANCE"
            link(g.outputs["Position"], d.inputs[0])
            d.inputs[1].default_value = q
            e = n.new("ShaderNodeMath")
            e.operation = "MULTIPLY_ADD"
            link(d.outputs["Value"], e.inputs[0])
            e.inputs[1].default_value, e.inputs[2].default_value = -1 / reach, 0
            x = n.new("ShaderNodeMath")
            x.operation = "EXPONENT"
            link(e.outputs[0], x.inputs[0])
            if total:
                a = n.new("ShaderNodeMath")
                a.operation = "ADD"
                link(total, a.inputs[0])
                link(x.outputs[0], a.inputs[1])
                total = a.outputs[0]
            else:
                total = x.outputs[0]
        if total:
            k = n.new("ShaderNodeMath")
            k.operation = "MULTIPLY_ADD"
            link(total, k.inputs[0])
            k.inputs[1].default_value, k.inputs[2].default_value = power, power * base
            link(k.outputs[0], b.inputs["Emission Strength"])
        else:
            b.inputs["Emission Strength"].default_value = power
    return m


CRISP = dict(shiftforge=7, nightveil=9)      # degrees; hard surface robots keep every facet


def add_mesh(name, v, f, mat, smooth=True, sharp=24):
    me = bpy.data.meshes.new(name)
    me.from_pydata(np.asarray(v).tolist(), [], np.asarray(f).tolist())
    if smooth:
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(sharp))
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def box_mesh(x0, x1, y0, y1, z0, z1, t=0.0):
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0 + t, y0 + t, z1), (x1 - t, y0 + t, z1), (x1 - t, y1 - t, z1), (x0 + t, y1 - t, z1)]
    return v, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def put(o, m, off=(0, 0, 0)):
    o.matrix_world = mathutils.Matrix.Translation(off) @ mathutils.Matrix(np.asarray(m).tolist())


# lit parts: glow colour, strength, reach in mm, even share; which LEDs feed them
LIT = dict(
    tux_ice_floe=("#22ffae", 0.42, 14, 0.05, (2, 3)),
    nightveil_eyes=("#a050ff", 2.6, 9, 0.5, (0, 1)), nightveil_scarf_light=("#d050ff", 2.4, 16, 0.5, (2, 3)),
    shiftforge_eye_bar=("#1fe0f0", 1.6, 9, 0.6, (0, 1)), shiftforge_lamp_left=("#1fe0f0", 1.6, 9, 0.5, (2,)), shiftforge_lamp_right=("#1fe0f0", 1.6, 9, 0.5, (3,)),
    drake_eye_left=("#ff9d08", 0.45, 9, 0.2, (0,)), drake_eye_right=("#ff9d08", 0.45, 9, 0.2, (1,)), drake_crystal=("#ff9c00", 2.9, 9.0, 0.006, (2, 3)),
    cat_tail=("#a45cff", 0.6, 16, 0.1, (2, 3)), cat_face_light=("#2dff86", 1.1, 14, 0.6, (0, 1)),
    raster_slot_diffuser=("#ffb000", 0.8, 30, 0.1, (0, 1)), tux_eye_left=("#fff6e6", 0.35, 14, 0.4, (0,)), tux_eye_right=("#fff6e6", 0.35, 14, 0.4, (1,)),
)


def finish(name, color, matname):
    """How a filament looks: matte, silk (metallic sheen), gloss or soft touch."""
    if "silk" in matname:
        return dict(rough=0.36, metal=0.75, grain=0.03)
    if "gloss" in matname:
        return dict(rough=0.3 if ("frame" in name or name == "raster_glass") else 0.12, coat=0.4)
    if "stone" in matname:
        return dict(rough=0.78, grain=0.22)
    if name in ("tux_body", "tux_belly", "tux_belly_low", "tux_belly_side_left", "tux_belly_side_right", "tux_foot_left", "tux_foot_right"):
        return dict(rough=0.6, grain=0.16)          # fuzzy skin
    if "dial_knob" in name:
        return dict(rough=0.34, metal=0.55, grain=0.02)
    if "dial" in name or "key" in name or "cap" in name:
        return dict(rough=0.5, grain=0.02)
    return dict(rough=0.62, grain=0.06)


def load(key, out, lit, dx=0.0, explode=False, insides=True, picture=True):
    """Adds one robot. Returns nothing; everything is linked into the scene."""
    d = pickle.load(open(out / key / "view.pkl", "rb"))
    glow, eye = GLOW[key], EYE.get(key, GLOW[key])
    leds = [tuple(np.array(p) + (dx, 0, FOOT)) for p, _ in d["leds"]]
    for name, v, f, col, ex, kind, matname in d["view"]:
        if kind == "elec" and not insides and name not in ("display_glass",):
            continue
        ismove = np.array(ex if explode else (0, 0, 0), float)
        if "translucent" in matname:
            g, power, reach, base, which = LIT.get(name, (eye if "eye" in name else glow, 5.0, 9, 0.25, (0, 1, 2, 3)))
            on = lit and not explode
            mt = material(name, col, 0.32, clear=True, glow=g if on else None, power=power if on else 0, leds=[leds[i] for i in which if i < len(leds)], reach=reach, base=base)
            if name == "drake_crystal":
                b = mt.node_tree.nodes["Principled BSDF"].inputs
                b["Subsurface Weight"].default_value, b["Transmission Weight"].default_value, b["Roughness"].default_value = 0.15, 0.55, 0.14
        elif name == "display_glass":
            mt = material(name, "#050608", 0.10)
        else:
            mt = material(name, col, **finish(name, col, matname))
        o = add_mesh(name, v, f, mt, sharp=4 if name == "drake_crystal" else CRISP.get(key, 24))
        o.location = (dx + ismove[0], ismove[1], FOOT + ismove[2])
    # picture on the display
    me = bpy.data.meshes.new("screen")
    z = -2.45
    me.from_pydata([(-21.36, -11.35, z), (21.36, -11.35, z), (21.36, 11.35, z), (-21.36, 11.35, z)], [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new()
    for i, c in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[i].uv = c
    if lit and picture:
        m = bpy.data.materials.new("screen")
        m.use_nodes = True
        t = m.node_tree.nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(str(HERE / "screens" / f"{key}.png"))
        t.interpolation = "Cubic"
        b = m.node_tree.nodes.get("Principled BSDF")
        b.inputs["Base Color"].default_value = (0, 0, 0, 1)
        b.inputs["Roughness"].default_value = 0.2
        m.node_tree.links.new(t.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = 1.3
    else:
        m = material("screen", "#07080b", 0.1)
    me.materials.append(m)
    o = bpy.data.objects.new("screen", me)
    bpy.context.scene.collection.objects.link(o)
    pose = {x[0]: x[4] for x in d["view"]} if explode else {}
    g = np.array(pose.get("display_glass", (0, 0, 0)), float) + (dx, 0, FOOT)
    put(o, d["loc"]["lcd"], g)
    # paint in the sunk pause bars
    cap = next(x for x in d["view"] if x[0] in ("shared_pause_key", "drake_pause_rune"))
    light = sum(rgb(cap[3])[:3]) < 0.5
    pm = material("paint", "#ffffff" if light else "#26282d", 0.6)
    for a, b in ((-3.35, -1.25), (1.25, 3.35)):
        o = add_mesh("paint", *box_mesh(a, b, -3.55, 3.55, 5.3, 5.55), pm, smooth=False)
        put(o, d["loc"]["pause"], np.array(cap[4] if explode else (0, 0, 0), float) + (dx, 0, FOOT))
    if not explode:
        rubber = material("rubber", "#101012", 0.9)
        for x, y in d.get("feet") or ((-34, -30), (34, -30), (-34, 32), (34, 32)):
            bpy.ops.mesh.primitive_cylinder_add(radius=4, depth=FOOT, location=(dx + x, y, FOOT / 2))
            bpy.context.object.data.materials.append(rubber)


BACK = "#cfc6c2"
# hero cameras: the angles of DJ's reference pictures (yaw, height)
HERO = dict(shiftforge=(-22, 5), nightveil=(-8, 5), tux_terminal=(-3, 4), raster=(-25, 6), keycap_cat=(-9, 9), vault_drake=(4, 8))
VIEWS = dict( front=(0, 4), side=(90, 4), rear=(180, 8), quarter=(35, 15), back=(150, 22), top=(-15, 50))


def sweep(color):
    """Seamless studio backdrop."""
    v, f = [], []
    prof = [(-2500, 0), (260, 0)] + [(260 + 340 * math.sin(a), 340 - 340 * math.cos(a)) for a in np.radians(np.arange(8, 91, 8))] + [(600, 2600)]
    for y, z in prof:
        v += [(-3500, y, z), (3500, y, z)]
    f = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(prof) - 1)]
    o = add_mesh("sweep", v, f, material("sweep", color, 0.95))
    return o


def studio_lights():
    world("#efeef2", 0.40)
    light((-420, -420, 520), (0, 0, 60), 3.4e6, 380, (1, 0.975, 0.95))        # key, big and soft
    light((520, -300, 260), (0, 0, 70), 0.6e6, 420, (0.93, 0.96, 1))          # fill
    light((360, 380, 420), (0, 0, 80), 1.9e6, 200, (1, 0.98, 0.95))            # rim, right
    light((-420, 330, 330), (0, 0, 80), 1.2e6, 180, (0.92, 0.95, 1))           # rim, left


def bounds(key, out):
    d = pickle.load(open(out / key / "view.pkl", "rb"))
    v = np.vstack([x[1] for x in d["view"] if x[5] == "part"])
    return v.min(0), v.max(0) + (0, 0, FOOT)


def studio(key, out, view, path, res=1200, samples=64, lit=True):
    """Product picture on a seamless warm grey backdrop, like DJ's reference pictures."""
    reset(samples)
    load(key, out, lit, insides=view in ("rear", "back"))
    yaw, el = np.radians(HERO[key] if view == "hero" else VIEWS[view])
    if view not in ("rear", "back", "side"):
        sweep(BACK)
        studio_lights()
    else:
        lo, hi = bounds(key, out)
        add_mesh("floor", [(-3000, -3000, 0), (3000, -3000, 0), (3000, 3000, 0), (-3000, 3000, 0)], [(0, 1, 2, 3)], material("floor", BACK, 0.95), False)
        world("#e9e4e2", 0.9)
        k = np.array((math.sin(yaw), -math.cos(yaw), 0))
        s = np.array((math.cos(yaw), math.sin(yaw), 0))
        light(tuple(k * 500 - s * 400 + (0, 0, 520)), (0, 0, 60), 3.0e6, 330)
        light(tuple(k * 300 + s * 500 + (0, 0, 260)), (0, 0, 60), 0.8e6, 400)
    lo, hi = bounds(key, out)
    c = (lo + hi) / 2
    R = np.linalg.norm(hi - lo) / 2
    dist = dict(raster=330, keycap_cat=420).get(key, 520)
    p = c + dist * np.array((math.sin(yaw) * math.cos(el), -math.cos(yaw) * math.cos(el), math.sin(el)))
    camera(tuple(p), tuple(c), 36 * dist / (2 * R * 0.77))
    shoot(path, res, res)
    if lit:
        bloom(path)


def light(p, target, energy, size, color=(1, 1, 1)):
    d = bpy.data.lights.new("l", "AREA")
    d.energy, d.size, d.color = energy, size, color
    o = bpy.data.objects.new("l", d)
    o.location = p
    o.rotation_euler = (mathutils.Vector(target) - mathutils.Vector(p)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(o)


def camera(p, target, lens=85, ortho=None):
    d = bpy.data.cameras.new("c")
    d.clip_end = 6000
    if ortho:
        d.type, d.ortho_scale = "ORTHO", ortho
    else:
        d.lens = lens
    o = bpy.data.objects.new("c", d)
    o.location = p
    o.rotation_euler = (mathutils.Vector(target) - mathutils.Vector(p)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(o)
    bpy.context.scene.camera = o


def desk(dark):
    add_mesh("desk", [(-3000, -1500, 0), (3000, -1500, 0), (3000, 900, 0), (-3000, 900, 0)], [(0, 1, 2, 3)], material("desk", "#3a3d45" if dark else "#c9c1b6", 0.75), False)
    add_mesh("wall", [(-3000, 900, 0), (3000, 900, 0), (3000, 900, 2500), (-3000, 900, 2500)], [(0, 1, 2, 3)], material("wall", "#23252c" if dark else "#d9d4cc", 0.9), False)


def keyboard(x0, y0, dark, cols=9):
    """Mechanical keyboard at true size: 19.05 mm pitch, 18 mm caps."""
    body = material("kb", "#1d1f24" if dark else "#ece8e0", 0.6)
    k1 = material("k1", "#3b3e46" if dark else "#f7f4ee", 0.6)
    k2 = material("k2", "#5a5e69" if dark else "#c9cbd0", 0.6)
    p = 19.05
    add_mesh("kb", *box_mesh(x0 - 8, x0 + cols * p + 8, y0 - 5 * p - 8, y0 + 8, 0, 20, 2), body, False)
    for r in range(5):
        for c in range(cols):
            x, y = x0 + c * p, y0 - (r + 1) * p
            h = 33 - r * 0.8
            add_mesh("key", *box_mesh(x + .5, x + p - .5, y + .5, y + p - .5, 21, h, 3.0), k2 if (r == 0 or c == 0) else k1, False)


def world(color, k):
    b = bpy.context.scene.world.node_tree.nodes["Background"]
    b.inputs[0].default_value, b.inputs[1].default_value = rgb(color), k


def bloom(path, strength=0.55):
    """Soft halo around lit parts, as a camera lens gives it. Only saturated bright pixels take part."""
    from PIL import Image, ImageFilter
    im = Image.open(path)
    a = np.asarray(im.convert("RGB"), np.float32) / 255
    mx, mn = a.max(2), a.min(2)
    m = np.clip((mx - 0.72) / 0.2, 0, 1) * np.clip((mx - mn - 0.30) / 0.2, 0, 1)
    src = Image.fromarray((a * m[..., None] * 255).astype(np.uint8))
    k = im.width / 1000
    halo = sum(np.asarray(src.filter(ImageFilter.GaussianBlur(r * k)), np.float32) / 255 * w for r, w in ((5, 0.5), (16, 0.5), (40, 0.35)))
    out = 1 - (1 - a) * (1 - np.clip(halo * strength, 0, 1))
    res = Image.fromarray((out * 255 + 0.5).astype(np.uint8))
    if im.mode == "RGBA":
        res.putalpha(im.getchannel("A"))
    res.save(path)


def shoot(path, w, h):
    s = bpy.context.scene
    s.render.resolution_x, s.render.resolution_y = w, h
    s.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def hero(key, out, lit, path, scale=1.0):
    reset(40)
    load(key, out, lit, insides=False)
    desk(lit)
    keyboard(74, 30, lit)
    if lit:
        world("#7a86a3", 0.8)
        light((-260, -320, 420), (0, 0, 50), 1.9e6, 260, (1, 0.94, 0.86))
        light((330, 180, 330), (0, 0, 60), 9e5, 160, (0.62, 0.74, 1))
        light((-330, 160, 260), (0, 0, 60), 6e5, 160, (1, 0.72, 0.6))
    else:
        world("#e8eef8", 0.55)
        light((-300, -260, 480), (0, 0, 40), 1.25e6, 260, (1, 0.97, 0.92))
        light((380, -60, 300), (0, 0, 60), 3.0e5, 260)
    camera((-165, -505, 235), (26, -4, 56), 78)
    shoot(path, int(1600 * scale), int(1200 * scale))


def ortho(key, out, side, path):
    reset(32)
    load(key, out, side != "rear" and side != "side", insides=side == "rear")
    world("#eef0f3", 0.75)
    add_mesh("floor", [(-900, -900, 0), (900, -900, 0), (900, 900, 0), (-900, 900, 0)], [(0, 1, 2, 3)], material("floor", "#d7d8da", 0.9), False)
    p = dict(front=(0, -700, 66), side=(700, 0, 66), rear=(0, 700, 66))[side]
    s = dict(front=(-1, -1), side=(1, -1), rear=(1, 1))[side]
    add_mesh("back", *box_mesh(-900 if side != "side" else -160, 900 if side != "side" else -150, (150 if side == "front" else -160) if side != "side" else -900, (160 if side == "front" else -150) if side != "side" else 900, 0, 900), material("bk", "#e6e7e9", 0.95), False)
    light((s[0] * 260, s[1] * 420, 460), (0, 0, 50), 8e5, 260)
    light((-s[0] * 380 if side != "side" else 420, s[1] * 260 if side != "side" else 300, 200), (0, 0, 60), 2.6e5, 260)
    camera(p, (0, 0, 66), ortho=160)
    shoot(path, 900, 900)


def exploded(key, out, path):
    reset(40)
    load(key, out, False, explode=True)
    world("#eef0f3", 0.9)
    light((-500, -600, 700), (0, 0, 60), 2.4e6, 400)
    light((600, -300, 300), (0, 0, 60), 9e5, 400)
    d = pickle.load(open(out / key / "view.pkl", "rb"))
    lo = np.min([np.asarray(x[1]).min(0) + x[4] for x in d["view"]], axis=0)
    hi = np.max([np.asarray(x[1]).max(0) + x[4] for x in d["view"]], axis=0)
    c = (lo + hi) / 2
    v = mathutils.Vector((-0.62, -0.72, 0.36)).normalized()
    camera(tuple(mathutils.Vector(c.tolist()) + v * 1200), tuple(c.tolist()), ortho=float(np.linalg.norm(hi - lo)) * 0.86)
    s = bpy.context.scene
    s.render.film_transparent = True
    shoot(path, 1400, 1400)


def store(key, out, dst, name, height=1200):
    """Robot alone on a transparent ground, lights on, screen dark, seen from the hero camera.

    Returns the pixel positions of display, dial and Pause key in the picture.
    """
    from bpy_extras.object_utils import world_to_camera_view

    s = reset(48)
    load(key, out, True, insides=False, picture=False)
    s.render.film_transparent = True
    world("#f2f4f8", 0.9)
    light((-300, -320, 480), (0, 0, 40), 1.5e6, 320, (1, 0.98, 0.95))
    light((380, -120, 260), (0, 0, 60), 7e5, 300)
    light((60, 420, 360), (0, 0, 80), 1.6e6, 220)
    camera((-165, -505, 235), (0, 0, 60), 100)
    d = pickle.load(open(out / key / "view.pkl", "rb"))
    bpy.context.view_layer.update()

    def frame(w, h):
        s.render.resolution_x, s.render.resolution_y = w, h
        bpy.context.view_layer.update()

        def px(pts):
            q = [world_to_camera_view(s, s.camera, mathutils.Vector(p)) for p in np.asarray(pts, float).tolist()]
            return np.array([(a.x * w, (1 - a.y) * h) for a in q])
        return px

    solid = np.vstack([np.asarray(x[1]) for x in d["view"] if x[5] == "part"]) + (0, 0, FOOT)
    solid = np.vstack([solid, solid * (1, 1, 0)])       # keeps room for the rubber feet
    cam = s.camera.data
    cam.sensor_fit = "VERTICAL"
    cam.sensor_height = 36
    p = frame(2000, 2000)(solid)
    lo, hi = p.min(0), p.max(0)
    size = (hi - lo) * 1.06
    cam.shift_x += ((lo[0] + hi[0]) / 2 - 1000) / 2000
    cam.shift_y -= ((lo[1] + hi[1]) / 2 - 1000) / 2000
    w = int(round(height * size[0] / size[1] / 2) * 2)
    cam.lens *= 2000 / size[1]
    # the lens shift counts in units of the frame, which is now smaller
    cam.shift_x *= 2000 / size[1]
    cam.shift_y *= 2000 / size[1]
    if w > height:      # Blender counts the shift along the longer side
        cam.shift_x *= height / w
        cam.shift_y *= height / w
    px = frame(w, height)

    def local(loc, pts):
        m = np.asarray(d["loc"][loc], float)
        return (np.c_[pts, np.ones(len(pts))] @ m.T)[:, :3] + (0, 0, FOOT)

    def extent(match):
        q = px(np.vstack([np.asarray(x[1]) for x in d["view"] if match(x[0])]) + (0, 0, FOOT))
        a, b = q.min(0), q.max(0)
        return dict(cx=round(float(a[0] + b[0]) / 2, 1), cy=round(float(a[1] + b[1]) / 2, 1), half_w=round(float(b[0] - a[0]) / 2, 1), half_h=round(float(b[1] - a[1]) / 2, 1))

    corners = px(local("lcd", [(-21.36, 11.35, -2.45), (21.36, 11.35, -2.45), (21.36, -11.35, -2.45), (-21.36, -11.35, -2.45)]))
    shoot(dst / f"{name}.png", w, height)
    return dict(file=f"{name}.png", width=w, height=height,
                screen=dict(zip(("top_left", "top_right", "bottom_right", "bottom_left"), [[round(float(v), 1) for v in c] for c in corners])),
                dial=extent(lambda n: n.endswith("_dial_knob") or n == "shiftforge_wheel_rim"),
                pause=extent(lambda n: n in ("shared_pause_key", "drake_pause_rune")))


def lineup(out, lit, path):
    reset(48)
    for i, k in enumerate(MODELS):
        load(k, out, lit, dx=(i - 2.5) * 128, insides=False)
    desk(lit)
    if lit:
        world("#7a86a3", 0.8)
        light((-500, -500, 600), (0, 0, 50), 4.2e6, 500, (1, 0.94, 0.86))
        light((600, 200, 420), (0, 0, 60), 2.4e6, 300, (0.62, 0.74, 1))
        light((-600, 200, 380), (0, 0, 60), 8e5, 300, (1, 0.72, 0.6))
    else:
        world("#e8eef8", 0.6)
        light((-450, -500, 800), (0, 0, 40), 3.6e6, 500, (1, 0.97, 0.92))
        light((600, -300, 500), (0, 0, 40), 1.2e6, 400)
    camera((0, -1900, 330), (0, 0, 62), ortho=805)
    shoot(path, 2600, 640)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", action="append", choices=MODELS)
    ap.add_argument("--lineup", action="store_true")
    ap.add_argument("--store", type=Path, help="folder for cut out pictures and positions.json")
    ap.add_argument("--only", default="hero_on,hero_off,front,side,rear,exploded")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--out", type=Path, default=HERE / "out")
    a = ap.parse_args()
    for k in ([] if a.store else a.model) or ([] if a.lineup or a.store else MODELS):
        d = a.out / k / "img"
        d.mkdir(parents=True, exist_ok=True)
        for v in a.only.split(","):
            p = d / f"{v}.png"
            if v.startswith("hero"):
                hero(k, a.out, v == "hero_on", p, a.scale)
            elif v == "exploded":
                exploded(k, a.out, p)
            else:
                ortho(k, a.out, v, p)
    if a.store:
        import json
        a.store.mkdir(parents=True, exist_ok=True)
        names = ["shiftforge", "nightveil", "tux", "raster", "cat", "drake"]
        pos = {n: store(k, a.out, a.store, n) for k, n in zip(MODELS, names)}
        (a.store / "positions.json").write_text(json.dumps(pos, indent=1))
    if a.lineup:
        lineup(a.out, True, a.out / "lineup_on.png")
        lineup(a.out, False, a.out / "lineup_off.png")
