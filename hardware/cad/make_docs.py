#!/usr/bin/env python3
"""Write docs/PARTS.md from the measured results of build.py, slice_estimate.py and stability.py."""
import argparse
import json
from pathlib import Path

MODELS = ["shiftforge", "nightveil", "tux_terminal", "raster", "keycap_cat", "vault_drake"]
USD_PER_KG = 20.0       # planning figure for matte and translucent filament
USD_PER_KG_SILK = 28.0  # planning figure for silk and stone filament
SCREWS_M3 = dict(shiftforge=13, nightveil=11, tux_terminal=11, raster=11, keycap_cat=9, vault_drake=9)
M3_EACH = 0.06
SMALL = 1.50            # three M2 x 5, six M2.5, four rubber feet, a share of glue
EXTRA = dict(raster=("60 g of steel strip weights", 0.0))


def hm(s):
    return f"{int(s // 3600)} h {int(s % 3600 // 60):02d}"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    ap.add_argument("--dst", type=Path, default=Path(__file__).parent.parent / "docs" / "PARTS.md")
    a = ap.parse_args()
    sl = json.loads((a.out / "slice.json").read_text())
    st = json.loads((a.out / "stability.json").read_text())
    L = ["# Printed parts, time and cost", "",
         "This file is written by `hardware/cad/make_docs.py`. Grams and hours come from PrusaSlicer 2.7.2: 0.4 mm nozzle, 0.2 mm layers, 3 walls, 15 % infill, PLA, walls at 60 mm/s. They are estimates of the slicer, not of a finished print.", "",
         f"Cost: filament at ${USD_PER_KG:.0f} per kg, silk and stone filament at ${USD_PER_KG_SILK:.0f}, plus 5 % waste, M3 screws at ${M3_EACH:.2f}, ${SMALL:.2f} for small screws, feet and glue. These are planning figures, not shop prices. Electronics are $48.04, read in the shops on 2026-12-22 by the electronics work.", "",
         "| Robot | Size with feet (mm) | Printed pieces | Filament | Print time | Shell and screws | Complete, no USB cable |", "| --- | --- | ---: | ---: | ---: | ---: | ---: |"]
    rows = {}
    for k in MODELS:
        c = json.loads((a.out / k / "check.json").read_text())
        g = t = silk = 0
        body = []
        for p in c["parts"]:
            r = sl["shared" if p["shared"] else k][p["name"]]
            sup = "g" not in r["plain"] or r["support"]["g"] - r["plain"]["g"] > 0.3
            u = r["support"] if sup else r["plain"]
            g += u["g"]
            silk += u["g"] * ("silk" in p["material"] or "stone" in p["material"])
            t += u["s"]
            brim = "brim" in p["support"] or (min(p["print_size_mm"][:2]) < 9 and p["print_size_mm"][2] > 12)
            body.append(f"| `{p['name']}` | {' x '.join(f'{x:.0f}' for x in p['print_size_mm'])} | {p['material']} | {'yes' if sup else 'no'}{', brim' if brim else ''} | {u['g']:.1f} | {hm(u['s'])} | {p['note']} |")
        shell = ((g - silk) * USD_PER_KG + silk * USD_PER_KG_SILK) * 1.05 / 1000 + SCREWS_M3[k] * M3_EACH + SMALL + EXTRA.get(k, ("", 0))[1]
        x, y, _ = c["size_mm"]
        L.append(f"| [{c['title']}](#{c['title'].lower().replace(' ', '-')}) | {x:.0f} x {y:.0f} x {c['height_with_feet_mm']:.0f} | {len(c['parts'])} | {g:.0f} g | {hm(t)} | ${shell:.2f} | **${48.04 + shell:.2f}** |")
        rows[k] = (c, body)
    L += ["", "The depth includes the dial. The files of the three shared parts are the same for every robot.", "",
          "## Fit test, print this first", "", "| File | Size as printed (mm) | Checks | Grams | Time |", "| --- | --- | --- | ---: | ---: |"]
    for n, what, size in (("fit_test_piece", "USB opening, M3 and M2.5 screw holes, Pause cutout, dial hole, light pocket, diffuser recess", "84 x 30 x 21"), ("fit_test_diffuser", "Push fit of a translucent insert", "18 x 10 x 2"),
                    ("fit_test_display_frame", "Real display window with ribs and clamp posts", "62 x 42 x 8")):
        r = sl["shared"][n]["plain"]
        L.append(f"| `{n}` | {size} | {what} | {r['g']:.1f} | {hm(r['s'])} |")
    for k in MODELS:
        c, body = rows[k]
        L += ["", f"## {c['title']}", "", f"M3 x 8 screws: {SCREWS_M3[k]}." + (f" Inside weight: {EXTRA[k][0]}." if k in EXTRA else ""), "",
              "| STL file | Size as printed (mm) | Material | Support | Grams | Time | Notes |", "| --- | --- | --- | --- | ---: | ---: | --- |", *body]
    L += ["", "## Pressing a control without holding the robot", "",
          "Calculated by `hardware/cad/stability.py` with an assumed 4 N for the dial and 0.6 N for Pause. Friction needed above about 0.8 means that the robot will probably slide on a smooth desk. Margin below 1 means that it tips.", "",
          "| Robot | Mass | Dial: tip margin | Dial: friction needed | Pause: friction needed |", "| --- | ---: | ---: | ---: | ---: |"]
    for k in MODELS:
        s = st[k]
        m = s["dial"]["margin"]
        L.append(f"| {rows[k][0]['title']} | {s['mass_g']} g | {'cannot tip' if m is None else m} | {s['dial']['friction_needed']} | {s['pause']['friction_needed']} |")
    a.dst.write_text("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
