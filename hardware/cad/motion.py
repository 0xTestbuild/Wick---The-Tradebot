#!/usr/bin/env python3
"""Loose parts and moving parts.

  python build.py && python motion.py

1. Every printed part must touch the rest of the robot, or it could not be glued.
2. The dial (with everything on it) must turn all the way round and press in by
   1 mm, and the Pause key by 4 mm, without touching anything else.
"""
import json
import pickle
import sys
from pathlib import Path

import manifold3d as md
import numpy as np

OUT = Path(__file__).parent / "out"
MODELS = ["shiftforge", "nightveil", "tux_terminal", "raster", "keycap_cat", "vault_drake"]
ON_DIAL = ("_dial_knob", "_dial_ring", "drake_crystal")
MOVING = ("dial_board", "pause_switch")


def solid(v, f):
    return md.Manifold(md.Mesh(np.asarray(v, "f4"), np.asarray(f, "u4")))


def near(a, b, g):
    p, q = a.bounding_box(), b.bounding_box()
    return all(p[i] - g < q[i + 3] and q[i] - g < p[i + 3] for i in range(3))


def turn(m, deg):
    """Rotation about the local z axis of the 4x4 frame m."""
    a = np.radians(deg)
    r = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    R = m[:3, :3] @ r @ m[:3, :3].T
    return np.c_[R, m[:3, 3] - R @ m[:3, 3]]


def main():
    res, ok = {}, True
    for k in [a for a in sys.argv[1:] if a in MODELS] or MODELS:
        d = pickle.load(open(OUT / k / "view.pkl", "rb"))
        S = {x[0]: solid(x[1], x[2]) for x in d["view"]}
        printed = [x[0] for x in d["view"] if x[5] == "part"]
        # 1. contact
        names = list(S)
        todo = [max(printed, key=lambda n: S[n].volume())]
        seen = set(todo)
        while todo:
            a = todo.pop()
            for b in names:
                if b not in seen and near(S[a], S[b], .3) and S[a].min_gap(S[b], .5) < .3:
                    seen.add(b)
                    todo.append(b)
        loose = [n for n in printed if n not in seen]
        # 2. motion
        hits = []
        dial = [n for n in S if n.endswith(ON_DIAL)]
        cap = [n for n in S if n.endswith("pause_key")]
        rest = [n for n in names if n not in dial + cap and n not in MOVING]
        Md, Mp = np.array(d["loc"]["dial"]), np.array(d["loc"]["pause"])
        def test(group, T, what):
            for a in group:
                m = S[a].transform(T)
                for b in rest:
                    if near(m, S[b], 0) and (v := (m ^ S[b]).volume()) > 1.0:
                        hits.append(f"{a} {what} touches {b} ({v:.1f} mm3)")
        for deg in range(0, 360, 10):
            for push in (0, 1.0):
                T = turn(Md, deg)
                T[:, 3] -= push * Md[:3, 2]
                test(dial, T, f"turned {deg} pushed {push}")
        for push in (2.0, 4.0):
            test(cap, np.c_[np.eye(3), -push * Mp[:3, 2]], f"pushed {push}")
        res[k] = dict(loose=loose, hits=hits[:12], hit_count=len(hits))
        ok &= not loose and not hits
        print(k, "loose:", loose, "hits:", len(hits), hits[:4])
    (OUT / "motion.json").write_text(json.dumps(res, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
