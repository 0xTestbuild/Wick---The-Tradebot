#!/usr/bin/env python3
"""Slice every exported STL with PrusaSlicer to get filament and print time.

  python slice_estimate.py --out out      (run build.py first)

Settings: 0.4 mm nozzle, 0.2 mm layers, 3 walls, 15 % gyroid infill, PLA at
60 mm/s walls. Each part is sliced twice, without and with automatic supports,
so the report also shows which parts really get support material.
"""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = """--layer-height 0.2 --first-layer-height 0.2 --nozzle-diameter 0.4 --filament-diameter 1.75
--perimeters 3 --top-solid-layers 5 --bottom-solid-layers 4 --fill-density 15% --fill-pattern gyroid
--filament-density 1.24 --temperature 210 --bed-temperature 60 --perimeter-speed 60 --infill-speed 80
--external-perimeter-speed 40 --solid-infill-speed 60 --travel-speed 150 --first-layer-speed 20
--slowdown-below-layer-time 8 --skirts 1 --gcode-flavor marlin2""".split()
BED = ["--bed-shape", "0x0,220x0,220x220,0x220", "--center", "110,110"]


def seconds(t):
    return sum(int(n) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[u] for n, u in re.findall(r"(\d+)([dhms])", t))


def run(stl, support, solid):
    with tempfile.TemporaryDirectory() as d:
        g = Path(d) / "x.gcode"
        cmd = ["prusa-slicer", "--export-gcode", *BASE, *BED, "-o", str(g), str(stl)]
        if solid:
            cmd += ["--fill-density", "100%", "--fill-pattern", "rectilinear"]
        if support:
            cmd += ["--support-material", "--support-material-auto", "--support-material-threshold", "40", "--support-material-style", "organic"]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if not g.exists():
            return dict(error=(p.stderr or p.stdout)[-300:])
        s = g.read_text(errors="replace")
    grams = float(re.search(r"; total filament used \[g\] = ([\d.]+)|; filament used \[g\] = ([\d.]+)", s).group(0).split("=")[1])
    t = re.search(r"estimated printing time \(normal mode\) = (.+)", s).group(1)
    return dict(g=grams, s=seconds(t), warn="; ".join(x for x in p.stdout.splitlines() if "warning" in x.lower())[:200])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--only", default="", help="slice only files with this text in the name and update the saved results")
    a = ap.parse_args()
    if not shutil.which("prusa-slicer"):
        raise SystemExit("PrusaSlicer is not installed (Ubuntu: sudo apt install prusa-slicer)")
    stls = sorted(p for p in a.out.glob("*/stl/*.stl") if a.only in p.stem)
    jobs = [(s, sup, s.stem == "cat_tail") for s in stls for sup in (False, True)]
    with ThreadPoolExecutor(a.jobs) as ex:
        res = list(ex.map(lambda j: run(*j), jobs))
    out = json.loads((a.out / "slice.json").read_text()) if a.only else {}
    for (s, sup, _), r in zip(jobs, res):
        out.setdefault(s.parent.parent.name, {}).setdefault(s.stem, {})["support" if sup else "plain"] = r
    (a.out / "slice.json").write_text(json.dumps(out, indent=1))
    bad = [n for m in out.values() for n, r in m.items() if "error" in r["support"]]          # some parts need support to stand at all
    print(len(stls), "parts sliced,", len(bad), "failed", bad)
    for m, ps in out.items():
        print(f"{m:14s} {sum(p['support'].get('g', 0) for p in ps.values()):6.0f} g  {sum(p['support'].get('s', 0) for p in ps.values()) / 3600:5.1f} h")


if __name__ == "__main__":
    main()
