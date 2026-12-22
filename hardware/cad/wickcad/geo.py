"""Small geometry kit on top of CadQuery. All sizes in millimetres.

Axes: +X is the owner's right, -Y points at the owner, +Z is up.
Most primitives take ``g`` (grow). A host is cut with the same primitive at
``g = clearance`` so that a coloured inlay always seats in its own pocket.
"""
from __future__ import annotations

import math

import cadquery as cq
import numpy as np
from scipy.spatial import ConvexHull, HalfspaceIntersection

V = cq.Vector


# ---------------------------------------------------------------- polyhedra
def _planes(pts):
    h = ConvexHull(np.asarray(pts, float))
    eqs = []
    for e in h.equations:
        if not any(np.dot(e[:3], q[:3]) > 1 - 1e-10 and abs(e[3] - q[3]) < 1e-5 for q in eqs):
            eqs.append(e)
    return np.array(eqs)


def grow_pts(pts, g):
    """Corner points of the convex hull of pts with every face moved out by g."""
    pts = np.asarray(pts, float)
    if abs(g) < 1e-9:
        return pts
    eqs = _planes(pts)
    eqs[:, 3] -= g
    return HalfspaceIntersection(eqs, pts.mean(axis=0)).intersections


def _dedupe(pts, tol=1e-4):
    out = []
    for p in pts:
        if not any(np.linalg.norm(p - q) < tol for q in out):
            out.append(p)
    return np.array(out)


def hull(pts, g=0.0):
    """Convex solid through pts, optionally grown (or shrunk) by g."""
    raw = np.asarray(grow_pts(pts, g), float)
    # flat facets first; almost flat ones fall back to triangles, then to a coarser weld
    for faces_of, tol in ((_polygon_faces, 1e-4), (_triangle_faces, 1e-4), (_triangle_faces, 5e-3), (_triangle_faces, 3e-2)):
        try:
            s = cq.Solid.makeSolid(cq.Shell.makeShell(faces_of(_dedupe(raw, tol))))
        except ValueError:
            continue
        if s.isValid():
            return s if s.Volume() > 0 else cq.Solid(s.wrapped.Reversed())
    raise ValueError("no valid hull")


def _triangle_faces(pts):
    return [cq.Face.makeFromWires(cq.Wire.makePolygon([V(*pts[i]) for i in t], close=True)) for t in _outward(pts)]


def _outward(pts):
    h = ConvexHull(pts)
    for t, e in zip(h.simplices, h.equations):
        a, b, c = pts[t]
        yield t if np.dot(np.cross(b - a, c - a), e[:3]) > 0 else t[::-1]


def _polygon_faces(pts):
    faces = []
    for e in _planes(pts):
        n = e[:3]
        on = pts[np.abs(pts @ n + e[3]) < 2e-5]
        if len(on) < 3:
            continue
        c = on.mean(axis=0)
        u = on[np.argmax(np.linalg.norm(on - c, axis=1))] - c
        u = u / np.linalg.norm(u)
        w = np.cross(n, u)
        a = np.arctan2((on - c) @ w, (on - c) @ u)
        ring = on[np.argsort(a)]
        # drop points that lie on a straight edge
        keep = []
        m = len(ring)
        for i in range(m):
            p, q, r = ring[i - 1], ring[i], ring[(i + 1) % m]
            if np.linalg.norm(np.cross(q - p, r - q)) > 1e-5:
                keep.append(q)
        if len(keep) < 3:
            continue
        faces.append(cq.Face.makeFromWires(cq.Wire.makePolygon([V(*p) for p in keep], close=True)))
    return faces


def prism(poly, z0, z1, g=0.0, taper=0.0):
    """Convex polygon (list of x, y) extruded along Z; the top is inset by taper."""
    poly = np.asarray(poly, float)
    top = poly if not taper else inset_poly(poly, taper)
    return hull([(x, y, z0) for x, y in poly] + [(x, y, z1) for x, y in top], g)


def inset_poly(poly, t):
    poly = np.asarray(poly, float)
    h = ConvexHull(poly)
    eqs = h.equations.copy()
    eqs[:, 2] += t
    p = HalfspaceIntersection(eqs, poly.mean(axis=0)).intersections
    c = p.mean(axis=0)
    return p[np.argsort(np.arctan2(p[:, 1] - c[1], p[:, 0] - c[0]))]


def ring(c, d, r, n=8, rot=0.0, squash=1.0, up=(0, 0, 1)):
    """n points around centre c, perpendicular to direction d."""
    c, d = np.asarray(c, float), np.asarray(d, float)
    d = d / np.linalg.norm(d)
    up = np.asarray(up, float)
    if abs(np.dot(up, d)) > 0.95:
        up = np.array([0, 1.0, 0])
    u = np.cross(up, d)
    u /= np.linalg.norm(u)
    w = np.cross(d, u)
    a = np.radians(rot) + 2 * np.pi * np.arange(n) / n
    return [c + r * math.cos(t) * u + r * squash * math.sin(t) * w for t in a]


def limb(p1, r1, p2, r2, n=8, g=0.0, squash=1.0, rot=22.5):
    """Facetted arm or leg segment."""
    d = np.asarray(p2, float) - np.asarray(p1, float)
    return hull(ring(p1, d, r1, n, rot, squash) + ring(p2, d, r2, n, rot, squash), g)


def chain(path, radii, n=8, g=0.0, squash=1.0, rot=22.5):
    """Facetted tube along a path. The rings are shared, so there are no gaps."""
    path = [np.asarray(p, float) for p in path]
    rings = []
    for i, p in enumerate(path):
        a = path[max(i - 1, 0)]
        b = path[min(i + 1, len(path) - 1)]
        rings.append(ring(p, b - a, radii[i], n, rot, squash))
    return fuse(*[hull(list(rings[i]) + list(rings[i + 1]), g) for i in range(len(path) - 1)])


# ---------------------------------------------------------------- basic solids
def box(x0, x1, y0, y1, z0, z1, g=0.0):
    return cq.Solid.makeBox(x1 - x0 + 2 * g, y1 - y0 + 2 * g, z1 - z0 + 2 * g, V(x0 - g, y0 - g, z0 - g))


def cyl(p, d, r, h):
    return cq.Solid.makeCylinder(r, h, V(*p), V(*d))


def cone(p, d, r1, r2, h):
    return cq.Solid.makeCone(r1, r2, h, V(*p), V(*d))


def ell(c, r, g=0.0, rx=0.0, ry=0.0, rz=0.0):
    """Ellipsoid at c with radii r, turned by rx, ry, rz degrees."""
    s = cq.Solid.makeSphere(1.0, V(0, 0, 0), V(0, 0, 1), -90, 90, 360)
    m = cq.Matrix([[r[0] + g, 0, 0, 0], [0, r[1] + g, 0, 0], [0, 0, r[2] + g, 0], [0, 0, 0, 1]])
    s = s.transformGeometry(m)
    o = V(0, 0, 0)
    for ang, ax in ((rx, V(1, 0, 0)), (ry, V(0, 1, 0)), (rz, V(0, 0, 1))):
        if ang:
            s = s.rotate(o, ax, ang)
    return s.translate(V(*c))


def rbox(cx, cy, w, d, z0, z1, r, g=0.0, cham=0.0):
    """Upright box with rounded vertical edges and an optional top chamfer."""
    w, d, r = w + 2 * g, d + 2 * g, max(r + g, 0.3)
    wp = cq.Workplane("XY", origin=(cx, cy, z0 - g)).rect(w, d).extrude(z1 - z0 + 2 * g).edges("|Z").fillet(r)
    if cham:
        wp = wp.faces(">Z").edges().chamfer(cham)
    return wp.val()


def fuse(*s):
    s = [x for x in s if x is not None]
    return s[0] if len(s) == 1 else s[0].fuse(*s[1:])


def cut(a, *b):
    b = [x for x in b if x is not None]
    return a.cut(*b) if b else a


def common(a, *b):
    for x in b:             # one by one: OCC would join several tools first
        a = a.intersect(x)
    return a


def plate(loc, outline, z0, z1):
    """Flat plate from any outline (also with inner corners) in panel coordinates."""
    return cq.Workplane("XY", origin=(0, 0, z0)).polyline(outline).close().extrude(z1 - z0).val().moved(loc)


def solid_only(shape, keep=1):
    """Drop crumbs left by a boolean; keep the largest solids."""
    ss = sorted(shape.Solids(), key=lambda s: -s.Volume())
    return ss[0] if keep == 1 else cq.Compound.makeCompound(ss[:keep])


def tilt_loc(origin, back=0.0, yaw=0.0):
    """Location of a front panel: local X right, local Y up, local Z at the owner.
    ``back`` leans the panel back, so that it looks up at the owner."""
    b, w = math.radians(back), math.radians(yaw)
    n = V(0, -math.cos(b), math.sin(b))
    x = V(1, 0, 0)
    if yaw:
        n, x = (V(v.x * math.cos(w) - v.y * math.sin(w), v.x * math.sin(w) + v.y * math.cos(w), v.z) for v in (n, x))
    return cq.Location(cq.Plane(origin=V(*origin), xDir=x, normal=n))


DECK = lambda x, y, z, turn=0: cq.Location(cq.Plane(origin=V(x, y, z), xDir=V(math.cos(math.radians(turn)), math.sin(math.radians(turn)), 0), normal=V(0, 0, 1)))


def wpt(loc, p):
    """World coordinates of a point given in the local frame of loc."""
    return (np.array(_mat(loc)) @ np.array([*p, 1.0]))[:3]


def _mat(loc):
    t = loc.wrapped.Transformation()
    return [[t.Value(i, j) for j in (1, 2, 3, 4)] for i in (1, 2, 3)] + [[0, 0, 0, 1]]


def wpts(loc, pts):
    return [wpt(loc, p) for p in pts]
