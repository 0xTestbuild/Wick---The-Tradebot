#!/usr/bin/env python3
"""Export and check the Wick robots.

  python build.py                     all six robots, STEP and STL to ./out
  python build.py --model raster      one robot
  python build.py --check-only        checks without writing CAD files
  python build.py --draft             coarse shapes, for quick looks only

Organic shells are sculpted as distance fields and exist as closed meshes (STL,
GLB). Boards, sockets, clamps and the carrier are exact solids (STEP).

The checks are geometric: every STL is closed, is one body and fits a
220 x 220 x 220 mm printer, and no two parts of a robot occupy the same space.
They do not replace a test print.
"""
from __future__ import annotations

import argparse
import importlib
import json
import pickle
import sys
import time
from pathlib import Path

import cadquery as cq
import manifold3d as md
import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).parent))
from wickcad import common as C  # noqa: E402
from wickcad import sculpt as S  # noqa: E402

MODELS = ["shiftforge", "nightveil", "tux_terminal", "raster", "keycap_cat", "vault_drake"]
TOUCH_MM3 = 1.0     # tessellation noise between touching curved faces
BED = 220.0


def mesh(shape, tol=0.04, ang=0.18):
    if isinstance(shape, md.Manifold):
        m = trimesh.Trimesh(*S.tris(shape), process=False)
        c = m.split(only_watertight=False)
        return trimesh.util.concatenate([x for x in c if abs(x.volume) > 0.05]) if len(c) > 1 else m      # drop zero volume slivers
    v, f = shape.tessellate(tol, ang)
    m = trimesh.Trimesh(np.array([p.toTuple() for p in v]), np.array(f), process=False)
    m.merge_vertices(digits_vertex=5)
    m.update_faces(m.nondegenerate_faces())
    m.remove_unreferenced_vertices()
    if m.volume < 0:
        m.invert()
    return m


def print_pose(m, down, flat=False):
    """Print side down. flat: tiny inlays lie on their thin side and lose 0.25 mm there, so they stick to the plate."""
    m = m.copy()
    d = np.asarray(down, float)
    if flat:
        axes = np.linalg.eigh(np.cov(m.vertices.T))[1]
        d = axes[:, 0] * (1 if axes[:, 0] @ d >= 0 else -1)
    m.apply_transform(trimesh.geometry.align_vectors(d / np.linalg.norm(d), [0, 0, -1]))
    lo, hi = m.bounds
    m.apply_translation([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
    if flat:
        t = S.keep(to_manifold(m) ^ S.boxm(-90, 90, -90, 90, 0.25, 90)).translate((0, 0, -0.25))
        m = trimesh.Trimesh(*S.tris(t), process=False)
    return m


def to_manifold(m):
    return md.Manifold(md.Mesh(m.vertices.astype("f4"), m.faces.astype("u4")))


def check_mesh(name, m, errors):
    ok = m.is_watertight and m.is_winding_consistent and m.volume > 0
    n = len(m.split(only_watertight=False))
    size = m.extents
    if not ok:
        errors.append(f"{name}: not watertight")
    if n != 1:
        errors.append(f"{name}: {n} bodies")
    if max(size) > BED:
        errors.append(f"{name}: larger than the printer")
    return dict(watertight=bool(ok), bodies=n, volume_cm3=round(float(m.volume) / 1000, 2), size_mm=[round(float(x), 1) for x in size])


def build(key, out, check_only):
    t = time.time()
    robot = importlib.import_module(f"wickcad.models.{key}").build()
    errors, rows, solids, view = [], [], [], []
    d = out / key
    if not check_only:
        (d / "stl").mkdir(parents=True, exist_ok=True)
        (out / "shared" / "stl").mkdir(parents=True, exist_ok=True)
    asm = cq.Assembly(name=robot.key)            # bought parts and exact functional parts
    scene = trimesh.Scene()                      # every printed part in place, sculpted ones included
    bounds = []
    for p in robot.parts:
        m = mesh(p.shape)
        posed = print_pose(m, p.down, p.support == "flat")
        row = dict(name=p.name, shared=p.shared, color=p.color, material=p.material, support=p.support, note=p.note, **check_mesh(p.name, m, errors))
        if not isinstance(p.shape, md.Manifold) and not p.shape.isValid():
            errors.append(f"{p.name}: CAD solid not valid")
        row["print_size_mm"] = [round(float(x), 1) for x in posed.extents]
        rows.append(row)
        bounds.append(m.bounds)
        solids.append((p.name, to_manifold(m)))
        view.append((p.name, m.vertices, m.faces, p.color, p.explode, "part", p.material))
        if not isinstance(p.shape, md.Manifold):
            asm.add(p.shape, name=p.name, color=cq.Color(*[int(p.color[i:i + 2], 16) / 255 for i in (1, 3, 5)]))
        m.visual.face_colors = [int(p.color[i:i + 2], 16) for i in (1, 3, 5)] + [255]
        scene.add_geometry(m, geom_name=p.name, node_name=p.name)
        if not check_only:
            posed.export((out / "shared" if p.shared else d) / "stl" / f"{p.name}.stl")
    for name, s, col, ex in robot.electronics:
        m = mesh(s, 0.08, 0.3)
        solids.append((name, to_manifold(m)))
        view.append((name, m.vertices, m.faces, col, ex, "elec", ""))
        asm.add(s, name="bought_" + name, color=cq.Color(*[int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)]))
    plug = mesh(C.usb_mock(robot.info["tray"]), 0.08, 0.3)
    pairs = 0
    plug_m = to_manifold(plug)
    hits = []
    for i, (a, ma) in enumerate(solids):
        if ma.is_empty():
            errors.append(f"{a}: mesh is not a manifold")
        for b, mb in solids[:i] + ([("usb_plug", plug_m)] if robot.info.get("usb") else []):
            pairs += 1
            v = (ma ^ mb).volume()
            if v > TOUCH_MM3:
                hits.append(f"{a} and {b} overlap by {v:.1f} mm3")
    errors += hits
    b = np.array(bounds)
    size = b[:, 1].max(0) - b[:, 0].min(0)
    if not check_only:
        if asm.children:                         # the desk figure has no exact parts
            asm.export(str(d / f"{key}_functional_parts.step"))
        scene.export(str(d / f"{key}_assembly.glb"))
    I = robot.info
    info = dict(model=key, title=robot.title, size_mm=[round(float(x), 1) for x in size], height_with_feet_mm=round(float(size[2]) + C.FOOT, 1),
                parts=rows, pairs_checked=pairs, errors=errors, screen_tilt_deg=I["face"],
                dial_mm=[round(float(x), 1) for x in C.wpt(I["dial"], (0, 0, 14))], dial_axis=[round(float(x), 3) for x in C.nrm(I["dial"])],
                pause_mm=[round(float(x), 1) for x in C.wpt(I["pause"], (0, 0, 8))], pause_axis=[round(float(x), 3) for x in C.nrm(I["pause"])],
                y_front=float(b[:, 0, 1][[r["size_mm"][0] > 60 for r in rows]].min()), y_back=float(b[:, 1, 1].max()))
    (out / key).mkdir(parents=True, exist_ok=True)
    (out / key / "check.json").write_text(json.dumps(info, indent=1))
    m44 = {k: np.array(C._loc(I[k])) for k in ("lcd", "dial", "pause", "tray")}
    pickle.dump(dict(view=view, loc=m44, leds=[(tuple(map(float, p)), tuple(map(float, q))) for p, q in I["leds"]], title=robot.title, feet=I.get("feet")), open(out / key / "view.pkl", "wb"))
    print(f"{key}: {len(rows)} parts, {pairs} pairs, {size.round(0)} mm, {len(errors)} problems, {time.time() - t:.0f} s")
    for e in errors:
        print("  PROBLEM", e)
    return not errors


def shared(out):
    errors = []
    a, b = C.test_piece()
    for n, s in (("fit_test_piece", a), ("fit_test_diffuser", b), ("fit_test_display_frame", C.test_display_frame())):
        m = mesh(s)
        r = check_mesh(n, m, errors)
        m = print_pose(m, {"fit_test_piece": (0, 0, -1), "fit_test_diffuser": (0, 0, 1)}.get(n, (0, -1, 0)))
        (out / "shared" / "stl").mkdir(parents=True, exist_ok=True)
        m.export(out / "shared" / "stl" / f"{n}.stl")
        print(n, r)
    cq.exporters.export(cq.Workplane(obj=cq.Compound.makeCompound([C.carrier(), C.lcd_clamp().translate(C.V(60, 0, 0)), a.translate(C.V(0, 20, 0))])), str(out / "shared" / "shared_parts.step"))
    for e in errors:
        print("  PROBLEM", e)
    return not errors


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", action="append", choices=MODELS + ["nightveil_figure", "shared"])
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--draft", action="store_true")
    a = ap.parse_args()
    if a.draft:
        S.QUALITY.update(h=0.7, tol=0.03)
    ok = True
    for k in a.model or ["shared"] + MODELS:
        ok &= shared(a.out) if k == "shared" else build(k, a.out, a.check_only)
    sys.exit(0 if ok else 1)
