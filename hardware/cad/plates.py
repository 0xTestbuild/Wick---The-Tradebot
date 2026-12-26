#!/usr/bin/env python3
"""Arrange the print files of each robot on plates, one filament per plate, and slice every plate as a check.

  python plates.py --src FOLDER --out FOLDER     (FOLDER = unpacked wick-print-files.zip, or out/ after build.py)

Each plate is one 3MF file with every piece as its own named object. Colours come from the assembly GLB.
Near colours share a roll, so all six robots need the 19 rolls in ROLLS. Pieces that light shines through are
printed in one natural translucent roll, because the robot's lights bring the colour.
"""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import trimesh

MODELS = ["raster", "keycap_cat", "tux_terminal", "vault_drake", "nightveil", "shiftforge"]
BED, MARGIN, GAP = 220.0, 8.0, 7.0          # mm. The gap leaves room for brims and tree supports
ALONE_CM3 = 45.0                            # a piece with more plastic than this gets its own plate, so one failure costs one piece
ROLLS = {   # roll: (colour shown to the slicer, colours in the models)
    "black matte": ("#202022", "#1d1d20 #252527 #2f2e31 #26242a #26262c #1a1a1c #2c2b2e #0b0c0e #101312 #141416 #4a413b"),
    "grey matte": ("#6d7078", "#6d7078 #5d5b5c #4b484d #504e56 #3e3a44"),
    "gunmetal silk": ("#736d6a", "#736d6a #66636a"),
    "burnt orange matte": ("#c65a1e", "#c65a1e #f0901c #c4501a"),
    "dusk purple matte": ("#554f5a", "#554f5a"),
    "plum matte": ("#814a5a", "#814a5a"),
    "white matte": ("#efece6", "#efece6"),
    "yellow orange matte": ("#ee981a", "#ee981a"),
    "ivory matte": ("#d3c4af", "#d3c4af #e2d3bf #a98d6d"),
    "teal green matte": ("#466f5d", "#466f5d"),
    "coral red matte": ("#ad4738", "#ad4738"),
    "sage green matte": ("#98b39b", "#98b39b #8fb898"),
    "lavender matte": ("#9b8bbf", "#9b8bbf #8a4fd0"),
    "violet matte": ("#8a4fd0", "figure only"),
    "pink matte": ("#e59aa0", "#e59aa0"),
    "dark green matte": ("#385240", "#385240"),
    "stone": ("#555257", "#555257"),
    "bronze silk": ("#94704a", "#94704a"),
    "gold silk": ("#c0923f", "#c0923f #dda63f"),
    "translucent natural": ("#f4f4f0", "#7ff3f5"),
}
CLEAR = re.compile(r"diffuser|eye|lamp_(left|right)|scarf_light|face_light|tail$|crystal|ice_floe|waist_light")
NOT_CLEAR = re.compile(r"lamp_rim")
SOLID = {"cat_tail", "drake_crystal"}                                     # 100 % infill
FINE = {"drake_head", "drake_body", "cat_head_top", "cat_head_bottom"}    # 0.16 mm layers

BASE = """--first-layer-height 0.2 --nozzle-diameter 0.4 --filament-diameter 1.75 --perimeters 3
--top-solid-layers 5 --bottom-solid-layers 4 --filament-density 1.24 --temperature 210 --bed-temperature 60 --perimeter-speed 60
--infill-speed 80 --external-perimeter-speed 40 --solid-infill-speed 60 --travel-speed 150 --first-layer-speed 20
--slowdown-below-layer-time 8 --skirts 1 --brim-width 3 --gcode-flavor marlin2 --support-material --support-material-auto
--support-material-threshold 40 --support-material-style organic --bed-shape 0x0,220x0,220x220,0x220 --dont-arrange""".split()


def roll_of(name, colour):
    if name.startswith("figure_") and colour == "#8a4fd0":
        return "violet matte"               # the desk figure has no lights, so its inlays carry the colour themselves
    if CLEAR.search(name) and not NOT_CLEAR.search(name):
        return "translucent natural"
    for roll, (_, used) in ROLLS.items():
        if colour in used.split():
            return roll
    raise SystemExit(f"{name}: no roll for {colour}")


def pack(items):
    """Rows of bounding boxes, largest first. Returns a list of plates, each a list of (name, mesh, x, y)."""
    plates, side = [], BED - 2 * MARGIN
    for name, m in sorted(items, key=lambda i: -i[1].extents[1]):
        w, d = m.extents[:2]
        for p in plates:
            row = next((r for r in p["rows"] if r["x"] + w <= side and d <= r["d"]), None)
            if row is None and p["y"] + d <= side:
                row = dict(x=0.0, y=p["y"], d=d)
                p["rows"].append(row)
                p["y"] += d + GAP
            if row:
                break
        else:
            row = dict(x=0.0, y=0.0, d=d)
            p = dict(rows=[row], y=d + GAP, put=[])
            plates.append(p)
        p["put"].append((name, m, row["x"], row["y"]))
        row["x"] += w + GAP
    return [p["put"] for p in plates]


def write(put, colour, dst):
    size = np.max([(x + m.extents[0], y + m.extents[1]) for _, m, x, y in put], axis=0)
    off = (BED - size) / 2
    s = trimesh.Scene()
    for name, m, x, y in put:
        m = m.copy()
        m.apply_translation([off[0] + x, off[1] + y, 0] - m.bounds[0])
        s.add_geometry(m, geom_name=name, node_name=name)
    s.export(dst)
    return s


def seconds(t):
    return sum(int(n) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[u] for n, u in re.findall(r"(\d+)([dhms])", t))


def slice_plate(row):
    with tempfile.TemporaryDirectory() as d:
        g, stl = Path(d) / "x.gcode", Path(d) / "plate.stl"
        row.pop("scene").to_mesh().export(stl)
        layer = "0.16" if row["layer_mm"] == 0.16 else "0.2"
        fill = ["--fill-density", "100%", "--fill-pattern", "rectilinear"] if row["infill"] == 100 else ["--fill-density", "15%", "--fill-pattern", "gyroid"]
        p = subprocess.run(["prusa-slicer", "--export-gcode", *BASE, "--layer-height", layer, *fill, "-o", str(g), str(stl)], capture_output=True, text=True)
        if not g.exists():
            row["error"] = (p.stderr or p.stdout)[-300:]
            return row
        s = g.read_text(errors="replace")
    row["grams"] = round(float(re.search(r"; (?:total )?filament used \[g\] = ([\d.]+)", s).group(1)), 1)
    row["hours"] = round(seconds(re.search(r"estimated printing time \(normal mode\) = (.+)", s).group(1)) / 3600, 2)
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", type=Path, default=Path(__file__).parent / "out")
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "out" / "plates")
    ap.add_argument("--model", action="append", choices=MODELS + ["nightveil_figure"], help="default: the six robots")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--no-slice", action="store_true")
    a = ap.parse_args()
    rows = []
    for k in a.model or MODELS:
        (a.out / k).mkdir(parents=True, exist_ok=True)
        groups, seen = {}, 0
        for name, g in trimesh.load(a.src / k / f"{k}_assembly.glb").geometry.items():
            colour = "#%02x%02x%02x" % tuple(int(c) for c in g.visual.main_color[:3])
            m = trimesh.load(a.src / ("shared" if name.startswith("shared_") else k) / "stl" / f"{name}.stl")
            key = (roll_of(name, colour), 100 if name in SOLID else 15, 0.16 if name in FINE else 0.2)
            groups.setdefault(key, []).append((name, m))
            seen += 1
        n = 0
        for (roll, infill, layer), items in sorted(groups.items(), key=lambda g: -sum(m.volume for _, m in g[1])):
            big = [i for i in items if i[1].volume > ALONE_CM3 * 1000]
            for put in [p for i in big for p in pack([i])] + pack([i for i in items if i not in big]):
                n += 1
                f = a.out / k / f"{k}_{n:02d}_{roll.replace(' ', '-')}.3mf"
                rows.append(dict(robot=k, plate=n, file=f.name, roll=roll, infill=infill, layer_mm=layer, pieces=[p[0] for p in put], scene=write(put, ROLLS[roll][0], f)))
        assert sum(len(r["pieces"]) for r in rows if r["robot"] == k) == seen
    if a.no_slice:
        for r in rows:
            r.pop("scene")
    else:
        if not shutil.which("prusa-slicer"):
            raise SystemExit("PrusaSlicer is not installed (Ubuntu: sudo apt install prusa-slicer)")
        with ThreadPoolExecutor(a.jobs) as ex:
            rows = list(ex.map(slice_plate, rows))
    (a.out / "plates.json").write_text(json.dumps(rows, indent=1))
    for k in a.model or MODELS:
        r = [x for x in rows if x["robot"] == k]
        print(f"{k:13s} {len(r):2d} plates {sum(x.get('grams', 0) for x in r):5.0f} g {sum(x.get('hours', 0) for x in r):5.1f} h, failed: {[x['file'] for x in r if 'error' in x]}")


if __name__ == "__main__":
    main()
