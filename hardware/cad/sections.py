#!/usr/bin/env python3
"""Cut view of each robot at true proportions, with sizes measured on the model.

  python build.py && python sections.py
"""
import argparse
import pickle
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import trimesh
from matplotlib.patches import PathPatch, Polygon
from matplotlib.path import Path as MP
from wickcad import common as C

MODELS = ["shiftforge", "nightveil", "tux_terminal", "raster", "keycap_cat", "vault_drake"]
FOOT = C.FOOT


def polys(v, f, x):
    m = trimesh.Trimesh(v, f, process=True)
    s = m.section(plane_origin=[x, 0, 0], plane_normal=[1, 0, 0])
    if s is None:
        return []
    p, T = s.to_2D(to_2D=np.array([[0, 1, 0, 0], [0, 0, 1, 0], [1, 0, 0, -x], [0, 0, 0, 1]], float))
    return p.polygons_full


def draw(ax, d, x):
    for name, v, f, col, _, kind, mat in d["view"]:
        for g in polys(np.asarray(v), np.asarray(f), x):
            codes, pts = [], []
            for r in [g.exterior, *g.interiors]:
                c = np.array(r.coords)
                pts += c.tolist()
                codes += [MP.MOVETO] + [MP.LINETO] * (len(c) - 2) + [MP.CLOSEPOLY]
            pts = np.array(pts) + (0, FOOT)
            ax.add_patch(PathPatch(MP(pts, codes), fc=col, ec="#222", lw=0.35, hatch=None if kind == "part" else "////", alpha=1 if kind == "part" else 0.75))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    out = ap.parse_args().out
    fig, axs = plt.subplots(2, 6, figsize=(22, 9.6), dpi=130)
    for i, k in enumerate(MODELS):
        d = pickle.load(open(out / k / "view.pkl", "rb"))
        tr, di = d["loc"]["tray"], d["loc"]["dial"]
        for j, (x, t) in enumerate(((float(tr[0][3]), "through USB and controller"), (float(di[0][3]), "through the dial"))):
            ax = axs[j][i]
            draw(ax, d, x)
            if j == 0:
                q = [np.asarray(tr, float) @ (0, u, C.USB_Z + v, 1) + (0, 0, FOOT, 0) for u, v in ((0.6, -4), (35.6, -4), (35.6, 4), (0.6, 4))]
                q = np.array([(p[1], p[2]) for p in q])
                ax.add_patch(Polygon(q, fc="none", ec="#d02020", lw=1, ls="--"))
                y, z = q.mean(0)
                ax.annotate("USB plug\n13.5 x 8 opening\n35 mm straight", (y, z + 4), (min(y + 8, 48), z + 22) if np.ptp(q[:, 0]) > 20 else (y + 16, z - 8), fontsize=7, color="#d02020", arrowprops=dict(arrowstyle="-", color="#d02020", lw=.6))
            ax.axhline(0, color="#888", lw=1)
            ax.set_xlim(-75, 90 if j == 0 else 65)
            ax.set_ylim(-4, 180)
            ax.set_aspect("equal")
            ax.set_title(f"{d['title']}, cut {t}", fontsize=8)
            ax.tick_params(labelsize=6)
    fig.supxlabel("millimetres, owner sits on the left. Hatched: bought parts. Shell walls 2.4, panels 2.5, service cover 2.5", fontsize=9)
    fig.tight_layout()
    fig.savefig(out / "sections.png")


if __name__ == "__main__":
    main()
