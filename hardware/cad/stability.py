#!/usr/bin/env python3
"""Does a robot tip or slide when somebody presses a key and does not hold it?

  python build.py && python slice_estimate.py && python stability.py

Assumptions, not measurements: 4 N to press the dial, 0.6 N for the Pause key,
parts weigh what the slicer says, 40 g for the electronics and leads, rubber
feet at the corners. A friction value above about 0.8 means the robot will
probably slide on a smooth desk unless a finger holds it from behind.
"""
import argparse
import json
import pickle
from pathlib import Path

import numpy as np
import trimesh

G = 9.81
# weight added inside (grams) and where it sits
SETUP = dict(shiftforge=(0, (0, 0, 0)), nightveil=(0, (0, 0, 0)), tux_terminal=(0, (0, 0, 0)), raster=(60, (0, -34, 16)), keycap_cat=(0, (0, 0, 0)), vault_drake=(0, (0, 0, 0)))
BOUGHT = dict(display_module=12, display_glass=4, dial_board=11, pause_switch=1.5, feather_rp2040=5)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    out = ap.parse_args().out
    sl = json.loads((out / "slice.json").read_text())
    res = {}
    for k, (add, at) in SETUP.items():
        c = json.loads((out / k / "check.json").read_text())
        m, mc = float(add), np.array(at, float) * add
        d = pickle.load(open(out / k / "view.pkl", "rb"))
        rear = max(y for _, y in d.get("feet") or [(0, 32)]) + 3          # rear edge of the rubber feet
        for name, v, f, *_ in d["view"]:
            t = trimesh.Trimesh(v, f, process=False)
            g = sl[k].get(name) or sl["shared"].get(name)
            w = g["plain"].get("g") or g["support"].get("g", 1) if g else BOUGHT.get(name, 1.5)
            m += w
            mc = mc + w * (t.center_mass if t.volume > 1 else t.bounds.mean(0))
        mc = mc / m
        weight = m / 1000 * G
        r = dict(mass_g=round(m), added_g=add)
        for key, force in (("dial", 4.0), ("pause", 0.6)):
            p, f = np.array(c[key + "_mm"]), -force * np.array(c[key + "_axis"])
            tip = f[1] * (p[2] + 3) + f[2] * (rear - p[1])
            hold = weight * (rear - mc[1])
            r[key] = dict(tips=bool(tip > hold), margin=round(float(hold / tip), 2) if tip > 0 else None, friction_needed=round(float(abs(f[1]) / (weight - f[2])), 2))
        res[k] = r
        print(k, r)
    (out / "stability.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
